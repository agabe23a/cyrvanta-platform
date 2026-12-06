"""Strategy registry, Competition Arena & Simulation Laboratory routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.authentication.dependencies import get_authorized_workspace, get_db_session, require_roles
from backend.database.models import UserModel, WorkspaceModel
from shared.constants.markets import UserRole
from shared.models.trading import BacktestCostModel
from shared.schemas.trading import (
    ArenaRunRequest,
    SimulationLabRequest,
    StrategyToggleRequest,
)
from shared.utilities.exceptions import BrokerConnectionError
from trading.backtesting.competition import StrategyCompetitionArena
from trading.backtesting.simulation_lab import MarketSimulationLab

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/strategies", tags=["Strategies & Arena"])


def _get_runtime(request: Request, workspace: WorkspaceModel, db: Session | None = None):
    return request.app.state.runtime_manager.get_or_create(workspace, workspace.risk_config, db=db)


@router.get("")
def list_strategies(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    return {
        "strategies": rt.strategy_registry.list_all(),
        "roadmap_library": [
            {
                "strategy_id": "regime_ensemble_v3",
                "status": "planned",
                "target_phase": "Phase 7",
                "description": "Multi-asset adaptive regime ensemble (planned for Phase 7).",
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
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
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


@router.post("/arena/run")
def run_strategy_competition_arena(
    body: ArenaRunRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Compare all 6 core CYRVANTA strategies head-to-head on identical data & cost assumptions."""
    rt = _get_runtime(request, workspace, db=db)
    try:
        bars, candle_source, is_synthetic = rt.resolve_research_bars(
            symbol=body.symbol,
            num_bars=body.num_bars,
            seed=body.seed,
            data_source=body.data_source,
        )
    except BrokerConnectionError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.message) from exc
    arena = StrategyCompetitionArena(
        initial_capital_usd=body.initial_capital_usd,
        cost_model=BacktestCostModel(
            spread_pips=body.spread_pips,
            commission_per_lot_round_turn_usd=body.commission_per_lot_usd,
            slippage_pips=body.slippage_pips,
        ),
        risk_limits=rt.risk_engine.limits,
    )
    competitors = rt.strategy_registry.core_six_competitors()
    report = arena.compete(competitors, bars, symbol=body.symbol, split_ratio=body.split_ratio)
    out = report.model_dump(mode="json")
    out["candle_source"] = candle_source
    out["is_synthetic_data"] = is_synthetic
    out["bars_count"] = len(bars)
    return out


@router.post("/simulation/run")
def run_simulation_lab(
    body: SimulationLabRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Run causal Market Simulation Laboratory (sizing/cost/volatility stress + replay timeline)."""
    rt = _get_runtime(request, workspace, db=db)
    try:
        strategy = rt.strategy_registry.get(body.strategy_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    try:
        bars, candle_source, is_synthetic = rt.resolve_research_bars(
            symbol=body.symbol,
            num_bars=body.num_bars,
            seed=body.seed,
            data_source=body.data_source,
        )
    except BrokerConnectionError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.message) from exc
    lab = MarketSimulationLab()
    report = lab.run_experiment(
        strategy,
        bars,
        symbol=body.symbol,
        initial_capital_usd=body.initial_capital_usd,
        base_risk_pct=body.base_risk_pct,
    )
    out = report.model_dump(mode="json")
    out["candle_source"] = candle_source
    out["is_synthetic_data"] = is_synthetic
    out["bars_count"] = len(bars)
    return out
