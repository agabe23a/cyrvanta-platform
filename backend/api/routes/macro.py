"""Economic Calendar, News Intelligence, Read-Only AI Market Analyst & System Observatory routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from backend.authentication.dependencies import get_authorized_workspace, require_roles
from backend.database.models import UserModel, WorkspaceModel
from shared.constants.markets import Timeframe, UserRole
from shared.schemas.trading import AnalystQueryRequest, BlackoutConfigRequest
from shared.utilities.time_utils import utc_now
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.economic_calendar.models import EconomicImpact
from trading.news_intelligence.service import NewsVerificationStatus

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}", tags=["Macro, Analyst & Observatory"])


def _get_runtime(request: Request, workspace: WorkspaceModel):
    return request.app.state.runtime_manager.get_or_create(workspace, workspace.risk_config)


@router.get("/calendar")
def economic_calendar(
    request: Request,
    horizon: str = "weekly",
    timezone_name: str = "UTC",
    country: str | None = None,
    currency: str | None = None,
    impact: EconomicImpact | None = None,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace)
    data = rt.calendar_service.get_calendar(
        horizon=horizon,
        timezone_name=timezone_name,
        country=country,
        currency=currency,
        impact=impact,
    )
    obs = getattr(request.app.state, "observatory", None)
    if obs is not None:
        obs.record_job_run("economic_calendar_sync", status="ok")
    return data


@router.put("/calendar/blackout")
def configure_economic_blackout(
    body: BlackoutConfigRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace)
    rt.risk_engine.limits.economic_blackout_enabled = body.enabled
    rt.risk_engine.limits.economic_pre_event_minutes = body.pre_event_minutes
    rt.risk_engine.limits.economic_post_event_minutes = body.post_event_minutes
    rt.calendar_service.pre_event_blackout_minutes = body.pre_event_minutes
    rt.calendar_service.post_event_blackout_minutes = body.post_event_minutes
    return {
        "economic_blackout_enabled": body.enabled,
        "pre_event_minutes": body.pre_event_minutes,
        "post_event_minutes": body.post_event_minutes,
    }


@router.get("/news")
def news_intelligence(
    request: Request,
    currency: str | None = None,
    verification_status: NewsVerificationStatus | None = None,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace)
    return rt.news_service.list_news(currency=currency, verification_status=verification_status)


@router.post("/analyst/query")
def query_ai_analyst(
    body: AnalystQueryRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
) -> dict[str, Any]:
    """Controlled read-only AI Market Analyst scoped strictly to the authorized workspace."""
    rt = _get_runtime(request, workspace)
    sym = body.symbol.upper().replace("/", "")
    account = rt.broker.get_account_snapshot(workspace_id=workspace.id)
    m15 = rt.broker.get_historical_bars(sym, Timeframe.M15, limit=180)
    h4 = rt.broker.get_historical_bars(sym, Timeframe.H4, limit=120)
    context = rt.intelligence.analyze(sym, m15, h4)
    cal = rt.calendar_service.get_calendar(horizon="weekly")
    radar = rt.radar.scan(open_positions=rt.broker.get_open_positions()).model_dump(mode="json")
    audits = rt.execution_engine.audit_ledger.list_records(workspace_id=workspace.id)
    closed = rt.broker.closed_trades if isinstance(rt.broker, SimulatedDemoBrokerAdapter) else []
    strategies = rt.strategy_registry.list_all()

    response = rt.ai_analyst.analyze_query(
        workspace_id=workspace.id,
        question=body.question,
        account=account,
        market_context=context,
        economic_events=cal["events"],
        radar_summary=radar,
        audit_records=audits,
        closed_trades=closed,
        strategies=strategies,
    )
    return response.model_dump(mode="json")


@router.get("/observatory")
def system_observatory(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
) -> dict[str, Any]:
    """Return verified real-time infrastructure health, latency, freshness & alerts."""
    rt = _get_runtime(request, workspace)
    broker_ok = rt.broker.health_check()
    tick_age: float | None = None
    if broker_ok:
        try:
            tick = rt.broker.get_latest_tick("EURUSD")
            tick_age = max(0.0, (utc_now() - tick.timestamp).total_seconds())
        except Exception:
            tick_age = None

    return request.app.state.observatory.snapshot(
        db_engine=request.app.state.db_engine,
        broker_healthy=broker_ok,
        latest_tick_age_seconds=tick_age,
        radar_status=rt.radar.status if broker_ok else "disconnected",
        calendar_health=rt.calendar_service.provider.health_status(),
    )
