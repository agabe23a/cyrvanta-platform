"""FastAPI application factory with 24/7 execution daemon, WebSockets, Observatory & Governance APIs."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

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
    v22_intelligence,
    v23_institutional,
    v24_upgrades,
    ws,
)
from backend.api.runtime import TradingRuntimeManager
from backend.config import Settings, get_settings
from backend.database.session import create_db_engine, create_session_factory, init_database
from backend.infrastructure.scaling import DistributedScalingCoordinator
from backend.notifications.dispatchers import NotificationDispatcher
from backend.notifications.service import NotificationService
from backend.observatory.monitor import SystemObservatory
from backend.workers.background_engine import BackgroundTradingDaemon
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

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        daemon: BackgroundTradingDaemon = application.state.bg_daemon
        if cfg.enable_background_worker and cfg.app_env != "test":
            daemon.start()
        try:
            yield
        finally:
            await daemon.stop()

    app = FastAPI(
        title=f"{cfg.app_name} Institutional Trading Platform API",
        version=cfg.app_version,
        description=(
            "CYRVANTA — Institutional multi-asset algorithmic trading intelligence platform "
            "(112+ global instruments, Multi-Strategy A+/A/B Confluence Radar, Top Global Broker Hub "
            "& Broker X-Ray, Cross-Asset Correlation Shield, Prop-Firm Shield, Trade Autopsy, "
            "Google OAuth, TradingView Webhooks, WebSocket Streaming & Cryptographic Strategy Passport)."
        ),
        lifespan=lifespan,
    )

    engine = create_db_engine(cfg.database_url)
    init_database(engine)
    session_factory = create_session_factory(engine)

    app.state.settings = cfg
    app.state.db_engine = engine
    app.state.session_factory = session_factory
    app.state.observatory = SystemObservatory()
    app.state.runtime_manager = TradingRuntimeManager(
        cfg,
        observatory=app.state.observatory,
        session_factory=session_factory,
    )
    app.state.notifications = NotificationService()
    app.state.dispatcher = NotificationDispatcher(cfg)
    app.state.scaling = DistributedScalingCoordinator(
        redis_url=cfg.redis_url,
        enabled=cfg.enable_redis_scaling and cfg.app_env != "test",
    )
    app.state.ws_hub = ws.WorkspaceWebSocketHub()
    app.state.bg_daemon = BackgroundTradingDaemon(app, interval_seconds=cfg.worker_interval_seconds)

    # Register RateLimiter -> SecurityHeaders -> CORSMiddleware so CORSMiddleware runs OUTERMOST
    # and attaches Access-Control-Allow-Origin headers even on 429 or error responses.
    app.add_middleware(
        SlidingWindowRateLimiterMiddleware,
        max_requests=cfg.rate_limit_requests,
        window_seconds=cfg.rate_limit_window_seconds,
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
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
    app.include_router(ws.router)
    app.include_router(v22_intelligence.router)
    app.include_router(v23_institutional.router)
    app.include_router(v24_upgrades.router)

    return app
