"""Analytics, trading journal, reproducible backtest execution, and 7-point audit trail routes."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from backend.authentication.dependencies import (
    get_authorized_workspace,
    get_db_session,
    require_roles,
)
from backend.database.models import BacktestRunModel, UserModel, WorkspaceModel
from shared.constants.markets import UserRole
from shared.models.trading import BacktestCostModel
from shared.schemas.trading import BacktestRunRequest
from shared.utilities.time_utils import utc_now
from trading.backtesting.engine import BacktestEngine
from trading.market_data.historical import generate_synthetic_eurusd_m15

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}", tags=["Analytics & Audit"])


def _get_runtime(request: Request, workspace: WorkspaceModel, db: Session | None = None):
    return request.app.state.runtime_manager.get_or_create(workspace, workspace.risk_config, db=db)


@router.get("/analytics/summary")
def analytics_summary(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    trades = rt.get_closed_trades()
    summary = rt.analytics.compute_summary(trades, initial_capital_usd=rt.get_equity_baseline())
    return {"summary": summary.model_dump(mode="json")}


@router.get("/analytics/journal")
def analytics_journal(
    request: Request,
    symbol: str | None = None,
    strategy_id: str | None = None,
    regime: str | None = None,
    outcome: str | None = None,
    query: str | None = None,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    trades = rt.get_closed_trades()
    audits = rt.execution_engine.audit_ledger.list_records(workspace_id=workspace.id)
    enriched = rt.journal.build_enriched_entries(
        trades,
        audits,
        symbol=symbol,
        strategy_id=strategy_id,
        regime=regime,
        outcome=outcome,
        query=query,
    )
    return {
        "count": enriched["count"],
        "journal": enriched["entries"],
        "attribution": enriched["attribution"],
    }


@router.post("/backtests/run")
def run_backtest(
    body: BacktestRunRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    try:
        strategy = rt.strategy_registry.get(body.strategy_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    bars = generate_synthetic_eurusd_m15(num_bars=body.num_bars, seed=body.seed)
    engine = BacktestEngine(
        initial_capital_usd=body.initial_capital_usd,
        cost_model=BacktestCostModel(
            spread_pips=body.spread_pips,
            commission_per_lot_round_turn_usd=body.commission_per_lot_usd,
            slippage_pips=body.slippage_pips,
        ),
        risk_limits=rt.risk_engine.limits,
    )
    report = engine.run_out_of_sample(strategy, bars, split_ratio=body.split_ratio, symbol=body.symbol)

    run_row = BacktestRunModel(
        workspace_id=workspace.id,
        strategy_id=report.strategy_id,
        strategy_version=report.strategy_version,
        symbol=report.symbol,
        config_hash=report.config_hash,
        dataset_hash=report.dataset_hash,
        report_json=report.model_dump_json(),
    )
    db.add(run_row)
    db.commit()

    return {
        "backtest_run_id": run_row.id,
        "config_hash": report.config_hash,
        "dataset_hash": report.dataset_hash,
        "in_sample_summary": report.in_sample.summary.model_dump(mode="json"),
        "out_of_sample_summary": report.out_of_sample.summary.model_dump(mode="json"),
        "robustness_notes": report.robustness_notes,
    }


@router.get("/audit/decisions")
def list_trade_audit_decisions(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    records = rt.execution_engine.audit_ledger.list_records(workspace_id=workspace.id)
    return {
        "count": len(records),
        "records": [r.model_dump(mode="json") for r in records],
    }


@router.get("/analytics/export.csv")
def export_trade_journal_csv(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> Response:
    """Download workspace closed-trade journal in standard RFC-4180 CSV format."""
    rt = _get_runtime(request, workspace, db=db)
    trades = rt.get_closed_trades()
    audits = rt.execution_engine.audit_ledger.list_records(workspace_id=workspace.id)
    enriched = rt.journal.build_enriched_entries(trades, audits)

    fieldnames = [
        "trade_id",
        "symbol",
        "side",
        "lots",
        "entry_price",
        "exit_price",
        "net_pnl_usd",
        "commission_usd",
        "slippage_pips",
        "strategy_id",
        "market_regime",
        "close_reason",
        "opened_at",
        "closed_at",
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for row in enriched["entries"]:
        writer.writerow(row)

    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="cyrvanta_trade_journal.csv"'},
    )


@router.get("/audit/export.json")
def export_audit_trail_json(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> Response:
    """Download immutable 7-point trade decision audit trail as JSON."""
    rt = _get_runtime(request, workspace, db=db)
    records = rt.execution_engine.audit_ledger.list_records(workspace_id=workspace.id)
    payload = {
        "workspace_id": workspace.id,
        "exported_at": utc_now().isoformat(),
        "record_count": len(records),
        "records": [r.model_dump(mode="json") for r in records],
    }
    return Response(
        content=json.dumps(payload, indent=2),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="cyrvanta_audit_trail.json"'},
    )
