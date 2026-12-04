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
from trading.intelligence.signal_parser import (
    SYMBOL_ALIAS_MAP,
    encode_signal_payload,
    parse_tap_signal,
    resolve_symbol_alias,
)
from trading.strategies.specialist_desks import resolve_desk_for_strategy

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}", tags=["Voting, Learner, Tap-to-Trade & Desks"])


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
