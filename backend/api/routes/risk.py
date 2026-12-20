"""Risk Centre endpoints: status, deterministic limit configuration, Emergency Stop & halt reset."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.authentication.dependencies import (
    get_authorized_workspace,
    get_db_session,
    record_security_audit,
    require_roles,
)
from backend.database.models import UserModel, WorkspaceModel
from shared.constants.markets import UserRole
from shared.schemas.trading import (
    DisableNewTradesRequest,
    EmergencyStopRequest,
    ResetHaltRequest,
    RiskLimitsUpdateRequest,
)
from trading.risk_engine.limits import RiskLimits

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/risk", tags=["Risk Centre"])


def _get_runtime(request: Request, workspace: WorkspaceModel, db: Session | None = None):
    return request.app.state.runtime_manager.get_or_create(workspace, workspace.risk_config, db=db)


@router.get("/status")
def risk_status(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    account = rt.broker.get_account_snapshot(workspace_id=workspace.id)
    badge = rt.risk_engine.compute_risk_status(account)
    return {
        "workspace_id": workspace.id,
        "risk_status": badge.value,
        "emergency_stop_active": rt.risk_engine.state.emergency_stop_active,
        "emergency_stop_reason": rt.risk_engine.state.emergency_stop_reason,
        "new_trades_disabled": rt.risk_engine.state.new_trades_disabled,
        "utilization": {
            "drawdown_pct": round(account.drawdown_pct, 2),
            "max_drawdown_pct": rt.risk_engine.limits.max_drawdown_pct,
            "daily_loss_pct": round(account.daily_loss_pct, 2),
            "max_daily_loss_pct": rt.risk_engine.limits.max_daily_loss_pct,
            "exposure_pct": round(account.exposure_pct, 2),
            "max_exposure_pct": rt.risk_engine.limits.max_exposure_pct,
            "open_positions": account.open_positions_count,
            "max_open_positions": rt.risk_engine.limits.max_open_positions,
        },
        "currency_concentration_pct": rt.portfolio.currency_concentration_pct(account),
        "strategy_exposure_usd": rt.portfolio.exposure_by_strategy_usd(),
        "guardrails_telemetry": rt.risk_engine.get_guardrail_telemetry(account),
        "limits": rt.risk_engine.limits.model_dump(),
    }


@router.post("/loss-streak/reset")
def reset_loss_streak_pause(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Manually clear an active loss-streak pause strictly for this workspace's environment."""
    from shared.constants.markets import TradingEnvironment

    rt = _get_runtime(request, workspace, db=db)
    env = TradingEnvironment(workspace.trading_environment)
    rt.risk_engine.clear_loss_streak_pause(environment=env)
    record_security_audit(
        db,
        action="risk.loss_streak.reset",
        resource=f"workspace:{workspace.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details={"environment": env.value},
    )
    account = rt.broker.get_account_snapshot(workspace_id=workspace.id)
    return {
        "cleared": True,
        "guardrails_telemetry": rt.risk_engine.get_guardrail_telemetry(account),
    }


@router.put("/limits")
def update_risk_limits(
    body: RiskLimitsUpdateRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    current_data = rt.risk_engine.limits.model_dump()
    updates = body.model_dump(exclude_none=True)
    current_data.update(updates)
    try:
        validated = RiskLimits(**current_data)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    rt.risk_engine.limits = validated
    if workspace.risk_config is not None:
        from enum import Enum

        for field_name, value in updates.items():
            if hasattr(workspace.risk_config, field_name):
                coerced = value.value if isinstance(value, Enum) else value
                setattr(workspace.risk_config, field_name, coerced)
        db.commit()

    record_security_audit(
        db,
        action="risk.limits.update",
        resource=f"workspace:{workspace.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details=updates,
    )
    return {"limits": validated.model_dump()}


@router.post("/emergency-stop")
def emergency_stop(
    body: EmergencyStopRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    with rt.lock:
        result = rt.execution_engine.trigger_emergency_stop(
            reason=body.reason,
            actor=user.email,
            flatten_positions=body.flatten_positions,
            scope=body.scope,
            scope_target=body.scope_target,
        )
        if body.scope == "workspace":
            rt.bot_orchestrator.config.enabled = False
    mgr = request.app.state.runtime_manager
    for closed_pid in result.get("closed_position_ids") or []:
        mgr.record_close_outcome(db, rt, workspace, position_id=closed_pid)
    if body.scope == "workspace" and workspace.risk_config is not None:
        workspace.risk_config.emergency_stop_active = True
        workspace.risk_config.emergency_stop_reason = body.reason
        workspace.risk_config.new_trades_disabled = True
        db.commit()
    mgr.persist_broker_state(db, rt)
    mgr.persist_intelligence_state(db, rt)

    request.app.state.notifications.emit(
        workspace_id=workspace.id,
        severity="critical",
        category="risk",
        title="Emergency Stop Engaged",
        message=f"Trading halted ({body.scope}) by {user.email}: {body.reason}",
        metadata=result,
    )
    record_security_audit(
        db,
        action="risk.emergency_stop.engage",
        resource=f"workspace:{workspace.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details=result,
    )
    return result


@router.post("/reset-halt")
def reset_halt(
    body: ResetHaltRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    state = rt.risk_engine.reset_emergency_stop(
        actor=user.email,
        reenable_new_trades=body.reenable_new_trades,
    )
    if workspace.risk_config is not None:
        workspace.risk_config.emergency_stop_active = False
        workspace.risk_config.emergency_stop_reason = None
        workspace.risk_config.new_trades_disabled = state.new_trades_disabled
        db.commit()

    record_security_audit(
        db,
        action="risk.emergency_stop.reset",
        resource=f"workspace:{workspace.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details={
            "acknowledgment": body.acknowledgment,
            "reenable_new_trades": body.reenable_new_trades,
        },
    )
    return {
        "emergency_stop_active": state.emergency_stop_active,
        "new_trades_disabled": state.new_trades_disabled,
    }


@router.post("/disable-new-trades")
def disable_new_trades(
    body: DisableNewTradesRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    state = rt.risk_engine.set_new_trades_disabled(body.disabled, actor=user.email)
    if workspace.risk_config is not None:
        workspace.risk_config.new_trades_disabled = body.disabled
        db.commit()
    record_security_audit(
        db,
        action="risk.disable_new_trades.update",
        resource=f"workspace:{workspace.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details={"disabled": body.disabled, "reason": body.reason},
    )
    return {"new_trades_disabled": state.new_trades_disabled}
