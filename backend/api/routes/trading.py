"""Trading status, autonomy mode, advisory intelligence, risk-gated orders & reconciliation routes."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.authentication.dependencies import (
    get_app_settings,
    get_authorized_workspace,
    get_db_session,
    record_security_audit,
    require_roles,
)
from backend.config import Settings
from backend.database.models import (
    UserModel,
    WorkspaceModel,
)
from backend.database.runtime_store import (
    delete_price_alert_row,
    save_bot_config,
    sync_risk_watermark,
    upsert_price_alert,
    upsert_proposal,
)
from shared.constants.markets import (
    AccountLotMode,
    OrderType,
    Timeframe,
    TradingEnvironment,
    UserRole,
    get_instrument_spec,
)
from shared.models.trading import AccountSnapshot, OrderRequest
from shared.schemas.trading import (
    AutonomyModeUpdateRequest,
    BotConfigUpdateRequest,
    DemoCapitalUpdateRequest,
    OrderSubmitRequest,
    PositionCalculatorRequest,
    PositionModifyRequest,
    PriceAlertCreateRequest,
    ProposalRejectRequest,
    TradingStylePresetRequest,
)
from shared.utilities.exceptions import BrokerConnectionError
from shared.utilities.logging import get_logger
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.market_data.alerts import AlertCondition

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/trading", tags=["Trading"])


def _get_runtime(request: Request, workspace: WorkspaceModel, db: Session | None = None):
    return request.app.state.runtime_manager.get_or_create(workspace, workspace.risk_config, db=db)


@router.get("/status")
def trading_status(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    ws_env = TradingEnvironment(workspace.trading_environment)
    broker_error: str | None = None
    broker_healthy = False
    try:
        broker_healthy = rt.broker.health_check()
        account = rt.broker.get_account_snapshot(workspace_id=workspace.id)
        if account.equity_usd > 0:
            account = sync_risk_watermark(db, workspace.id, account)
    except BrokerConnectionError as exc:
        broker_error = str(exc)
        account = AccountSnapshot(
            workspace_id=workspace.id,
            environment=ws_env,
            balance_usd=0.0,
            equity_usd=0.0,
            start_of_day_equity_usd=0.0,
            high_water_mark_equity_usd=0.0,
        )
    except Exception as exc:
        broker_error = str(exc)
        account = AccountSnapshot(
            workspace_id=workspace.id,
            environment=ws_env,
            balance_usd=0.0,
            equity_usd=0.0,
            start_of_day_equity_usd=0.0,
            high_water_mark_equity_usd=0.0,
        )

    tick_payload: dict[str, Any] | None = None
    try:
        tick = rt.broker.get_latest_tick("EURUSD")
        tick_payload = tick.model_dump(mode="json")
    except Exception as exc:
        broker_error = broker_error or str(exc)

    open_positions_payload: list[dict[str, Any]] = []
    try:
        open_positions_payload = [p.model_dump(mode="json") for p in rt.broker.get_open_positions()]
    except Exception as exc:
        broker_error = broker_error or str(exc)

    risk_status = rt.risk_engine.compute_risk_status(account)
    return {
        "workspace_id": workspace.id,
        "trading_environment": workspace.trading_environment,
        "allow_live_trading": settings.allow_live_trading,
        "demo_only": ws_env == TradingEnvironment.DEMO or not settings.allow_live_trading,
        "autonomy_mode": rt.risk_engine.state.autonomy_mode.value,
        "broker_adapter": rt.broker.broker_name,
        "broker_execution_supported": getattr(rt.broker, "execution_supported", True),
        "pending_orders_count": (
            len(rt.broker.get_pending_orders())
            if broker_healthy and hasattr(rt.broker, "get_pending_orders")
            else 0
        ),
        "broker_healthy": broker_healthy,
        "broker_error": broker_error,
        "active_broker_connection_id": rt.active_broker_connection_id,
        "risk_status": risk_status.value,
        "emergency_stop_active": rt.risk_engine.state.emergency_stop_active,
        "new_trades_disabled": rt.risk_engine.state.new_trades_disabled,
        "account": account.model_dump(mode="json"),
        "allocation_pct": rt.portfolio.allocation_percentages(account),
        "latest_eurusd_tick": tick_payload,
        "open_positions": open_positions_payload,
    }


@router.put("/mode")
def update_autonomy_mode(
    body: AutonomyModeUpdateRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    state = rt.risk_engine.set_autonomy_mode(
        body.autonomy_mode,
        authorized_strategies=set(body.authorized_strategies),
    )
    workspace.autonomy_mode = body.autonomy_mode.value
    db.commit()

    record_security_audit(
        db,
        action="trading.autonomy_mode.update",
        resource=f"workspace:{workspace.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        ip_address=request.client.host if request.client else None,
        details={
            "autonomy_mode": body.autonomy_mode.value,
            "authorized_strategies": body.authorized_strategies,
        },
    )
    return {
        "workspace_id": workspace.id,
        "autonomy_mode": state.autonomy_mode.value,
        "authorized_autonomous_strategies": sorted(state.authorized_autonomous_strategies),
    }


@router.get("/intelligence")
def market_intelligence(
    request: Request,
    symbol: str = "EURUSD",
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    m15 = rt.get_bars_resilient(symbol, Timeframe.M15, limit=180)
    h4 = rt.get_bars_resilient(symbol, Timeframe.H4, limit=120)
    context = rt.intelligence.analyze(symbol, m15, h4)
    insight = rt.intelligence.generate_advisory_insight(context)
    return {
        "context": context.model_dump(mode="json"),
        "advisory_insight": insight.model_dump(mode="json"),
    }


@router.post("/signals/evaluate")
def evaluate_signals(
    request: Request,
    symbol: str = "EURUSD",
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    m15 = rt.get_bars_resilient(symbol, Timeframe.M15, limit=180)
    h4 = rt.get_bars_resilient(symbol, Timeframe.H4, limit=120)
    signals = rt.strategy_coordinator.collect_signals(symbol, m15, h4)
    return {
        "symbol": symbol.upper().replace("/", ""),
        "signals_count": len(signals),
        "signals": [s.model_dump(mode="json") for s in signals],
    }


@router.post("/orders")
def submit_order(
    body: OrderSubmitRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    tick = rt.broker.get_latest_tick(body.symbol)
    ref_price = (
        float(body.requested_price)
        if (body.order_type != OrderType.MARKET and body.requested_price is not None)
        else (tick.ask if body.side.value == "buy" else tick.bid)
    )

    # Enforce user-compiled Custom Guardrails BEFORE submitting to Risk Engine (can only tighten safety)
    m15_bars = rt.get_bars_resilient(body.symbol, Timeframe.M15, limit=120)
    h4_bars = rt.get_bars_resilient(body.symbol, Timeframe.H4, limit=80)
    ctx = rt.intelligence.analyze(body.symbol, m15_bars, h4_bars)
    guardrail_blocks = rt.guardrails.evaluate(
        workspace_id=workspace.id, symbol=body.symbol, tick=tick, context=ctx
    )
    if guardrail_blocks:
        record_security_audit(
            db,
            action="trading.order.guardrail_block",
            resource=f"symbol:{body.symbol}",
            outcome="blocked",
            user_id=user.id,
            workspace_id=workspace.id,
            details={"blocks": guardrail_blocks},
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=" | ".join(guardrail_blocks),
        )

    order_kwargs: dict[str, Any] = {
        "workspace_id": workspace.id,
        "symbol": body.symbol,
        "side": body.side,
        "order_type": body.order_type,
        "requested_price": ref_price,
        "stop_loss": body.stop_loss,
        "take_profit": body.take_profit,
        "requested_lots": body.requested_lots,
        "trailing_stop": body.trailing_stop,
        "strategy_id": body.strategy_id,
        "approved_by_user_id": user.id,
        "environment": TradingEnvironment(workspace.trading_environment),
    }
    if body.client_order_id:
        order_kwargs["client_order_id"] = body.client_order_id

    order = OrderRequest(**order_kwargs)
    with rt.lock:
        before_ids = {p.position_id for p in rt.broker.get_open_positions()}
        approval, report, audit = rt.execution_engine.submit_with_risk_check(order)
        after_pos = rt.broker.get_open_positions()
        new_pos = [p for p in after_pos if p.position_id not in before_ids]
    passport_hash = request.app.state.runtime_manager.record_order_outcome(
        db,
        rt,
        workspace,
        order=order,
        approval=approval,
        report=report,
        audit=audit,
        position_id_hint=new_pos[0].position_id if new_pos else None,
    )

    return {
        "risk_approval": approval.model_dump(mode="json"),
        "execution": report.model_dump(mode="json"),
        "audit_id": audit.audit_id,
        "passport_entry_hash": passport_hash,
    }


@router.get("/positions")
def list_positions(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    try:
        positions = rt.broker.get_open_positions()
        return {
            "count": len(positions),
            "positions": [p.model_dump(mode="json") for p in positions],
            "broker_healthy": True,
        }
    except BrokerConnectionError as exc:
        return {
            "count": 0,
            "positions": [],
            "broker_healthy": False,
            "broker_error": str(exc),
        }


@router.post("/positions/{position_id}/close")
def close_position(
    position_id: str,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    try:
        with rt.lock:
            report = rt.execution_engine.close_position(position_id, reason=f"manual:{user.id}")
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    request.app.state.runtime_manager.record_close_outcome(
        db,
        rt,
        workspace,
        position_id=position_id,
    )
    record_security_audit(
        db,
        action="trading.position.close",
        resource=f"position:{position_id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details=json.loads(report.model_dump_json()),
    )
    return {"execution": report.model_dump(mode="json")}


@router.post("/reconcile")
def reconcile(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    report = rt.execution_engine.reconcile_positions(halt_on_mismatch=True)
    if not report.is_clean and workspace.risk_config is not None:
        workspace.risk_config.new_trades_disabled = True
        db.commit()
    return {
        "is_clean": report.is_clean,
        "report": report.model_dump(mode="json"),
    }


@router.post("/reconcile/adopt")
def adopt_external_broker_positions(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Adopt manually opened phone/terminal broker positions cleanly and resume trading."""
    rt = _get_runtime(request, workspace, db=db)
    result = rt.execution_engine.adopt_external_positions(actor=user.id)
    if workspace.risk_config is not None:
        workspace.risk_config.new_trades_disabled = False
        db.commit()
    request.app.state.runtime_manager.persist_broker_state(db, rt)
    record_security_audit(
        db,
        action="trading.reconcile.adopt",
        resource=f"workspace:{workspace.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details={"adopted_count": result["adopted_count"]},
    )
    return result


