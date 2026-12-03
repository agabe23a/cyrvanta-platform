"""Broker & MT5 Forward Demo Certification runner."""

from __future__ import annotations

import time
from typing import Any

from trading.brokers.base import BrokerAdapter
from trading.market_data.validator import DataValidator


def run_broker_certification(adapter: BrokerAdapter, *, symbol: str = "EURUSD") -> dict[str, Any]:
    """Run deterministic Demo certification checks against any BrokerAdapter."""
    checks: list[dict[str, Any]] = []
    t0 = time.perf_counter()
    healthy = adapter.health_check()
    health_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    checks.append({"check": "health_check", "passed": healthy, "latency_ms": health_ms})

    if not healthy:
        return {
            "broker": adapter.broker_name,
            "certified": False,
            "checks": checks,
            "summary": f"Broker '{adapter.broker_name}' failed reachability probe; cannot certify.",
        }

    try:
        acct = adapter.get_account_snapshot("certification")
        is_demo = acct.environment.value == "demo"
        checks.append(
            {
                "check": "demo_environment_lock",
                "passed": is_demo,
                "equity_usd": acct.equity_usd,
                "environment": acct.environment.value,
            }
        )
    except Exception as exc:
        checks.append({"check": "demo_environment_lock", "passed": False, "error": str(exc)})

    try:
        tick = adapter.get_latest_tick(symbol)
        DataValidator(max_data_age_seconds=60).validate_tick(tick)
        checks.append(
            {
                "check": "tick_validation",
                "passed": True,
                "symbol": tick.symbol,
                "spread_pips": round(tick.spread_pips, 2),
            }
        )
    except Exception as exc:
        checks.append({"check": "tick_validation", "passed": False, "error": str(exc)})

    try:
        positions = adapter.get_open_positions()
        checks.append({"check": "positions_query", "passed": True, "open_count": len(positions)})
    except Exception as exc:
        checks.append({"check": "positions_query", "passed": False, "error": str(exc)})

    all_passed = all(c["passed"] for c in checks)
    return {
        "broker": adapter.broker_name,
        "certified": all_passed,
        "checks": checks,
        "summary": (
            f"Broker '{adapter.broker_name}' passed all {len(checks)} Demo certification checks."
            if all_passed
            else f"Broker '{adapter.broker_name}' failed one or more certification gates."
        ),
    }
