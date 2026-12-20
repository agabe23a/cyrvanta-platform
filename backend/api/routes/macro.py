"""Economic Calendar, News Intelligence, Read-Only AI Market Analyst & System Observatory routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.authentication.dependencies import get_authorized_workspace, get_db_session, require_roles
from backend.database.models import UserModel, WorkspaceModel
from shared.constants.markets import Timeframe, TradingEnvironment, UserRole
from shared.models.trading import AccountSnapshot
from shared.schemas.trading import AnalystQueryRequest, BlackoutConfigRequest
from shared.utilities.exceptions import BrokerConnectionError
from shared.utilities.logging import get_logger
from shared.utilities.time_utils import utc_now
from trading.economic_calendar.models import EconomicImpact
from trading.news_intelligence.service import NewsVerificationStatus
from trading.news_intelligence.spike_predictor import NewsFirstSpikePredictor

logger = get_logger(__name__)
_SPIKE_PREDICTOR = NewsFirstSpikePredictor()
_DEFAULT_SPIKE_RADAR_SYMBOLS = ("EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "US100", "BTCUSD")

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}", tags=["Macro, Analyst & Observatory"])


def _get_runtime(request: Request, workspace: WorkspaceModel, db: Session | None = None):
    return request.app.state.runtime_manager.get_or_create(workspace, workspace.risk_config, db=db)


@router.get("/calendar")
def economic_calendar(
    request: Request,
    horizon: str = "weekly",
    timezone_name: str = "UTC",
    country: str | None = None,
    currency: str | None = None,
    impact: EconomicImpact | None = None,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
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
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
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
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    return rt.news_service.list_news(currency=currency, verification_status=verification_status)


class CustomNewsSpikeRequest(BaseModel):
    symbol: str = Field(default="EURUSD", min_length=3, max_length=16)
    headline: str = Field(min_length=3, max_length=400)
    currency: str = Field(default="USD", min_length=2, max_length=6)
    actual: str | None = Field(default=None, max_length=32)
    consensus: str | None = Field(default=None, max_length=32)
    previous: str | None = Field(default=None, max_length=32)
    impact: str = Field(default="high", pattern="^(low|medium|high)$")
    timeframe: Timeframe = Timeframe.M15
    include_radar: bool = True


@router.get("/news/spike-analysis")
def news_first_spike_analysis(
    request: Request,
    symbol: str = "EURUSD",
    timeframe: Timeframe = Timeframe.M15,
    headline: str | None = None,
    include_radar: bool = True,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Analyze post-news first spike candle + economic calendar surprises + live Finnhub headlines."""
    rt = _get_runtime(request, workspace, db=db)
    sym = symbol.upper().replace("/", "")
    cal_payload = rt.calendar_service.get_calendar(horizon="weekly")
    cal_events = list(cal_payload.get("events") or [])
    news_payload = rt.news_service.list_news()
    news_items = list(news_payload.get("items") or [])
    macro_ctx: dict[str, Any] = {}
    if getattr(rt, "fred_macro", None) is not None:
        try:
            snap = rt.fred_macro.get_macro_snapshot()
            series = snap.get("series") or {}
            if "FEDFUNDS" in series:
                macro_ctx["fedfunds_rate"] = series["FEDFUNDS"].get("value")
        except Exception as exc:
            logger.debug("FRED macro snapshot unavailable for spike analysis: %s", exc)

    try:
        bars = rt.get_bars_resilient(sym, timeframe, limit=80)
    except BrokerConnectionError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    if len(bars) < 20 and timeframe != Timeframe.M15:
        try:
            bars = rt.get_bars_resilient(sym, Timeframe.M15, limit=80)
        except Exception as exc:
            logger.debug("M15 fallback for spike scan on %s skipped: %s", sym, exc)

    try:
        tick = rt.broker.get_latest_tick(sym)
        macro_ctx["current_spread_pips"] = tick.spread_pips
    except Exception as exc:
        logger.debug("Live tick spread lookup unavailable for %s: %s", sym, exc)

    if headline and headline.strip():
        primary = _SPIKE_PREDICTOR.analyze_custom_news(
            symbol=sym,
            bars=bars,
            headline=headline.strip(),
            calendar_events=cal_events,
            news_items=news_items,
            current_spread_pips=macro_ctx.get("current_spread_pips"),
        )
    else:
        primary = _SPIKE_PREDICTOR.analyze_symbol(
            symbol=sym,
            bars=bars,
            calendar_events=cal_events,
            news_items=news_items,
            macro_context=macro_ctx,
        )

    radar_items: list[dict[str, Any]] = []
    if include_radar:
        for rsym in _DEFAULT_SPIKE_RADAR_SYMBOLS:
            if rsym == sym:
                radar_items.append(
                    {
                        "symbol": primary["symbol"],
                        "verdict": primary["verdict"],
                        "pattern": primary["pattern"],
                        "confidence_pct": primary["confidence_pct"],
                        "spike_pips": (primary.get("first_spike") or {}).get("spike_pips", 0.0),
                        "spike_atr_multiple": (
                            (primary.get("first_spike") or {}).get("spike_atr_multiple", 0.0)
                        ),
                    }
                )
                continue
            try:
                rbars = rt.get_bars_resilient(rsym, timeframe, limit=60)
                rres = _SPIKE_PREDICTOR.analyze_symbol(
                    symbol=rsym,
                    bars=rbars,
                    calendar_events=cal_events,
                    news_items=news_items,
                    macro_context=macro_ctx,
                )
                radar_items.append(
                    {
                        "symbol": rres["symbol"],
                        "verdict": rres["verdict"],
                        "pattern": rres["pattern"],
                        "confidence_pct": rres["confidence_pct"],
                        "spike_pips": (rres.get("first_spike") or {}).get("spike_pips", 0.0),
                        "spike_atr_multiple": (rres.get("first_spike") or {}).get("spike_atr_multiple", 0.0),
                    }
                )
            except Exception as exc:
                logger.debug("Skipping radar spike scan for %s: %s", rsym, exc)
                continue

    return {
        "timeframe": timeframe.value,
        "analysis": primary,
        "multi_pair_radar": radar_items,
        "news_provider": news_payload.get("provider", "demo_reference"),
        "calendar_provider": cal_payload.get("provider", "demo_reference"),
    }