@router.post("/positions/sync-closed")
def sync_external_closed_trades(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Pull recently closed trades directly from connected MT5 / OANDA / Cloud MT5 brokers."""
    rt = _get_runtime(request, workspace, db=db)
    imported = request.app.state.runtime_manager.sync_external_broker_trades(db, rt, workspace)
    return {
        "imported_count": imported,
        "total_closed_trades": len(rt.get_closed_trades()),
    }


@router.get("/orders/pending")
def list_pending_orders(
    request: Request,
    symbol: str | None = None,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    items = (
        rt.broker.get_pending_orders(symbol=symbol)
        if hasattr(rt.broker, "get_pending_orders")
        else []
    )
    return {"count": len(items), "pending_orders": items}


@router.delete("/orders/pending")
def cancel_all_pending_orders(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    cancelled = rt.broker.cancel_pending_orders()
    request.app.state.runtime_manager.persist_broker_state(db, rt)
    return {"cancelled_count": cancelled}


@router.put("/demo-capital")
def update_demo_capital(
    body: DemoCapitalUpdateRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Adjust simulated demo equity (adaptive down to $10.00) and micro-sizing mode."""
    if workspace.trading_environment != TradingEnvironment.DEMO.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo capital adjustments are disabled on LIVE workspaces.",
        )
    rt = _get_runtime(request, workspace, db=db)
    if not isinstance(rt.broker, SimulatedDemoBrokerAdapter):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Demo capital reset is available only on the simulated demo broker.",
        )
    if body.account_lot_mode is not None:
        rt.risk_engine.limits.account_lot_mode = body.account_lot_mode
    rt.risk_engine.limits.adaptive_micro_sizing = body.adaptive_micro_sizing
    snap = rt.broker.set_demo_balance(body.balance_usd)
    request.app.state.runtime_manager.persist_broker_state(db, rt)
    return {
        "account": snap.model_dump(mode="json"),
        "account_lot_mode": rt.risk_engine.limits.account_lot_mode.value,
        "adaptive_micro_sizing": rt.risk_engine.limits.adaptive_micro_sizing,
    }


