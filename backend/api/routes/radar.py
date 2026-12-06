"""CYRVANTA RADAR, 43-Pair Forex Coverage, Watchlists & Global Market Intelligence API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.authentication.dependencies import get_authorized_workspace, get_db_session, require_roles
from backend.database.models import UserModel, WorkspaceModel
from shared.constants.markets import ForexCategory, Timeframe, UserRole
from shared.schemas.trading import (
    InstrumentToggleRequest,
    RadarConfigRequest,
    WatchlistUpdateRequest,
)
from shared.utilities.logging import get_logger
from trading.intelligence.global_markets import (
    compute_correlation_observatory,
    compute_currency_strength_matrix,
    compute_liquidity_watch,
    compute_market_heatmap,
    get_global_trading_sessions,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}", tags=["Radar & Global Markets"])


def _get_runtime(request: Request, workspace: WorkspaceModel, db: Session | None = None):
    return request.app.state.runtime_manager.get_or_create(workspace, workspace.risk_config, db=db)


def _collect_pair_bars(rt, symbols: list[str], limit: int = 120):
    bars_map = {}
    ticks_map = {}
    for sym in symbols:
        try:
            bars = rt.get_bars_resilient(sym, Timeframe.M15, limit=limit)
            if bars:
                bars_map[sym] = bars
            ticks_map[sym] = rt.broker.get_latest_tick(sym)
        except Exception as exc:
            logger.debug("Skipping unavailable market symbol %s: %s", sym, exc)
    return bars_map, ticks_map


# --- CYRVANTA RADAR ---


@router.get("/radar/scan")
def radar_scan(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    open_positions = rt.broker.get_open_positions() if rt.broker.health_check() else []
    summary = rt.radar.scan(open_positions=open_positions)
    obs = getattr(request.app.state, "observatory", None)
    if obs is not None:
        obs.record_job_run("radar_scanner", status=summary.scanner_status)
    return {
        "config": rt.radar.get_config(),
        "scan": summary.model_dump(mode="json"),
    }


@router.post("/radar/start")
def radar_start(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    return {"status": rt.radar.start(), "config": rt.radar.get_config()}


@router.post("/radar/pause")
def radar_pause(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    return {"status": rt.radar.pause(), "config": rt.radar.get_config()}


@router.post("/radar/resume")
def radar_resume(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    return {"status": rt.radar.resume(), "config": rt.radar.get_config()}


@router.put("/radar/config")
def radar_configure(
    body: RadarConfigRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    cfg = rt.radar.configure(
        instrument_group=body.instrument_group,
        watchlist_name=body.watchlist_name,
        timeframes=body.timeframes,
        strategies=body.strategies,
        market_condition_filter=body.market_condition_filter,
        scan_interval_seconds=body.scan_interval_seconds,
        min_confluence_pct=body.min_confluence_pct,
        strict_grade_filter=body.strict_grade_filter,
    )
    return {"config": cfg}


# --- COMPLETE FOREX UNIVERSE & WATCHLISTS ---


@router.get("/markets/instruments")
def list_market_instruments(
    request: Request,
    category: ForexCategory | None = None,
    only_available: bool = False,
    only_enabled: bool = False,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    items = rt.symbol_mapper.list_instruments(
        category=category,
        only_available=only_available,
        only_enabled=only_enabled,
    )
    return {
        "coverage": rt.symbol_mapper.coverage_summary(),
        "count": len(items),
        "instruments": [i.model_dump(mode="json") for i in items],
    }


@router.put("/markets/instruments/{symbol}/toggle")
def toggle_instrument(
    symbol: str,
    body: InstrumentToggleRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    try:
        updated = rt.symbol_mapper.set_enabled(symbol, body.enabled)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {"instrument": updated.model_dump(mode="json")}


@router.get("/markets/watchlists")
def list_watchlists(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    return {"watchlists": rt.symbol_mapper.get_watchlists()}


@router.post("/markets/watchlists")
def upsert_watchlist(
    body: WatchlistUpdateRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    symbols = rt.symbol_mapper.upsert_watchlist(body.name, body.symbols)
    return {"name": body.name, "symbols": symbols}


@router.post("/markets/watchlists/{name}/add/{symbol}")
def add_watchlist_symbol(
    name: str,
    symbol: str,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    try:
        symbols = rt.symbol_mapper.add_to_watchlist(name, symbol)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {"name": name, "symbols": symbols}


# --- GLOBAL MARKET INTELLIGENCE ---


@router.get("/markets/sessions")
def global_sessions(
    timezone_name: str = "UTC",
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
) -> dict[str, Any]:
    return get_global_trading_sessions(user_timezone=timezone_name)


@router.get("/markets/currency-strength")
def currency_strength(
    request: Request,
    lookback_bars: int = 24,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    syms = rt.symbol_mapper.resolve_scan_group("all")[:28]
    bars_map, _ = _collect_pair_bars(rt, syms, limit=max(60, lookback_bars * 2 + 5))
    return compute_currency_strength_matrix(bars_map, lookback_bars=lookback_bars)


@router.get("/markets/heatmap")
def market_heatmap(
    request: Request,
    group: str = "majors",
    lookback_bars: int = 24,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    syms = rt.symbol_mapper.resolve_scan_group(group)
    bars_map, _ = _collect_pair_bars(rt, syms, limit=max(40, lookback_bars + 10))
    return compute_market_heatmap(bars_map, lookback_bars=lookback_bars)


@router.get("/markets/correlations")
def correlation_observatory(
    request: Request,
    group: str = "majors",
    window: int = 60,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    syms = rt.symbol_mapper.resolve_scan_group(group)[:10]
    bars_map, _ = _collect_pair_bars(rt, syms, limit=max(80, window + 10))
    open_pos = rt.broker.get_open_positions() if rt.broker.health_check() else []
    return compute_correlation_observatory(bars_map, symbols=syms, window=window, open_positions=open_pos)


@router.get("/markets/liquidity")
def liquidity_watch(
    request: Request,
    group: str = "majors",
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    syms = rt.symbol_mapper.resolve_scan_group(group)
    bars_map, ticks_map = _collect_pair_bars(rt, syms, limit=40)
    return compute_liquidity_watch(ticks_map, bars_map)


@router.get("/markets/bars/{symbol}")
def market_bars(
    symbol: str,
    request: Request,
    timeframe: Timeframe = Timeframe.M15,
    limit: int = 100,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    sym = symbol.upper().replace("/", "")
    bars = rt.get_bars_resilient(sym, timeframe, limit=min(300, max(10, limit)))
    tick = rt.broker.get_latest_tick(sym)
    return {
        "symbol": sym,
        "timeframe": timeframe.value,
        "tick": tick.model_dump(mode="json"),
        "count": len(bars),
        "bars": [b.model_dump(mode="json") for b in bars],
    }
