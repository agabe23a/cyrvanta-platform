"""Centralized System Observatory — verified infrastructure health, latency & alerting.

NEVER reports 'operational' unless underlying checks actually succeed.
"""

from __future__ import annotations

import os
import time
from collections import deque
from enum import StrEnum
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from shared.utilities.time_utils import utc_now


class SubsystemStatus(StrEnum):
    OPERATIONAL = "operational"
    DEGRADED = "degraded"
    DISCONNECTED = "disconnected"
    MAINTENANCE = "maintenance"
    CRITICAL_FAILURE = "critical_failure"


class SystemObservatory:
    """Collects verified runtime health, API latency, error rates, and broker/feed telemetry."""

    def __init__(self) -> None:
        self._started_at = utc_now()
        self._maintenance_mode = False
        self._api_latencies_ms: deque[float] = deque(maxlen=500)
        self._exec_latencies_ms: deque[float] = deque(maxlen=200)
        self._total_requests = 0
        self._error_requests = 0
        self._failed_orders = 0
        self._scheduled_jobs: dict[str, dict[str, Any]] = {
            "radar_scanner": {
                "status": "ready",
                "interval_seconds": 15,
                "last_run_utc": None,
            },
            "economic_calendar_sync": {
                "status": "ready",
                "interval_seconds": 300,
                "last_run_utc": None,
            },
            "position_reconciliation": {
                "status": "ready",
                "interval_seconds": 60,
                "last_run_utc": None,
            },
            "background_trading_daemon": {
                "status": "ready",
                "interval_seconds": 15,
                "last_run_utc": None,
            },
        }

    def api_metrics(self) -> dict[str, float]:
        lats = list(self._api_latencies_ms)
        avg_ms = round(sum(lats) / len(lats), 2) if lats else 0.0
        err_rate = (
            round((self._error_requests / self._total_requests) * 100.0, 2)
            if self._total_requests > 0
            else 0.0
        )
        return {
            "api_latency_avg_ms": avg_ms,
            "server_error_rate_pct": err_rate,
            "total_requests": float(self._total_requests),
        }

    def record_api_request(self, latency_ms: float, status_code: int) -> None:
        self._total_requests += 1
        self._api_latencies_ms.append(latency_ms)
        if status_code >= 500:
            self._error_requests += 1

    def record_execution(self, latency_ms: float, *, failed: bool = False) -> None:
        self._exec_latencies_ms.append(latency_ms)
        if failed:
            self._failed_orders += 1

    def record_job_run(self, job_name: str, status: str = "ok") -> None:
        job = self._scheduled_jobs.setdefault(job_name, {"interval_seconds": 60})
        job["status"] = status
        job["last_run_utc"] = utc_now().isoformat()

    def set_maintenance_mode(self, enabled: bool) -> None:
        self._maintenance_mode = enabled

    @staticmethod
    def _resource_usage() -> dict[str, Any]:
        load_1m = 0.0
        try:
            load_1m = round(os.getloadavg()[0], 2)
        except (OSError, AttributeError):
            load_1m = 0.0
        mem_used_pct = None
        try:
            with open("/proc/meminfo", encoding="utf-8") as fh:
                info: dict[str, int] = {}
                for line in fh:
                    parts = line.split()
                    if len(parts) >= 2:
                        info[parts[0].rstrip(":")] = int(parts[1])
                total = info.get("MemTotal", 0)
                avail = info.get("MemAvailable", 0)
                if total > 0:
                    mem_used_pct = round(((total - avail) / total) * 100.0, 1)
        except OSError:
            mem_used_pct = None
        return {
            "cpu_load_1m": load_1m,
            "memory_used_pct": mem_used_pct,
            "pid": os.getpid(),
        }

    def snapshot(
        self,
        *,
        db_engine: Engine,
        broker_healthy: bool | None = None,
        latest_tick_age_seconds: float | None = None,
        radar_status: str = "idle",
        calendar_health: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        # 1. Verify live DB connectivity & latency
        t0 = time.perf_counter()
        db_ok = False
        db_error: str | None = None
        try:
            with db_engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            db_ok = True
        except Exception as exc:
            db_error = str(exc)
        db_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        alerts: list[dict[str, str]] = []
        subsystems: dict[str, dict[str, Any]] = {}

        # Database status
        db_status = SubsystemStatus.OPERATIONAL if db_ok else SubsystemStatus.CRITICAL_FAILURE
        subsystems["database"] = {
            "status": db_status.value,
            "latency_ms": db_latency_ms,
            "error": db_error,
        }
        if not db_ok:
            alerts.append(
                {"severity": "critical", "component": "database", "message": f"DB unreachable: {db_error}"}
            )

        # Broker status
        if broker_healthy is None:
            b_status = SubsystemStatus.DEGRADED
        elif broker_healthy:
            b_status = SubsystemStatus.OPERATIONAL
        else:
            b_status = SubsystemStatus.DISCONNECTED
            alerts.append(
                {"severity": "critical", "component": "broker", "message": "Broker adapter disconnected."}
            )
        subsystems["broker_connectivity"] = {"status": b_status.value, "verified": broker_healthy is not None}

        # Market data freshness
        if latest_tick_age_seconds is None:
            md_status = SubsystemStatus.DISCONNECTED
        elif latest_tick_age_seconds <= 60:
            md_status = SubsystemStatus.OPERATIONAL
        elif latest_tick_age_seconds <= 300:
            md_status = SubsystemStatus.DEGRADED
            alerts.append(
                {
                    "severity": "warning",
                    "component": "market_data",
                    "message": f"Market data aging ({latest_tick_age_seconds:.0f}s).",
                }
            )
        else:
            md_status = SubsystemStatus.DISCONNECTED
            alerts.append(
                {
                    "severity": "critical",
                    "component": "market_data",
                    "message": f"Stale market data ({latest_tick_age_seconds:.0f}s > 300s).",
                }
            )
        subsystems["market_data"] = {
            "status": md_status.value,
            "data_freshness_seconds": round(latest_tick_age_seconds, 1)
            if latest_tick_age_seconds is not None
            else None,
        }

        # Radar / worker
        r_status = (
            SubsystemStatus.DISCONNECTED
            if radar_status == "disconnected"
            else (
                SubsystemStatus.DEGRADED
                if radar_status in ("paused", "stale_data")
                else SubsystemStatus.OPERATIONAL
            )
        )
        subsystems["background_workers"] = {"status": r_status.value, "radar_status": radar_status}

        # Economic Calendar provider
        if calendar_health is not None:
            cal_ok = bool(calendar_health.get("healthy", False))
            subsystems["economic_calendar"] = {
                "status": SubsystemStatus.OPERATIONAL.value if cal_ok else SubsystemStatus.DEGRADED.value,
                **calendar_health,
            }

        # Overall honest 5-state rollup
        if self._maintenance_mode:
            overall = SubsystemStatus.MAINTENANCE
        elif not db_ok:
            overall = SubsystemStatus.CRITICAL_FAILURE
        elif b_status == SubsystemStatus.DISCONNECTED or md_status == SubsystemStatus.DISCONNECTED:
            overall = SubsystemStatus.DISCONNECTED
        elif any(s["status"] == SubsystemStatus.DEGRADED.value for s in subsystems.values()):
            overall = SubsystemStatus.DEGRADED
        else:
            overall = SubsystemStatus.OPERATIONAL

        api_lat_list = list(self._api_latencies_ms)
        avg_api_ms = round(sum(api_lat_list) / len(api_lat_list), 2) if api_lat_list else 0.0
        p95_api_ms = (
            round(sorted(api_lat_list)[int(len(api_lat_list) * 0.95)], 2)
            if len(api_lat_list) >= 2
            else avg_api_ms
        )
        exec_list = list(self._exec_latencies_ms)
        avg_exec_ms = round(sum(exec_list) / len(exec_list), 2) if exec_list else 0.0
        err_rate_pct = (
            round((self._error_requests / self._total_requests) * 100.0, 2)
            if self._total_requests > 0
            else 0.0
        )

        return {
            "overall_status": overall.value,
            "checked_at": utc_now().isoformat(),
            "uptime_seconds": int((utc_now() - self._started_at).total_seconds()),
            "subsystems": subsystems,
            "metrics": {
                "total_api_requests": self._total_requests,
                "server_error_count": self._error_requests,
                "server_error_rate_pct": err_rate_pct,
                "api_latency_avg_ms": avg_api_ms,
                "api_latency_p95_ms": p95_api_ms,
                "execution_latency_avg_ms": avg_exec_ms,
                "failed_orders_count": self._failed_orders,
            },
            "scheduled_jobs": self._scheduled_jobs,
            "resources": self._resource_usage(),
            "alerts": alerts,
        }