@router.post("/orders/preview")
def preview_order_risk(
    body: OrderSubmitRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Run non-mutating pre-trade Risk Engine calculation & sizing preview (supports $10+ equity)."""
    rt = _get_runtime(request, workspace, db=db)
    try:
        tick = rt.broker.get_latest_tick(body.symbol)
        ref_price = tick.ask if body.side.value == "buy" else tick.bid
        account = rt.broker.get_account_snapshot(workspace_id=workspace.id)
    except BrokerConnectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Connected broker is offline: {exc}",
        ) from exc

    rem_total = max(
        0.0,
        (account.equity_usd * (rt.risk_engine.limits.max_exposure_pct / 100.0)) - account.total_exposure_usd,
    )
    rem_sym = max(
        0.0,
        (account.equity_usd * (rt.risk_engine.limits.max_single_instrument_exposure_pct / 100.0))
        - account.exposure_by_symbol_usd.get(body.symbol.upper(), 0.0),
    )
    throttle = rt.risk_engine.drawdown_throttle.evaluate(
        drawdown_pct=account.drawdown_pct,
        configured_max_risk_pct=rt.risk_engine.limits.max_per_trade_pct,
    )
    acct_ccy = rt.risk_engine.limits.account_currency.upper()
    fx_rate = 1.0
    if acct_ccy != "USD":
        for pair, invert in ((f"{acct_ccy}USD", False), (f"USD{acct_ccy}", True)):
            try:
                t_fx = rt.broker.get_latest_tick(pair)
                if t_fx.mid > 0:
                    fx_rate = (1.0 / t_fx.mid) if invert else t_fx.mid
                    break
            except Exception as exc:
                logger.debug("FX conversion tick unavailable for %s: %s", pair, exc)

    size = rt.risk_engine.sizer.calculate(
        symbol=body.symbol,
        equity_usd=account.equity_usd,
        entry_price=ref_price,
        stop_loss=body.stop_loss,
        risk_pct=throttle.effective_risk_pct,
        max_position_lots=rt.risk_engine.limits.max_position_lots,
        leverage=rt.risk_engine.limits.leverage,
        requested_lots=body.requested_lots,
        max_additional_exposure_usd=min(rem_total, rem_sym) if body.requested_lots is None else None,
        account_lot_mode=rt.risk_engine.limits.account_lot_mode,
        adaptive_micro_sizing=rt.risk_engine.limits.adaptive_micro_sizing,
        account_currency=acct_ccy,
        account_to_usd_rate=fx_rate,
    )
    sl_dist = abs(ref_price - body.stop_loss)
    tp_dist = abs(body.take_profit - ref_price)
    rr = round(tp_dist / sl_dist, 2) if sl_dist > 0 else 0.0
    blackout = rt.calendar_service.get_active_blackout_events(body.symbol)
    return {
        "symbol": body.symbol.upper(),
        "side": body.side.value,
        "reference_price": ref_price,
        "spread_pips": round(tick.spread_pips, 2),
        "equity_usd": account.equity_usd,
        "account_currency": acct_ccy,
        "drawdown_throttle_scale_pct": throttle.active_scale_pct,
        "drawdown_throttle_status": throttle.status,
        "recommended_lots": size.lots,
        "recommended_units": size.units,
        "effective_lot_mode": size.effective_lot_mode.value,
        "estimated_risk_usd": size.risk_usd,
        "estimated_risk_pct": size.risk_pct,
        "stop_loss_pips": size.stop_loss_pips,
        "risk_reward_ratio": rr,
        "guidance": size.guidance,
        "active_blackout_events": blackout,
        "demo_only": (
            workspace.trading_environment == TradingEnvironment.DEMO.value
            or not settings.allow_live_trading
        ),
    }


@router.put("/positions/{position_id}")
def modify_position_sl_tp(
    position_id: str,
    body: PositionModifyRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Modify Stop Loss, Take Profit, or Trailing Stop on an open position (broker-persisted)."""
    rt = _get_runtime(request, workspace, db=db)
    with rt.lock:
        positions = rt.broker.get_open_positions()
        pos = next((p for p in positions if p.position_id == position_id), None)
        if pos is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"Position '{position_id}' not found."
            )
        try:
            evt = rt.position_manager.modify_sl_tp(
                pos,
                stop_loss=body.stop_loss,
                take_profit=body.take_profit,
                trailing_stop=body.trailing_stop,
                actor=user.id,
            )
            try:
                pos = rt.execution_engine.modify_position(
                    position_id,
                    stop_loss=pos.stop_loss,
                    take_profit=pos.take_profit,
                    trailing_stop=pos.trailing_stop,
                )
            except Exception as broker_mod_exc:
                logger.warning("Broker-side SL/TP modify warning for %s: %s", position_id, broker_mod_exc)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    request.app.state.runtime_manager.persist_broker_state(db, rt)
    record_security_audit(
        db,
        action="trading.position.modify",
        resource=f"position:{position_id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details=json.loads(evt.model_dump_json()),
    )
    return {
        "position": pos.model_dump(mode="json"),
        "adjustment": evt.model_dump(mode="json"),
    }


