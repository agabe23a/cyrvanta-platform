"""Additive Target-Spec API Routes: Multi-Timeframe Voting Engine, Optional Adaptive Learner,
Tap-to-Trade Signal Parser/Builder/Executor & 6 Specialist Desks Coordinator.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.authentication.dependencies import (
    get_authorized_workspace,
    get_db_session,
    record_security_audit,
    require_roles,
)
from backend.database.models import (
    TradeAuditLogModel,
    TradeOrderModel,
    UserModel,
    WorkspaceModel,
)
from backend.database.runtime_store import append_hash_chain_row
from shared.constants.markets import (
    OrderSide,
    OrderType,
    Timeframe,
    TradingEnvironment,
    UserRole,
    get_instrument_spec,
)
from shared.models.trading import OrderRequest
from shared.utilities.logging import get_logger
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.intelligence.signal_parser import (
    SYMBOL_ALIAS_MAP,
    encode_signal_payload,
    parse_tap_signal,
    resolve_symbol_alias,
)
from trading.strategies.specialist_desks import resolve_desk_for_strategy

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}", tags=["Voting, Learner, Tap-to-Trade & Desks"])
logger = get_logger(__name__)


def _get_runtime(request: Request, workspace: WorkspaceModel, db: Session | None = None):
    return request.app.state.runtime_manager.get_or_create(workspace, workspace.risk_config, db=db)


class LearnerToggleRequest(BaseModel):
    enabled: bool


class LearnerUnbenchRequest(BaseModel):
    symbol: str = Field(min_length=3, max_length=16)
    strategy_id: str = Field(min_length=2, max_length=64)


class TapParseRequest(BaseModel):
    text_or_link: str = Field(min_length=3, max_length=1024)


class TapBuildRequest(BaseModel):
    symbol: str = Field(min_length=2, max_length=16)
    side: OrderSide
    entry_price: float | None = Field(default=None, gt=0.0)
    stop_loss: float = Field(gt=0.0)
    take_profit: float = Field(gt=0.0)
    note: str = Field(default="", max_length=140)


class TapExecuteRequest(BaseModel):
    symbol: str = Field(min_length=2, max_length=16)
    side: OrderSide
    stop_loss: float = Field(gt=0.0)
    take_profit: float = Field(gt=0.0)
    desk_id: str | None = None
    explicit_confirmed: bool = False
    note: str = Field(default="", max_length=140)


# --- 1. MULTI-TIMEFRAME WEIGHTED VOTING ENGINE & HARD PRE-TRADE BLOCKS ---


@router.get("/voting/evaluate")
def evaluate_multi_timeframe_vote(
    request: Request,
    symbol: str = "EURUSD",
    enforce_market_hours: bool = False,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Run multi-timeframe (M15/H1/H4) weighted voting with hard pre-trade gates & honest decision support."""
    rt = _get_runtime(request, workspace, db=db)
    sym = symbol.upper().replace("/", "")
    try:
        tick = rt.broker.get_latest_tick(sym)
        m15 = rt.broker.get_historical_bars(sym, Timeframe.M15, limit=160)
        h1 = rt.broker.get_historical_bars(sym, Timeframe.H1, limit=120)
        h4 = rt.broker.get_historical_bars(sym, Timeframe.H4, limit=100)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    active_news: list[str] = []
    if rt.risk_engine.limits.economic_blackout_enabled:
        active_news = rt.calendar_service.get_active_blackout_events(sym)

    env = TradingEnvironment(workspace.trading_environment)
    res = rt.voting_engine.evaluate(
        symbol=sym,
        tick=tick,
        m15_bars=m15,
        h1_bars=h1,
        h4_bars=h4,
        active_high_impact_news=active_news,
        max_drawdown_limit_pct=rt.risk_engine.limits.max_drawdown_pct,
        environment=env,
        enforce_market_hours=enforce_market_hours,
    )
    return res.model_dump(mode="json")


# --- 2. OPTIONAL ADAPTIVE LEARNER ---


