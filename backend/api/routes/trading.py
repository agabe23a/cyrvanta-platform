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
from shared.constants.markets import Timeframe, TradingEnvironment, UserRole
from shared.models.trading import OrderRequest
from shared.schemas.trading import (
    AutonomyModeUpdateRequest,
    DemoCapitalUpdateRequest,
    OrderSubmitRequest,
)
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/trading", tags=["Trading"])


def _get_runtime(request: Request, workspace: WorkspaceModel):
    return request.app.state.runtime_manager.get_or_create(workspace, workspace.risk_config)


@router.get("/status")
def trading_status(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace)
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
    rt = _get_runtime(request, workspace)
    tick = rt.broker.get_latest_tick(body.symbol)
    ref_price = tick.ask if body.side.value == "buy" else tick.bid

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

    return {
        "risk_approval": approval.model_dump(mode="json"),
        "execution": report.model_dump(mode="json"),
        "audit_id": audit.audit_id,
    }


@router.get("/positions")
def list_positions(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace)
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
    rt = _get_runtime(request, workspace)
    try:
        report = rt.execution_engine.close_position(position_id, reason=f"manual:{user.id}")
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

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
) -> dict[str, Any]:
    """Adjust simulated demo equity (adaptive down to $10.00) and micro-sizing mode."""
    rt = _get_runtime(request, workspace)
    if not isinstance(rt.broker, SimulatedDemoBrokerAdapter):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Demo capital reset is available only on the simulated demo broker.",
        )
    if body.account_lot_mode is not None:
        rt.risk_engine.limits.account_lot_mode = body.account_lot_mode
    rt.risk_engine.limits.adaptive_micro_sizing = body.adaptive_micro_sizing
    snap = rt.broker.set_demo_balance(body.balance_usd)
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
) -> dict[str, Any]:
    """Run non-mutating pre-trade Risk Engine calculation & sizing preview (supports $10+ equity)."""
    rt = _get_runtime(request, workspace)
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