@router.get("/bot/status")
def bot_status(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Return Automation Bot Orchestrator configuration, pending proposals & recent cycles."""
    rt = _get_runtime(request, workspace, db=db)
    pending = rt.bot_orchestrator.list_proposals(only_pending=True)
    return {
        "workspace_id": workspace.id,
        "autonomy_mode": rt.risk_engine.state.autonomy_mode.value,
        "active_broker_connection_id": rt.active_broker_connection_id,
        "config": rt.bot_orchestrator.config.model_dump(mode="json"),
        "pending_proposals_count": len(pending),
        "recent_cycles": [c.model_dump(mode="json") for c in rt.bot_orchestrator.recent_cycles(15)],
        "position_adjustments": [e.model_dump(mode="json") for e in rt.position_manager.history()[:20]],
    }


@router.put("/bot/config")
def update_bot_config(
    body: BotConfigUpdateRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Update Automation Bot Orchestrator & Live Position Management rules."""
    rt = _get_runtime(request, workspace, db=db)
    patch = body.model_dump(exclude_none=True)
    updated = rt.bot_orchestrator.update_config(patch)
    save_bot_config(db, workspace.id, updated)
    record_security_audit(
        db,
        action="trading.bot.config_update",
        resource=f"workspace:{workspace.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details=patch,
    )
    return {"config": updated.model_dump(mode="json")}


@router.post("/bot/cycle")
def run_bot_cycle(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Trigger one deterministic bot cycle (manage SL/TP, scan Radar, stage proposals or auto-execute)."""
    rt = _get_runtime(request, workspace, db=db)
    with rt.lock:
        report = rt.bot_orchestrator.run_cycle()
        sl_tp_closed = rt.bot_orchestrator.drain_sl_tp_closed_ids()
        auto_events = rt.bot_orchestrator.drain_executed_events()
    for p in rt.bot_orchestrator.list_proposals(only_pending=True):
        upsert_proposal(db, p)
    mgr = request.app.state.runtime_manager
    for closed_pid in sl_tp_closed:
        mgr.record_close_outcome(db, rt, workspace, position_id=closed_pid)
    for ord_req, app_res, exec_rep, audit_rec in auto_events:
        mgr.record_order_outcome(
            db,
            rt,
            workspace,
            order=ord_req,
            approval=app_res,
            report=exec_rep,
            audit=audit_rec,
            event_type="bot_autonomous_order",
            summary=f"Bot {ord_req.symbol} {ord_req.side.value.upper()}",
            position_id_hint=exec_rep.position_id,
        )
    if (
        report.autonomous_orders_submitted > 0
        or report.position_adjustments > 0
        or sl_tp_closed
        or auto_events
    ):
        mgr.persist_broker_state(db, rt)
        mgr.persist_intelligence_state(db, rt)
    record_security_audit(
        db,
        action="trading.bot.cycle",
        resource=f"workspace:{workspace.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details={
            "cycle_id": report.cycle_id,
            "autonomy_mode": report.autonomy_mode,
            "proposals_staged": report.proposals_staged,
            "autonomous_orders_submitted": report.autonomous_orders_submitted,
            "position_adjustments": report.position_adjustments,
        },
    )
    return {
        "cycle": report.model_dump(mode="json"),
        "pending_proposals": [
            p.model_dump(mode="json") for p in rt.bot_orchestrator.list_proposals(only_pending=True)
        ],
    }


@router.get("/proposals")
def list_trade_proposals(
    request: Request,
    only_pending: bool = False,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    items = rt.bot_orchestrator.list_proposals(only_pending=only_pending)
    return {
        "count": len(items),
        "proposals": [p.model_dump(mode="json") for p in items],
    }


@router.post("/proposals/{proposal_id}/approve")
def approve_trade_proposal(
    proposal_id: str,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    with rt.lock:
        before_ids = {p.position_id for p in rt.broker.get_open_positions()}
        try:
            result = rt.bot_orchestrator.approve_proposal(proposal_id, user_id=user.id)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        executed_events = rt.bot_orchestrator.drain_executed_events()
        after_positions = rt.broker.get_open_positions()

    approved_prop = next(
        (p for p in rt.bot_orchestrator.list_proposals(only_pending=False) if p.proposal_id == proposal_id),
        None,
    )
    if approved_prop is not None:
        upsert_proposal(db, approved_prop)

    new_positions = [p for p in after_positions if p.position_id not in before_ids]
    mgr = request.app.state.runtime_manager
    for ord_req, app_res, exec_rep, audit_rec in executed_events:
        mgr.record_order_outcome(
            db,
            rt,
            workspace,
            order=ord_req,
            approval=app_res,
            report=exec_rep,
            audit=audit_rec,
            event_type="proposal_approved_order",
            summary=f"Approved Proposal {ord_req.symbol} {ord_req.side.value.upper()}",
            position_id_hint=exec_rep.position_id
            or (new_positions[0].position_id if new_positions else None),
        )

    mgr.persist_broker_state(db, rt)
    mgr.persist_intelligence_state(db, rt)

    record_security_audit(
        db,
        action="trading.proposal.approve",
        resource=f"proposal:{proposal_id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details={"audit_id": result["audit_id"]},
    )
    return result


@router.post("/proposals/{proposal_id}/reject")
def reject_trade_proposal(
    proposal_id: str,
    body: ProposalRejectRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    try:
        prop = rt.bot_orchestrator.reject_proposal(proposal_id, reason=body.reason)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    record_security_audit(
        db,
        action="trading.proposal.reject",
        resource=f"proposal:{proposal_id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details={"reason": body.reason},
    )
    return {"proposal": prop.model_dump(mode="json")}


@router.post("/calculator")
def workspace_position_calculator(
    body: PositionCalculatorRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Calculate adaptive $10+ position size, pip value, margin & R:R using live broker price."""
    rt = _get_runtime(request, workspace, db=db)
    sym = body.symbol.upper().replace("/", "")
    try:
        spec = get_instrument_spec(sym)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    try:
        tick = rt.broker.get_latest_tick(sym)
        ref_price = tick.mid
    except Exception:
        ref_price = spec.reference_price

    stop_loss = ref_price - (body.stop_loss_pips * spec.pip_size)
    size = rt.risk_engine.sizer.calculate(
        symbol=sym,
        equity_usd=body.equity_usd,
        entry_price=ref_price,
        stop_loss=stop_loss,
        risk_pct=body.risk_pct,
        max_position_lots=rt.risk_engine.limits.max_position_lots,
        leverage=body.leverage,
        account_lot_mode=body.account_lot_mode,
        adaptive_micro_sizing=body.adaptive_micro_sizing,
    )
    pip_val_per_std = spec.pip_value_per_standard_lot(ref_price)
    pip_val_pos = round(pip_val_per_std * size.lots, 4)
    return {
        "symbol": sym,
        "reference_price": round(ref_price, spec.digits),
        "equity_usd": body.equity_usd,
        "risk_pct": body.risk_pct,
        "stop_loss_pips": body.stop_loss_pips,
        "take_profit_pips": body.take_profit_pips,
        "risk_reward_ratio": round(body.take_profit_pips / body.stop_loss_pips, 2),
        "recommended_lots": size.lots,
        "recommended_units": size.units,
        "effective_lot_mode": size.effective_lot_mode.value,
        "pip_value_usd": pip_val_pos,
        "estimated_risk_usd": size.risk_usd,
        "estimated_risk_pct": size.risk_pct,
        "estimated_reward_usd": round(pip_val_pos * body.take_profit_pips, 4),
        "required_margin_usd": size.notional_exposure_usd,
        "guidance": size.guidance,
    }


@router.get("/alerts")
def list_price_alerts(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    alerts = rt.alert_engine.list_alerts(workspace.id)
    return {
        "count": len(alerts),
        "alerts": [a.model_dump(mode="json") for a in alerts],
    }


@router.post("/alerts", status_code=status.HTTP_201_CREATED)
def create_price_alert(
    body: PriceAlertCreateRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    alert = rt.alert_engine.create(
        workspace_id=workspace.id,
        symbol=body.symbol,
        condition=AlertCondition(body.condition),
        threshold=body.threshold,
        note=body.note,
    )
    upsert_price_alert(db, alert)
    return {"alert": alert.model_dump(mode="json")}


@router.delete("/alerts/{alert_id}")
def delete_price_alert(
    alert_id: str,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    if not rt.alert_engine.delete(alert_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")
    delete_price_alert_row(db, alert_id)
    return {"deleted": True, "alert_id": alert_id}


@router.post("/alerts/evaluate")
def evaluate_price_alerts(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Evaluate active alerts against live broker ticks and report any newly triggered alerts."""
    rt = _get_runtime(request, workspace, db=db)
    alerts = rt.alert_engine.list_alerts(workspace.id)
    symbols = {a.symbol for a in alerts if a.active and not a.triggered}
    triggered = []
    for sym in symbols:
        try:
            tick = rt.broker.get_latest_tick(sym)
            triggered.extend(rt.alert_engine.evaluate_tick(tick))
        except Exception as exc:
            logger.debug("Skipping alert evaluation for unavailable symbol %s: %s", sym, exc)
    return {
        "triggered_count": len(triggered),
        "triggered": [a.model_dump(mode="json") for a in triggered],
    }


@router.post("/style")
def apply_trading_style_preset(
    body: TradingStylePresetRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Switch cleanly between Realistic Scalper Mode and Normal Swing Trading Mode."""
    rt = _get_runtime(request, workspace, db=db)
    balance_hint = body.account_balance_hint_usd
    if balance_hint is None:
        balance_hint = rt.get_equity_baseline(fallback=100.0)

    is_scalper = body.style == "realistic_scalper"
    lim = rt.risk_engine.limits
    if is_scalper:
        lot_mode = AccountLotMode.MICRO if balance_hint < 500.0 else AccountLotMode.MINI
        lim.max_per_trade_pct = 1.5 if balance_hint <= 250.0 else 1.0
        lim.max_daily_loss_pct = 4.0
        lim.max_drawdown_pct = 10.0
        lim.max_open_positions = 2 if balance_hint <= 250.0 else 3
        lim.max_spread_pips = 1.6
        lim.max_spread_to_sl_ratio = 0.35
        lim.min_risk_reward = 1.5
        lim.account_lot_mode = lot_mode
        lim.adaptive_micro_sizing = True
        bot_patch: dict[str, Any] = {
            "trading_style": "realistic_scalper",
            "scalping_mode_enabled": True,
            "strict_a_plus_only": True,
            "min_signal_quality": 65.0,
            "max_trades_per_day": 12,
            "max_slippage_pips": 0.8,
            "position_management": {
                "break_even_enabled": True,
                "break_even_trigger_r": 0.8,
                "break_even_buffer_pips": 1.0,
                "partial_tp_enabled": True,
                "partial_tp_trigger_r": 1.0,
                "partial_tp_close_fraction": 0.5,
                "trailing_stop_enabled": True,
                "trailing_distance_pips": 10.0,
                "trailing_step_pips": 2.5,
                "max_hold_minutes": 45,
            },
        }
        summary = (
            "Realistic Scalper Mode active: tight spread cap (1.6p), fast +0.8R break-even, "
            "50% partial TP at +1.0R, 10p trailing stop, 45m max-hold time-stop, and "
            f"{lot_mode.value.upper()} adaptive sizing safe for ${balance_hint:,.0f} equity."
        )
    else:
        lot_mode = AccountLotMode.MICRO if balance_hint < 500.0 else AccountLotMode.STANDARD
        lim.max_per_trade_pct = 1.0
        lim.max_daily_loss_pct = 3.0
        lim.max_drawdown_pct = 8.0
        lim.max_open_positions = 3
        lim.max_spread_pips = 3.0
        lim.max_spread_to_sl_ratio = 0.45
        lim.min_risk_reward = 1.8
        lim.account_lot_mode = lot_mode
        lim.adaptive_micro_sizing = True
        bot_patch = {
            "trading_style": "normal_trading",
            "scalping_mode_enabled": False,
            "strict_a_plus_only": True,
            "min_signal_quality": 62.0,
            "max_trades_per_day": 5,
            "max_slippage_pips": 1.5,
            "position_management": {
                "break_even_enabled": True,
                "break_even_trigger_r": 1.0,
                "break_even_buffer_pips": 2.0,
                "partial_tp_enabled": False,
                "partial_tp_trigger_r": 1.5,
                "partial_tp_close_fraction": 0.5,
                "trailing_stop_enabled": True,
                "trailing_distance_pips": 18.0,
                "trailing_step_pips": 4.0,
                "max_hold_minutes": None,
            },
        }
        summary = (
            "Normal Trading Mode active: M15/H4 confluence swing profile, 1.0% max risk, "
            "1.8R minimum reward, 18p trailing stop, and no forced intraday time-stop."
        )

    # Persist risk config changes to DB
    rc = workspace.risk_config
    if rc is not None:
        rc.max_per_trade_pct = lim.max_per_trade_pct
        rc.max_daily_loss_pct = lim.max_daily_loss_pct
        rc.max_drawdown_pct = lim.max_drawdown_pct
        rc.max_open_positions = lim.max_open_positions
        rc.max_spread_pips = lim.max_spread_pips
        rc.min_risk_reward = lim.min_risk_reward
        rc.account_lot_mode = lim.account_lot_mode.value
        rc.adaptive_micro_sizing = lim.adaptive_micro_sizing
        db.commit()

    updated_bot = rt.bot_orchestrator.update_config(bot_patch)
    save_bot_config(db, workspace.id, updated_bot)
    record_security_audit(
        db,
        action="trading.style.apply",
        resource=f"workspace:{workspace.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details={"style": body.style, "balance_hint_usd": round(balance_hint, 2)},
    )
    return {
        "style": body.style,
        "summary": summary,
        "bot_config": updated_bot.model_dump(mode="json"),
        "risk_limits": lim.model_dump(mode="json"),
    }


@router.get("/portfolio/intelligence")
def portfolio_intelligence(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Return institutional Portfolio Intelligence: risk budgets, attribution, drift & audit decisions."""
    rt = _get_runtime(request, workspace, db=db)
    account = rt.broker.get_account_snapshot(workspace_id=workspace.id)
    try:
        rt.portfolio.sync_from_broker(rt.broker.get_open_positions())
    except Exception as exc:
        logger.debug("Portfolio intelligence broker sync skipped: %s", exc)
    snap = rt.portfolio_allocator.snapshot(
        strategy_ids=rt.strategy_registry.enabled_ids(),
        portfolio=rt.portfolio,
        account=account,
        closed_trades=rt.get_closed_trades(),
    )
    return {
        "snapshot": snap.model_dump(mode="json"),
        "recent_allocation_decisions": rt.portfolio_allocator.recent_decisions(limit=25),
    }


@router.get("/portfolio/capabilities")
def multi_market_capabilities(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Return honest 13-dimension Multi-Market Instrument Capability Registry (Section 5)."""
    from trading.portfolio.capability_registry import InstrumentCapabilityRegistry

    rt = _get_runtime(request, workspace, db=db)
    has_live = any(p.is_configured for p in rt.market_data_router.providers)
    return InstrumentCapabilityRegistry.evaluate(
        broker=rt.broker,
        has_live_data_providers=has_live,
    )
