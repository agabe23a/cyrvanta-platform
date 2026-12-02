"""Strategy registry management routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from backend.authentication.dependencies import get_authorized_workspace, require_roles
from backend.database.models import UserModel, WorkspaceModel
from shared.constants.markets import UserRole
from shared.schemas.trading import StrategyToggleRequest

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/strategies", tags=["Strategies"])


def _get_runtime(request: Request, workspace: WorkspaceModel):
    return request.app.state.runtime_manager.get_or_create(workspace, workspace.risk_config)


@router.get("")
def list_strategies(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace)
    return {
        "strategies": rt.strategy_registry.list_all(),
        "roadmap_library": [
            {
                "strategy_id": "mean_reversion",
                "status": "planned",
                "target_phase": "Phase 7",
                "description": "Planned mean-reversion strategy (not yet implemented).",
            },
            {
                "strategy_id": "breakout_strategy",
                "status": "planned",
                "target_phase": "Phase 7",
                "description": "Planned volatility breakout strategy (not yet implemented).",
            },
        ],
    }


@router.put("/{strategy_id}/toggle")
def toggle_strategy(
    strategy_id: str,
    body: StrategyToggleRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace)
    try:
        reg = rt.strategy_registry.set_enabled(strategy_id, body.enabled)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {
        "strategy_id": reg.strategy.strategy_id,
        "version": reg.strategy.version,
        "enabled": reg.enabled,
        "status": reg.status,
    }
