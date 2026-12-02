"""Health and readiness probe endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.database.session import check_database_health
from shared.utilities.time_utils import utc_now

router = APIRouter(tags=["Health"])


@router.get("/health")
def health(request: Request) -> dict[str, object]:
    settings = request.app.state.settings
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "trading_environment": settings.trading_environment.value,
        "timestamp": utc_now().isoformat(),
    }


@router.get("/health/ready")
def readiness(request: Request) -> JSONResponse:
    settings = request.app.state.settings
    db_ok = check_database_health(request.app.state.db_engine)
    payload = {
        "status": "ready" if db_ok else "degraded",
        "database": "connected" if db_ok else "unavailable",
        "trading_environment": settings.trading_environment.value,
        "broker_adapter": settings.broker_adapter,
        "live_trading_allowed": settings.allow_live_trading,
        "timestamp": utc_now().isoformat(),
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=payload)