@router.get("/learner")
def get_adaptive_learner(
    request: Request,
    symbol: str | None = None,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    env = TradingEnvironment(workspace.trading_environment)
    return {
        "environment": env.value,
        "config": rt.adaptive_learner.config.model_dump(mode="json"),
        "performance": rt.adaptive_learner.list_performance(environment=env, symbol=symbol),
    }


@router.put("/learner/toggle")
def toggle_adaptive_learner(
    body: LearnerToggleRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    cfg = rt.adaptive_learner.set_enabled(body.enabled)
    request.app.state.runtime_manager.persist_intelligence_state(db, rt)
    record_security_audit(
        db,
        action="strategy.adaptive_learner.toggle",
        resource=f"workspace:{workspace.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details={"enabled": cfg.enabled},
    )
    return {"config": cfg.model_dump(mode="json")}


@router.post("/learner/unbench")
def unbench_strategy_on_market(
    body: LearnerUnbenchRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    env = TradingEnvironment(workspace.trading_environment)
    ok = rt.adaptive_learner.unbench(body.symbol, body.strategy_id, environment=env)
    request.app.state.runtime_manager.persist_intelligence_state(db, rt)
    return {"unbenched": ok, "symbol": body.symbol.upper(), "strategy_id": body.strategy_id}


# --- 3. TAP-TO-TRADE SIGNAL PARSER, BUILDER & EXPLICIT-CONFIRMATION EXECUTION ---


@router.post("/tap-to-trade/parse")
def parse_tap_to_trade_signal(
    body: TapParseRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Parse free-text signal or encoded URL, resolve aliases, size risk-throttled lots & flag warnings."""
    rt = _get_runtime(request, workspace, db=db)
    try:
        parsed = parse_tap_signal(body.text_or_link)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    sym = parsed.resolved_symbol
    account = rt.broker.get_account_snapshot(workspace_id=workspace.id)
    try:
        tick = rt.broker.get_latest_tick(sym)
        live_ref = tick.ask if parsed.side == OrderSide.BUY else tick.bid
        spread_pips = tick.spread_pips
    except Exception:
        spec = get_instrument_spec(sym)
        live_ref = parsed.entry_price or spec.reference_price
        spread_pips = round(spec.default_max_spread_pips * 0.35, 2)

    throttle = rt.risk_engine.drawdown_throttle.evaluate(
        drawdown_pct=account.drawdown_pct,
        configured_max_risk_pct=rt.risk_engine.limits.max_per_trade_pct,
    )
    entry_for_size = parsed.entry_price or live_ref
    sizing = rt.risk_engine.sizer.calculate(
        symbol=sym,
        equity_usd=account.equity_usd,
        entry_price=entry_for_size,
        stop_loss=parsed.stop_loss,
        risk_pct=throttle.effective_risk_pct,
        max_position_lots=rt.risk_engine.limits.max_position_lots,
        leverage=rt.risk_engine.limits.leverage,
        account_lot_mode=rt.risk_engine.limits.account_lot_mode,
        adaptive_micro_sizing=rt.risk_engine.limits.adaptive_micro_sizing,
    )

    warnings = list(parsed.warnings)
    spec = get_instrument_spec(sym)
    if spread_pips > spec.default_max_spread_pips:
        warnings.append(
            f"Live spread ({spread_pips:.2f}p) exceeds instrument cap ({spec.default_max_spread_pips:.1f}p)."
        )
    if parsed.entry_price is not None and live_ref > 0:
        drift_pct = abs(parsed.entry_price - live_ref) / live_ref * 100.0
        if drift_pct > 1.5:
            warnings.append(
                f"Signal entry ({parsed.entry_price}) differs from live price ({live_ref}) "
                f"by {drift_pct:.2f}%."
            )
    if throttle.active_scale_pct < 100.0:
        warnings.append(
            f"Drawdown Throttle active ({throttle.active_scale_pct:.0f}%): risk auto-scaled to "
            f"{throttle.effective_risk_pct:.2f}% per trade."
        )
    if sizing.guidance:
        warnings.append(sizing.guidance)

    return {
        "parsed": parsed.model_dump(mode="json"),
        "live_market_price": round(live_ref, spec.digits),
        "live_spread_pips": round(spread_pips, 2),
        "sizing": {
            "lots": sizing.lots,
            "units": sizing.units,
            "risk_usd": sizing.risk_usd,
            "risk_pct": sizing.risk_pct,
            "stop_loss_pips": sizing.stop_loss_pips,
            "lot_mode": sizing.effective_lot_mode.value,
        },
        "drawdown_throttle": throttle.model_dump(mode="json"),
        "warnings": warnings,
        "shareable_path": f"/trade?tap={parsed.encoded_token}",
        "known_aliases_sample": dict(list(SYMBOL_ALIAS_MAP.items())[:14]),
    }


@router.post("/tap-to-trade/build")
def build_shareable_tap_signal(
    body: TapBuildRequest,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
) -> dict[str, Any]:
    """Encode a structured trade idea into a shareable Tap-to-Trade link and formatted text."""
    try:
        resolved, alias_applied = resolve_symbol_alias(body.symbol)
        token_str = encode_signal_payload(
            symbol=resolved,
            side=body.side,
            stop_loss=body.stop_loss,
            take_profit=body.take_profit,
            entry_price=body.entry_price,
            note=body.note,
        )
        parsed = parse_tap_signal(token_str)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return {
        "resolved_symbol": resolved,
        "alias_applied": alias_applied,
        "encoded_token": token_str,
        "shareable_path": f"/trade?tap={token_str}",
        "formatted_text": (
            f"{body.side.value.upper()} {resolved} "
            f"{body.entry_price if body.entry_price else 'MARKET'} "
            f"SL {body.stop_loss} TP {body.take_profit}"
        ),
        "parsed": parsed.model_dump(mode="json"),
    }


@router.post("/tap-to-trade/execute")
def execute_tap_to_trade_signal(
    body: TapExecuteRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Execute a Tap-to-Trade signal ONLY after explicit user confirmation + full Risk Engine gating."""
    if not body.explicit_confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation (explicit_confirmed=true) is required before Tap-to-Trade.",
        )

    rt = _get_runtime(request, workspace, db=db)
    try:
        sym, _ = resolve_symbol_alias(body.symbol)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    tick = rt.broker.get_latest_tick(sym)
    ref_price = tick.ask if body.side == OrderSide.BUY else tick.bid
    m15_bars = rt.broker.get_historical_bars(sym, Timeframe.M15, limit=120)
    h4_bars = rt.broker.get_historical_bars(sym, Timeframe.H4, limit=80)
    ctx = rt.intelligence.analyze(sym, m15_bars, h4_bars)
    guardrail_blocks = rt.guardrails.evaluate(workspace_id=workspace.id, symbol=sym, tick=tick, context=ctx)
    if guardrail_blocks:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=" | ".join(guardrail_blocks))

    desk_id = body.desk_id or "desk_house"
    order = OrderRequest(
        workspace_id=workspace.id,
        symbol=sym,
        side=body.side,
        order_type=OrderType.MARKET,
        requested_price=ref_price,
        stop_loss=body.stop_loss,
        take_profit=body.take_profit,
        trailing_stop=True,
        strategy_id="tap_to_trade",
        approved_by_user_id=user.id,
        environment=TradingEnvironment(workspace.trading_environment),
    )
    approval, report, audit = rt.execution_engine.submit_with_risk_check(order)

    db.add(
        TradeOrderModel(
            workspace_id=workspace.id,
            client_order_id=order.client_order_id,
            broker_order_id=report.broker_order_id,
            risk_approval_id=approval.approval_id,
            symbol=order.symbol,
            side=order.side.value,
            order_type=order.order_type.value,
            requested_lots=report.requested_lots,
            filled_lots=report.filled_lots,
            requested_price=report.requested_price,
            fill_price=report.fill_price,
            stop_loss=order.stop_loss,
            take_profit=order.take_profit,
            slippage_pips=report.slippage_pips,
            commission_usd=report.commission_usd,
            status=report.status.value,
            strategy_id=order.strategy_id,
            strategy_version=order.strategy_version,
            desk_id=desk_id,
            environment=workspace.trading_environment,
        )
    )
    db.add(
        TradeAuditLogModel(
            workspace_id=workspace.id,
            client_order_id=order.client_order_id,
            strategy_id=order.strategy_id,
            strategy_version=order.strategy_version,
            accepted=approval.approved,
            record_json=audit.model_dump_json(),
        )
    )
    db.commit()

    chain_entry = rt.passport_ledger.append(
        workspace_id=workspace.id,
        event_type="tap_to_trade_order",
        payload={
            "client_order_id": order.client_order_id,
            "symbol": sym,
            "side": body.side.value,
            "desk_id": desk_id,
            "approved": approval.approved,
            "fill_price": report.fill_price,
        },
        summary=f"Tap-to-Trade {body.side.value.upper()} {sym} [{desk_id}]",
    )
    append_hash_chain_row(db, chain_entry)
    if approval.approved:
        rt.broker_xray.record_realized_fill(rt.broker.broker_name, report.slippage_pips)
        request.app.state.runtime_manager.persist_broker_state(db, rt)

    return {
        "desk_id": desk_id,
        "environment": workspace.trading_environment,
        "risk_approval": approval.model_dump(mode="json"),
        "execution": report.model_dump(mode="json"),
        "passport_entry_hash": chain_entry.entry_hash,
    }


# --- 4. SPECIALIST DESKS ARENA (6 DESKS + DESK TAGGING + PER-DESK P&L + AUTO-REST) ---


@router.get("/desks")
def list_specialist_desks(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    env = TradingEnvironment(workspace.trading_environment)
    return {
        "environment": env.value,
        "desks": rt.specialist_desks.list_desks(environment=env),
    }


@router.get("/desks/evaluate")
def evaluate_specialist_desks(
    request: Request,
    symbol: str = "EURUSD",
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Evaluate all 6 Specialist Desks on `symbol` under shared risk limits (Demo/Live isolated)."""
    rt = _get_runtime(request, workspace, db=db)
    sym = symbol.upper().replace("/", "")
    tick = rt.broker.get_latest_tick(sym)
    m15 = rt.broker.get_historical_bars(sym, Timeframe.M15, limit=160)
    h4 = rt.broker.get_historical_bars(sym, Timeframe.H4, limit=100)
    env = TradingEnvironment(workspace.trading_environment)
    return rt.specialist_desks.evaluate_symbol(
        symbol=sym,
        tick=tick,
        m15_bars=m15,
        h4_bars=h4,
        coordinator=rt.strategy_coordinator,
        intelligence=rt.intelligence,
        environment=env,
    )


@router.post("/desks/{desk_id}/resume")
def resume_resting_desk(
    desk_id: str,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    env = TradingEnvironment(workspace.trading_environment)
    try:
        st = rt.specialist_desks.resume_desk(desk_id, environment=env)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    request.app.state.runtime_manager.persist_intelligence_state(db, rt)
    record_security_audit(
        db,
        action="desks.resume",
        resource=f"desk:{desk_id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details={"environment": env.value},
    )
    return {"resumed": True, "desk": st.model_dump(mode="json")}


def resolve_desk_tag(strategy_id: str) -> str:
    return resolve_desk_for_strategy(strategy_id)


# --- 5. RIVAL INNOVATION #1: SHADOW PLAYBOOK TWIN & MAE/MFE FORENSICS ---


class SkippedAPlusRequest(BaseModel):
    symbol: str = Field(min_length=3, max_length=16)
    side: OrderSide
    entry_price: float = Field(gt=0.0)
    stop_loss: float = Field(gt=0.0)
    take_profit: float = Field(gt=0.0)
    confluence_pct: float = Field(default=85.0, ge=0.0, le=100.0)


@router.get("/shadow-playbook")
def get_shadow_playbook_summary(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Return Rule-Compliant Shadow Twin vs Realized P&L & MAE/MFE Forensics (Demo/Live isolated)."""
    rt = _get_runtime(request, workspace, db=db)
    env = TradingEnvironment(workspace.trading_environment)
    # Refresh live open-position MAE/MFE excursions against latest broker ticks
    for pos in rt.broker.get_open_positions():
        try:
            t = rt.broker.get_latest_tick(pos.symbol)
            cur = t.bid if pos.side == OrderSide.BUY else t.ask
            rt.shadow_playbook.update_excursion(trade_id=pos.position_id, current_price=cur, environment=env)
        except Exception as exc:
            logger.debug("Non-fatal tick/position item skipped: %s", exc)
    return rt.shadow_playbook.summary(environment=env)


@router.post("/shadow-playbook/skipped-a-plus")
def record_skipped_a_plus_setup(
    body: SkippedAPlusRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    env = TradingEnvironment(workspace.trading_environment)
    rec = rt.shadow_playbook.record_skipped_a_plus(
        symbol=body.symbol,
        side=body.side.value,
        entry_price=body.entry_price,
        stop_loss=body.stop_loss,
        take_profit=body.take_profit,
        confluence_pct=body.confluence_pct,
        environment=env,
    )
    request.app.state.runtime_manager.persist_intelligence_state(db, rt)
    return {"recorded": True, "item": rec.model_dump(mode="json")}


# --- 6. RIVAL INNOVATION #5: HYBRID COPILOT & PROP-SHIELD MULTI-ACCOUNT COPIER ---


class HybridCopilotConfigPatch(BaseModel):
    enabled: bool | None = None
    manage_manual_trades: bool | None = None
    atr_break_even_trigger_r: float | None = Field(default=None, ge=0.4, le=3.0)
    break_even_offset_pips: float | None = Field(default=None, ge=0.0, le=10.0)
    trailing_stop_enabled: bool | None = None
    multi_tp_enabled: bool | None = None
    pre_news_derisk_enabled: bool | None = None
    pre_news_minutes: int | None = Field(default=None, ge=2, le=60)
    pre_news_trim_pct: float | None = Field(default=None, ge=10.0, le=100.0)
    weekend_gap_guard_enabled: bool | None = None


class PropFollowerUpsertRequest(BaseModel):
    account_id: str | None = None
    label: str = Field(min_length=2, max_length=120)
    broker_type: str = "ic_markets_demo"
    firm_profile: str = "ftmo_100k"
    balance_usd: float = Field(gt=0.0)
    equity_usd: float | None = Field(default=None, gt=0.0)
    daily_loss_used_pct: float = Field(default=0.0, ge=0.0, le=20.0)
    max_daily_loss_pct: float = Field(default=4.5, gt=0.5, le=15.0)
    drawdown_pct: float = Field(default=0.0, ge=0.0, le=30.0)
    risk_per_trade_pct: float = Field(default=0.5, gt=0.05, le=3.0)
    enabled: bool = True


class PropCopyPlanRequest(BaseModel):
    symbol: str = Field(min_length=3, max_length=16)
    side: OrderSide
    entry_price: float | None = Field(default=None, gt=0.0)
    stop_loss: float = Field(gt=0.0)
    take_profit: float = Field(gt=0.0)


@router.get("/hybrid-copilot")
def get_hybrid_copilot_status(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Return Hybrid Copilot 24/7 trade hygiene recommendations & Prop-Shield copier followers."""
    rt = _get_runtime(request, workspace, db=db)
    env = TradingEnvironment(workspace.trading_environment)
    positions = rt.broker.get_open_positions()
    ticks = {}
    news_map: dict[str, list[str]] = {}
    for p in positions:
        try:
            ticks[p.symbol] = rt.broker.get_latest_tick(p.symbol)
            news_map[p.symbol] = rt.calendar_service.get_active_blackout_events(
                p.symbol,
                pre_minutes=rt.hybrid_copilot.config.pre_news_minutes,
                post_minutes=5,
            )
        except Exception as exc:
            logger.debug("Non-fatal tick/position item skipped: %s", exc)
    hygiene = rt.hybrid_copilot.evaluate_hygiene(
        positions=positions,
        ticks=ticks,
        active_high_impact_news=news_map,
    )
    return {
        "environment": env.value,
        "config": rt.hybrid_copilot.config.model_dump(mode="json"),
        "followers": rt.hybrid_copilot.list_followers(environment=env),
        "open_positions_monitored": len(positions),
        "hygiene_actions": [a.model_dump(mode="json") for a in hygiene],
    }


@router.put("/hybrid-copilot/config")
def update_hybrid_copilot_config(
    body: HybridCopilotConfigPatch,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    cfg = rt.hybrid_copilot.update_config(body.model_dump(exclude_none=True))
    request.app.state.runtime_manager.persist_intelligence_state(db, rt)
    return {"config": cfg.model_dump(mode="json")}


@router.post("/hybrid-copilot/followers")
def upsert_prop_copier_follower(
    body: PropFollowerUpsertRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    from uuid import uuid4

    from trading.execution.hybrid_copilot import PropFollowerAccount

    rt = _get_runtime(request, workspace, db=db)
    acct = PropFollowerAccount(
        account_id=body.account_id or f"prop_{uuid4().hex[:8]}",
        label=body.label,
        broker_type=body.broker_type,
        firm_profile=body.firm_profile,
        environment=workspace.trading_environment,
        balance_usd=body.balance_usd,
        equity_usd=body.equity_usd or body.balance_usd,
        daily_loss_used_pct=body.daily_loss_used_pct,
        max_daily_loss_pct=body.max_daily_loss_pct,
        drawdown_pct=body.drawdown_pct,
        risk_per_trade_pct=body.risk_per_trade_pct,
        enabled=body.enabled,
    )
    saved = rt.hybrid_copilot.upsert_follower(acct)
    request.app.state.runtime_manager.persist_intelligence_state(db, rt)
    return {"follower": saved.model_dump(mode="json")}


@router.delete("/hybrid-copilot/followers/{account_id}")
def delete_prop_copier_follower(
    account_id: str,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    removed = rt.hybrid_copilot.remove_follower(account_id)
    request.app.state.runtime_manager.persist_intelligence_state(db, rt)
    return {"deleted": removed, "account_id": account_id}


@router.post("/hybrid-copilot/plan-copy")
def plan_prop_multi_account_copy(
    body: PropCopyPlanRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Compute Prop-Shield-protected per-account lots across all configured follower accounts."""
    rt = _get_runtime(request, workspace, db=db)
    sym = body.symbol.upper().replace("/", "")
    entry = body.entry_price
    if entry is None:
        t = rt.broker.get_latest_tick(sym)
        entry = t.ask if body.side == OrderSide.BUY else t.bid
    return rt.hybrid_copilot.plan_prop_copy(
        symbol=sym,
        side=body.side,
        entry_price=entry,
        stop_loss=body.stop_loss,
        take_profit=body.take_profit,
        environment=TradingEnvironment(workspace.trading_environment),
    )


# --- 7. SMART & STRICT A+ 4-LEG SCALP BURST & ATOMIC IMMEDIATE-CUT ---


class ScalpBurstExecuteRequest(BaseModel):
    symbol: str = Field(min_length=3, max_length=16)
    side: OrderSide
    stop_loss: float = Field(gt=0.0)
    setup_grade: str = Field(default="A+")
    confluence_pct: float = Field(default=85.0, ge=0.0, le=100.0)
    legs_count: int = Field(default=4, ge=2, le=4)
    immediate_cut_adverse_r: float = Field(default=0.45, ge=0.2, le=0.95)
    max_hold_seconds: int = Field(default=600, ge=60, le=3600)
    explicit_confirmed: bool = False


@router.get("/scalp-bursts")
def list_scalp_bursts(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    env = TradingEnvironment(workspace.trading_environment)
    return {
        "environment": env.value,
        "bursts": rt.scalp_burst.list_bursts(environment=env),
    }


@router.post("/scalp-burst/execute")
def execute_a_plus_scalp_burst(
    body: ScalpBurstExecuteRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Execute strict A+ 2-4 leg same-pair scalp burst conserving 100% of single-trade risk budget."""
    if not body.explicit_confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation (explicit_confirmed=true) is required for Smart Scalp Burst.",
        )
    rt = _get_runtime(request, workspace, db=db)
    sym = body.symbol.upper().replace("/", "")
    env = TradingEnvironment(workspace.trading_environment)
    tick = rt.broker.get_latest_tick(sym)
    entry_px = tick.ask if body.side == OrderSide.BUY else tick.bid

    # Strict Risk Budget calculation: total across ALL 4 legs <= 1x Drawdown-Throttled risk & exposure cap
    acct = rt.broker.get_account_snapshot(workspace_id=workspace.id)
    throttle = rt.risk_engine.drawdown_throttle.evaluate(
        drawdown_pct=acct.drawdown_pct,
        configured_max_risk_pct=rt.risk_engine.limits.max_per_trade_pct,
    )
    rem_total_exp = max(
        0.0,
        (acct.equity_usd * (rt.risk_engine.limits.max_exposure_pct / 100.0)) - acct.total_exposure_usd,
    )
    rem_sym_exp = max(
        0.0,
        (acct.equity_usd * (rt.risk_engine.limits.max_single_instrument_exposure_pct / 100.0))
        - acct.exposure_by_symbol_usd.get(sym, 0.0),
    )
    sizing = rt.risk_engine.sizer.calculate(
        symbol=sym,
        equity_usd=acct.equity_usd,
        entry_price=entry_px,
        stop_loss=body.stop_loss,
        risk_pct=throttle.effective_risk_pct,
        max_position_lots=rt.risk_engine.limits.max_position_lots,
        leverage=rt.risk_engine.limits.leverage,
        max_additional_exposure_usd=min(rem_total_exp, rem_sym_exp),
        account_lot_mode=rt.risk_engine.limits.account_lot_mode,
        adaptive_micro_sizing=rt.risk_engine.limits.adaptive_micro_sizing,
    )
    try:
        plan = rt.scalp_burst.plan_burst(
            symbol=sym,
            side=body.side,
            entry_price=entry_px,
            stop_loss=body.stop_loss,
            total_approved_lots=sizing.lots,
            total_risk_pct=throttle.effective_risk_pct,
            setup_grade=body.setup_grade,
            confluence_pct=body.confluence_pct,
            entry_spread_pips=tick.spread_pips,
            legs_count=body.legs_count,
            immediate_cut_adverse_r=body.immediate_cut_adverse_r,
            max_hold_seconds=body.max_hold_seconds,
            environment=env,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    leg_reports: list[dict[str, Any]] = []
    opened_ids: list[str] = []
    for leg in plan.legs:
        before_ids = {p.position_id for p in rt.broker.get_open_positions()}
        order = OrderRequest(
            workspace_id=workspace.id,
            symbol=sym,
            side=body.side,
            order_type=OrderType.MARKET,
            requested_price=entry_px,
            stop_loss=leg.stop_loss,
            take_profit=leg.take_profit,
            requested_lots=leg.lots,
            trailing_stop=leg.role == "RUNNER",
            strategy_id="smart_a_plus_scalp_burst",
            approved_by_user_id=user.id,
            environment=env,
            metadata={
                "scalp_burst_id": plan.burst_id,
                "scalp_burst_grade": "A+",
                "scalp_burst_leg_index": leg.leg_index,
                "scalp_burst_role": leg.role,
            },
        )
        approval, report, audit = rt.execution_engine.submit_with_risk_check(order)
        if approval.approved:
            after_pos = rt.broker.get_open_positions()
            new_pos = [p for p in after_pos if p.position_id not in before_ids]
            if new_pos:
                opened_ids.append(new_pos[0].position_id)
                rt.shadow_playbook.register_entry(
                    trade_id=new_pos[0].position_id,
                    symbol=sym,
                    side=body.side,
                    entry_price=report.fill_price or entry_px,
                    stop_loss=leg.stop_loss,
                    take_profit=leg.take_profit,
                    lots=report.filled_lots,
                    environment=env,
                )
        db.add(
            TradeOrderModel(
                workspace_id=workspace.id,
                client_order_id=order.client_order_id,
                broker_order_id=report.broker_order_id,
                risk_approval_id=approval.approval_id,
                symbol=sym,
                side=body.side.value,
                order_type=order.order_type.value,
                requested_lots=report.requested_lots,
                filled_lots=report.filled_lots,
                requested_price=report.requested_price,
                fill_price=report.fill_price,
                stop_loss=leg.stop_loss,
                take_profit=leg.take_profit,
                slippage_pips=report.slippage_pips,
                commission_usd=report.commission_usd,
                status=report.status.value,
                strategy_id=order.strategy_id,
                strategy_version=order.strategy_version,
                desk_id="desk_breakout",
                environment=workspace.trading_environment,
            )
        )
        db.add(
            TradeAuditLogModel(
                workspace_id=workspace.id,
                client_order_id=order.client_order_id,
                strategy_id=order.strategy_id,
                strategy_version=order.strategy_version,
                accepted=approval.approved,
                record_json=audit.model_dump_json(),
            )
        )
        leg_reports.append(
            {
                "leg_index": leg.leg_index,
                "role": leg.role,
                "approved": approval.approved,
                "lots": report.filled_lots,
                "fill_price": report.fill_price,
                "take_profit": leg.take_profit,
                "rejections": approval.rejection_reasons,
            }
        )
    db.commit()
    active_burst = rt.scalp_burst.register_active(plan, opened_ids)
    request.app.state.runtime_manager.persist_broker_state(db, rt)
    request.app.state.runtime_manager.persist_intelligence_state(db, rt)
    return {
        "burst": active_burst.model_dump(mode="json"),
        "legs_filled": len(opened_ids),
        "leg_reports": leg_reports,
    }


@router.post("/scalp-burst/{burst_id}/cut-now")
def immediate_cut_scalp_burst(
    burst_id: str,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Atomically cut ALL open legs in a live Scalp Burst immediately (1-click scalp exit)."""
    rt = _get_runtime(request, workspace, db=db)
    env = TradingEnvironment(workspace.trading_environment)
    burst = rt.scalp_burst._bursts.get(burst_id)
    if burst is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Scalp burst '{burst_id}' not found."
        )

    closed_count = 0
    open_ids = {p.position_id for p in rt.broker.get_open_positions()}
    for pid in list(burst.position_ids):
        if pid not in open_ids:
            continue
        try:
            rt.execution_engine.close_position(pid, reason=f"scalp_immediate_cut:{user.id}")
            closed_count += 1
            if isinstance(rt.broker, SimulatedDemoBrokerAdapter) and rt.broker.closed_trades:
                lc = rt.broker.closed_trades[-1]
                rt.shadow_playbook.close_trade(
                    trade_id=pid,
                    actual_exit_price=lc.exit_price,
                    realized_pnl_usd=lc.net_pnl_usd,
                    environment=env,
                )
        except Exception as exc:
            logger.debug("Non-fatal tick/position item skipped: %s", exc)

    updated = rt.scalp_burst.mark_cut(
        burst_id, f"Manual immediate cut by user ({closed_count} leg(s) exited)."
    )
    request.app.state.runtime_manager.persist_broker_state(db, rt)
    request.app.state.runtime_manager.persist_intelligence_state(db, rt)
    return {
        "burst_id": burst_id,
        "legs_closed": closed_count,
        "burst": updated.model_dump(mode="json") if updated else None,
    }