@router.post("/news/spike-analyze")
def analyze_any_custom_news_spike(
    body: CustomNewsSpikeRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Evaluate any custom news release or headline for first-spike trade impact."""
    rt = _get_runtime(request, workspace, db=db)
    sym = body.symbol.upper().replace("/", "")
    cal_payload = rt.calendar_service.get_calendar(horizon="weekly")
    cal_events = list(cal_payload.get("events") or [])
    news_payload = rt.news_service.list_news()
    news_items = list(news_payload.get("items") or [])

    try:
        bars = rt.get_bars_resilient(sym, body.timeframe, limit=80)
    except BrokerConnectionError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    if len(bars) < 20 and body.timeframe != Timeframe.M15:
        try:
            bars = rt.get_bars_resilient(sym, Timeframe.M15, limit=80)
        except Exception as exc:
            logger.debug("M15 fallback for custom spike scan on %s skipped: %s", sym, exc)

    spread_pips: float | None = None
    try:
        spread_pips = rt.broker.get_latest_tick(sym).spread_pips
    except Exception:
        spread_pips = None

    primary = _SPIKE_PREDICTOR.analyze_custom_news(
        symbol=sym,
        bars=bars,
        headline=body.headline,
        currency=body.currency,
        actual=body.actual,
        consensus=body.consensus,
        previous=body.previous,
        impact=body.impact,
        current_spread_pips=spread_pips,
        calendar_events=cal_events,
        news_items=news_items,
    )

    affected_ranking: list[dict[str, Any]] = []
    if body.include_radar:
        for rsym in _DEFAULT_SPIKE_RADAR_SYMBOLS:
            try:
                rbars = bars if rsym == sym else rt.get_bars_resilient(rsym, body.timeframe, limit=60)
                rres = _SPIKE_PREDICTOR.analyze_custom_news(
                    symbol=rsym,
                    bars=rbars,
                    headline=body.headline,
                    currency=body.currency,
                    actual=body.actual,
                    consensus=body.consensus,
                    previous=body.previous,
                    impact=body.impact,
                    calendar_events=cal_events,
                    news_items=news_items,
                )
                affected_ranking.append(
                    {
                        "symbol": rres["symbol"],
                        "verdict": rres["verdict"],
                        "pattern": rres["pattern"],
                        "confidence_pct": rres["confidence_pct"],
                        "scalping_readiness": rres.get("scalping_readiness"),
                        "spike_pips": (rres.get("first_spike") or {}).get("spike_pips", 0.0),
                        "spike_atr_multiple": (rres.get("first_spike") or {}).get("spike_atr_multiple", 0.0),
                    }
                )
            except Exception as exc:
                logger.debug("Skipping custom spike ranking on %s: %s", rsym, exc)
        affected_ranking.sort(key=lambda r: r["confidence_pct"], reverse=True)

    return {
        "timeframe": body.timeframe.value,
        "analysis": primary,
        "affected_instruments_ranking": affected_ranking,
        "news_provider": news_payload.get("provider", "demo_reference"),
    }


@router.post("/analyst/query")
def query_ai_analyst(
    body: AnalystQueryRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Controlled read-only AI Market Analyst scoped strictly to the authorized workspace."""
    rt = _get_runtime(request, workspace, db=db)
    sym = body.symbol.upper().replace("/", "")
    try:
        account = rt.broker.get_account_snapshot(workspace_id=workspace.id)
    except Exception:
        ws_env = TradingEnvironment(workspace.trading_environment)
        account = AccountSnapshot(
            workspace_id=workspace.id,
            environment=ws_env,
            balance_usd=0.0,
            equity_usd=0.0,
            start_of_day_equity_usd=0.0,
            high_water_mark_equity_usd=0.0,
        )
    try:
        m15 = rt.get_bars_resilient(sym, Timeframe.M15, limit=180)
        h4 = rt.get_bars_resilient(sym, Timeframe.H4, limit=120)
    except BrokerConnectionError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    context = rt.intelligence.analyze(sym, m15, h4)
    cal = rt.calendar_service.get_calendar(horizon="weekly")
    open_pos = rt.broker.get_open_positions() if rt.broker.health_check() else []
    radar = rt.radar.scan(open_positions=open_pos).model_dump(mode="json")
    audits = rt.execution_engine.audit_ledger.list_records(workspace_id=workspace.id)
    closed = rt.get_closed_trades()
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
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Return verified real-time infrastructure health, latency, freshness & alerts."""
    rt = _get_runtime(request, workspace, db=db)
    broker_ok = rt.broker.health_check()
    tick_age: float | None = None
    if broker_ok:
        try:
            tick = rt.broker.get_latest_tick("EURUSD")
            tick_age = max(0.0, (utc_now() - tick.timestamp).total_seconds())
        except Exception:
            tick_age = None

    snap = request.app.state.observatory.snapshot(
        db_engine=request.app.state.db_engine,
        broker_healthy=broker_ok,
        latest_tick_age_seconds=tick_age,
        radar_status=rt.radar.status if broker_ok else "disconnected",
        calendar_health=rt.calendar_service.provider.health_status(),
    )
    scaling = getattr(request.app.state, "scaling", None)
    redis_ok = bool(scaling and getattr(scaling, "_redis_connected", False))
    snap["rate_limit_backend"] = "redis_distributed" if redis_ok else "in_memory_local"
    return snap
