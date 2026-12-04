"""Health and readiness probe endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from backend.database.session import check_database_health
from shared.utilities.time_utils import utc_now

router = APIRouter(tags=["Health"])


@router.get("/health")
@router.get("/health/live")
def health(request: Request) -> dict[str, object]:
    settings = request.app.state.settings
    daemon = getattr(request.app.state, "bg_daemon", None)
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "trading_environment": settings.trading_environment.value,
        "background_worker_running": bool(daemon and daemon.is_running),
        "timestamp": utc_now().isoformat(),
    }


@router.get("/health/ready")
def readiness(request: Request) -> JSONResponse:
    settings = request.app.state.settings
    db_ok = check_database_health(request.app.state.db_engine)
    daemon = getattr(request.app.state, "bg_daemon", None)
    ws_hub = getattr(request.app.state, "ws_hub", None)
    payload = {
        "status": "ready" if db_ok else "degraded",
        "database": "connected" if db_ok else "unavailable",
        "trading_environment": settings.trading_environment.value,
        "broker_adapter": settings.broker_adapter,
        "live_trading_allowed": settings.allow_live_trading,
        "background_worker": daemon.status_snapshot() if daemon else {"running": False},
        "active_ws_connections": ws_hub.total_connections() if ws_hub else 0,
        "timestamp": utc_now().isoformat(),
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=payload)


@router.get("/metrics")
def prometheus_metrics(request: Request) -> Response:
    """Prometheus-compatible text exposition metrics for production observability & alerting."""
    obs = getattr(request.app.state, "observatory", None)
    daemon = getattr(request.app.state, "bg_daemon", None)
    ws_hub = getattr(request.app.state, "ws_hub", None)
    runtime_mgr = getattr(request.app.state, "runtime_manager", None)
    db_ok = 1 if check_database_health(request.app.state.db_engine) else 0

    avg_ms = 0.0
    err_rate = 0.0
    if obs is not None:
        m = obs.api_metrics()
        avg_ms = float(m.get("api_latency_avg_ms", 0.0))
        err_rate = float(m.get("server_error_rate_pct", 0.0))

    lines = [
        "# HELP cyrvanta_database_up Database health (1=up, 0=down)",
        "# TYPE cyrvanta_database_up gauge",
        f"cyrvanta_database_up {db_ok}",
        "# HELP cyrvanta_api_latency_avg_ms Average API request latency in milliseconds",
        "# TYPE cyrvanta_api_latency_avg_ms gauge",
        f"cyrvanta_api_latency_avg_ms {avg_ms}",
        "# HELP cyrvanta_api_error_rate_pct HTTP 5xx server error rate percentage",
        "# TYPE cyrvanta_api_error_rate_pct gauge",
        f"cyrvanta_api_error_rate_pct {err_rate}",
        "# HELP cyrvanta_active_workspaces Number of hydrated workspace trading runtimes",
        "# TYPE cyrvanta_active_workspaces gauge",
        f"cyrvanta_active_workspaces {len(runtime_mgr._runtimes) if runtime_mgr else 0}",
        "# HELP cyrvanta_ws_connections Active WebSocket telemetry connections",
        "# TYPE cyrvanta_ws_connections gauge",
        f"cyrvanta_ws_connections {ws_hub.total_connections() if ws_hub else 0}",
        "# HELP cyrvanta_bg_daemon_cycles Total 24/7 background daemon cycles executed",
        "# TYPE cyrvanta_bg_daemon_cycles counter",
        f"cyrvanta_bg_daemon_cycles {daemon.cycles_executed if daemon else 0}",
    ]
    return Response(content="\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")
