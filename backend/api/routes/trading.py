"""Trading status, autonomy mode, advisory intelligence, risk-gated orders & reconciliation routes."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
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
from backend.database.runtime_store import (
    append_hash_chain_row,
    delete_price_alert_row,
    save_bot_config,
    upsert_price_alert,
    upsert_proposal,
)
from shared.constants.markets import Timeframe, TradingEnvironment, UserRole, get_instrument_spec
from shared.models.trading import OrderRequest
from shared.schemas.trading import (
    AutonomyModeUpdateRequest,
    BotConfigUpdateRequest,
    DemoCapitalUpdateRequest,
    OrderSubmitRequest,
    PositionCalculatorRequest,
    PositionModifyRequest,
    PriceAlertCreateRequest,
    ProposalRejectRequest,
)
from shared.utilities.logging import get_logger
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.market_data.alerts import AlertCondition
from trading.strategies.specialist_desks import resolve_desk_for_strategy

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/trading", tags=["Trading"])


def _get_runtime(request: Request, workspace: WorkspaceModel, db: Session | None = None):
    return request.app.state.runtime_manager.get_or_create(workspace, workspace.risk_config, db=db)


@router.get("/status")
def trading_status(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    account = rt.broker.get_account_snapshot(workspace_id=workspace.id)
    tick = rt.broker.get_latest_tick("EURUSD")
    risk_status = rt.risk_engine.compute_risk_status(account)
    return {
        "workspace_id": workspace.id,
        "trading_environment": workspace.trading_environment,
        "autonomy_mode": rt.risk_engine.state.autonomy_mode.value,
        "broker_adapter": rt.broker.broker_name,
        "broker_healthy": rt.broker.health_check(),
        "risk_status": risk_status.value,
        "emergency_stop_active": rt.risk_engine.state.emergency_stop_active,
        "new_trades_disabled": rt.risk_engine.state.new_trades_disabled,
        "account": account.model_dump(mode="json"),
        "allocation_pct": rt.portfolio.allocation_percentages(account),
        "latest_eurusd_tick": tick.model_dump(mode="json"),
        "open_positions": [p.model_dump(mode="json") for p in rt.broker.get_open_positions()],
    }


@router.put("/mode")
def update_autonomy_mode(
    body: AutonomyModeUpdateRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace)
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
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace)
    m15 = rt.broker.get_historical_bars(symbol, Timeframe.M15, limit=180)
    h4 = rt.broker.get_historical_bars(symbol, Timeframe.H4, limit=120)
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
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace)
    m15 = rt.broker.get_historical_bars(symbol, Timeframe.M15, limit=180)
    h4 = rt.broker.get_historical_bars(symbol, Timeframe.H4, limit=120)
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
    ref_price = tick.ask if body.side.value == "buy" else tick.bid

    # Enforce user-compiled Custom Guardrails BEFORE submitting to Risk Engine (can only tighten safety)
    m15_bars = rt.broker.get_historical_bars(body.symbol, Timeframe.M15, limit=120)
    h4_bars = rt.broker.get_historical_bars(body.symbol, Timeframe.H4, limit=80)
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
    approval, report, audit = rt.execution_engine.submit_with_risk_check(order)

    # Persist order & 7-point audit record to database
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
            desk_id=resolve_desk_for_strategy(order.strategy_id),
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

    # Append immutable SHA-256 hash-chain link for Strategy Passport proof
    chain_entry = rt.passport_ledger.append(
        workspace_id=workspace.id,
        event_type="order_executed" if approval.approved else "order_rejected",
        payload={
            "client_order_id": order.client_order_id,
            "symbol": order.symbol,
            "side": order.side.value,
            "approved": approval.approved,
            "filled_lots": report.filled_lots,
            "fill_price": report.fill_price,
            "audit_id": audit.audit_id,
        },
        summary=(
            f"{order.symbol} {order.side.value.upper()} ({'APPROVED' if approval.approved else 'REJECTED'})"
        ),
    )
    append_hash_chain_row(db, chain_entry)
    if approval.approved:
        rt.broker_xray.record_realized_fill(rt.broker.broker_name, report.slippage_pips)
        if report.fill_price and order.stop_loss and order.take_profit:
            open_pos = rt.broker.get_open_positions()
            pos_key = open_pos[-1].position_id if open_pos else order.client_order_id
            rt.shadow_playbook.register_entry(
                trade_id=pos_key,
                symbol=order.symbol,
                side=order.side,
                entry_price=report.fill_price,
                stop_loss=order.stop_loss,
                take_profit=order.take_profit,
                lots=report.filled_lots,
                environment=TradingEnvironment(workspace.trading_environment),
            )
            request.app.state.runtime_manager.persist_intelligence_state(db, rt)
        request.app.state.runtime_manager.persist_broker_state(db, rt)

    return {
        "risk_approval": approval.model_dump(mode="json"),
        "execution": report.model_dump(mode="json"),
        "audit_id": audit.audit_id,
        "passport_entry_hash": chain_entry.entry_hash,
    }


@router.get("/positions")
def list_positions(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    positions = rt.broker.get_open_positions()
    return {
        "count": len(positions),
        "positions": [p.model_dump(mode="json") for p in positions],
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
        report = rt.execution_engine.close_position(position_id, reason=f"manual:{user.id}")
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    request.app.state.runtime_manager.persist_broker_state(db, rt)
    # Feed closed trade outcome into environment-isolated Throttle, Adaptive Learner & Desks
    if isinstance(rt.broker, SimulatedDemoBrokerAdapter) and rt.broker.closed_trades:
        last_closed = rt.broker.closed_trades[-1]
        env = TradingEnvironment(workspace.trading_environment)
        acct = rt.broker.get_account_snapshot(workspace_id=workspace.id)
        rt.risk_engine.record_trade_outcome(
            is_win=last_closed.net_pnl_usd > 0,
            current_drawdown_pct=acct.drawdown_pct,
            environment=env,
        )
        rt.adaptive_learner.record_trade_outcome(
            symbol=last_closed.symbol,
            strategy_id=last_closed.strategy_id,
            r_multiple=last_closed.r_multiple,
            net_pnl_usd=last_closed.net_pnl_usd,
            environment=env,
        )
        rt.specialist_desks.record_trade_outcome(
            desk_id=resolve_desk_for_strategy(last_closed.strategy_id),
            net_pnl_usd=last_closed.net_pnl_usd,
            r_multiple=last_closed.r_multiple,
            environment=env,
        )
        rt.shadow_playbook.close_trade(
            trade_id=position_id,
            actual_exit_price=last_closed.exit_price,
            realized_pnl_usd=last_closed.net_pnl_usd,
            environment=env,
        )
        request.app.state.runtime_manager.persist_intelligence_state(db, rt)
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
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace)
    report = rt.execution_engine.reconcile_positions(halt_on_mismatch=True)
    return {
        "is_clean": report.is_clean,
        "report": report.model_dump(mode="json"),
    }


@router.put("/demo-capital")
def update_demo_capital(
    body: DemoCapitalUpdateRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Adjust simulated demo equity (adaptive down to $10.00) and micro-sizing mode."""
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
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Run non-mutating pre-trade Risk Engine calculation & sizing preview (supports $10+ equity)."""
    rt = _get_runtime(request, workspace, db=db)
    tick = rt.broker.get_latest_tick(body.symbol)
    ref_price = tick.ask if body.side.value == "buy" else tick.bid
    account = rt.broker.get_account_snapshot(workspace_id=workspace.id)

    rem_total = max(
        0.0,
        (account.equity_usd * (rt.risk_engine.limits.max_exposure_pct / 100.0)) - account.total_exposure_usd,
    )
    rem_sym = max(
        0.0,
        (account.equity_usd * (rt.risk_engine.limits.max_single_instrument_exposure_pct / 100.0))
        - account.exposure_by_symbol_usd.get(body.symbol.upper(), 0.0),
    )
    size = rt.risk_engine.sizer.calculate(
        symbol=body.symbol,
        equity_usd=account.equity_usd,
        entry_price=ref_price,
        stop_loss=body.stop_loss,
        risk_pct=rt.risk_engine.limits.max_per_trade_pct,
        max_position_lots=rt.risk_engine.limits.max_position_lots,
        leverage=rt.risk_engine.limits.leverage,
        requested_lots=body.requested_lots,
        max_additional_exposure_usd=min(rem_total, rem_sym) if body.requested_lots is None else None,
        account_lot_mode=rt.risk_engine.limits.account_lot_mode,
        adaptive_micro_sizing=rt.risk_engine.limits.adaptive_micro_sizing,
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
        "recommended_lots": size.lots,
        "recommended_units": size.units,
        "effective_lot_mode": size.effective_lot_mode.value,
        "estimated_risk_usd": size.risk_usd,
        "estimated_risk_pct": size.risk_pct,
        "stop_loss_pips": size.stop_loss_pips,
        "risk_reward_ratio": rr,
        "guidance": size.guidance,
        "active_blackout_events": blackout,
        "demo_only": True,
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
    """Modify Stop Loss, Take Profit, or Trailing Stop on an open demo position."""
    rt = _get_runtime(request, workspace)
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
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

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
    report = rt.bot_orchestrator.run_cycle()
    for p in rt.bot_orchestrator.list_proposals(only_pending=True):
        upsert_proposal(db, p)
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
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace)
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
    rt = _get_runtime(request, workspace)
    try:
        result = rt.bot_orchestrator.approve_proposal(proposal_id, user_id=user.id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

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
    rt = _get_runtime(request, workspace)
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
) -> dict[str, Any]:
    """Calculate adaptive $10+ position size, pip value, margin & R:R using live broker price."""
    rt = _get_runtime(request, workspace)
    sym = body.symbol.upper().replace("/", "")
    try:
        spec = get_instrument_spec(sym)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    try:
        tick = rt.broker.get_latest_tick(sym)
        ref_price = tick.mid
    except Exception:
        ref_price = 150.0 if spec.quote_currency == "JPY" else 1.0850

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
) -> dict[str, Any]:
    """Evaluate active alerts against live broker ticks and report any newly triggered alerts."""
    rt = _get_runtime(request, workspace)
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
