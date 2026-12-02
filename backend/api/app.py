"""FastAPI application factory with error handling, middleware, observatory, and V2 route mounting."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.api.middleware import (
    SecurityHeadersMiddleware,
    SlidingWindowRateLimiterMiddleware,
)
from backend.api.routes import (
    analytics,
    auth,
    health,
    macro,
    radar,
    risk,
    strategies,
    trading,
)
from backend.api.runtime import TradingRuntimeManager
from backend.config import Settings, get_settings
from backend.database.session import create_db_engine, create_session_factory, init_database
from backend.notifications.service import NotificationService
from backend.observatory.monitor import SystemObservatory
from shared.utilities.exceptions import (
    AuthenticationError,
    AuthorizationError,
    CyrvantaError,
    RiskViolationError,
)
from shared.utilities.logging import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    configure_logging(level=cfg.log_level, log_format=cfg.log_format)

    app = FastAPI(
        title=f"{cfg.app_name} Platform API",
        version="0.2.1",
        description=(
            "CYRVANTA v2.1 — Adaptive multi-market algorithmic trading intelligence platform "
            "(DEMO mode, 6 core strategies, 43-pair FX universe, Automation Bot Orchestrator, "
            "Live Position Management, CYRVANTA Radar, Economic Intelligence & Risk Engine)."
        ),
    )

    engine = create_db_engine(cfg.database_url)
    init_database(engine)
    session_factory = create_session_factory(engine)

    app.state.settings = cfg
    app.state.db_engine = engine
    app.state.session_factory = session_factory
    app.state.runtime_manager = TradingRuntimeManager(cfg)
    app.state.notifications = NotificationService()
    app.state.observatory = SystemObservatory()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        SlidingWindowRateLimiterMiddleware,
        max_requests=cfg.rate_limit_requests,
        window_seconds=cfg.rate_limit_window_seconds,
    )

    @app.exception_handler(AuthenticationError)
    async def handle_auth_error(_: Request, exc: AuthenticationError) -> JSONResponse:
        return JSONResponse(
            status_code=401,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(AuthorizationError)
    async def handle_authz_error(_: Request, exc: AuthorizationError) -> JSONResponse:
        return JSONResponse(
            status_code=403,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(RiskViolationError)
    async def handle_risk_error(_: Request, exc: RiskViolationError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
        )

    @app.exception_handler(CyrvantaError)
    async def handle_domain_error(_: Request, exc: CyrvantaError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
        )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(trading.router)
    app.include_router(risk.router)
    app.include_router(strategies.router)
    app.include_router(analytics.router)
    app.include_router(radar.router)
    app.include_router(macro.router)

    return app
