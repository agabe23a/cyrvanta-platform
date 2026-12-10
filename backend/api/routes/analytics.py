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
from shared.constants.markets import Timeframe, TradingEnvironment, UserRole
from shared.models.trading import BacktestCostModel
from shared.schemas.trading import BacktestRunRequest
from shared.utilities.exceptions import BrokerConnectionError
from shared.utilities.time_utils import utc_now
from trading.backtesting.engine import BacktestEngine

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

    try:
        bars, candle_source, is_synthetic = rt.resolve_research_bars(
            symbol=body.symbol,
            num_bars=body.num_bars,
            seed=body.seed,
            data_source=body.data_source,
        )
    except BrokerConnectionError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.message) from exc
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
        "candle_source": candle_source,
        "is_synthetic_data": is_synthetic,
        "bars_count": len(bars),
        "config_hash": report.config_hash,
        "dataset_hash": report.dataset_hash,
        "in_sample_summary": report.in_sample.summary.model_dump(mode="json"),
        "out_of_sample_summary": report.out_of_sample.summary.model_dump(mode="json"),
        "robustness_notes": report.robustness_notes,
    }


@router.get("/analytics/trade-replay/{trade_id}")
def get_trade_execution_replay(
    trade_id: str,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Return Execution Slippage & MFE/MAE Candlestick Replay Forensics for any closed trade."""
    rt = _get_runtime(request, workspace, db=db)
    trades = rt.get_closed_trades()
    trade = next(
        (t for t in trades if t.trade_id == trade_id or t.client_order_id == trade_id),
        None,
    )
    if trade is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Closed trade '{trade_id}' not found in workspace history.",
        )

    bars: list[Any] = []
    try:
        raw_bars = rt.get_bars_resilient(trade.symbol, Timeframe.M15, limit=80)
        bars = [
            {
                "timestamp": b.timestamp.isoformat(),
                "open": b.open,
                "high": b.high,
                "low": b.low,
                "close": b.close,
                "volume": b.volume,
            }
            for b in raw_bars[-48:]
        ]
    except Exception:
        bars = []

    env = TradingEnvironment(workspace.trading_environment)
    shadow_entry = next(
        (
            r
            for r in rt.shadow_playbook.list_records(environment=env)
            if r.get("symbol") == trade.symbol
            and abs(float(r.get("entry_price", 0.0)) - trade.entry_price) < 1e-4
        ),
        None,
    )
    total_cost_usd = round(trade.spread_cost_usd + trade.commission_usd + trade.slippage_cost_usd, 2)
    duration_seconds = max(0, int((trade.closed_at - trade.opened_at).total_seconds()))
    return {
        "trade": trade.model_dump(mode="json"),
        "duration_seconds": duration_seconds,
        "execution_cost_attribution": {
            "gross_pnl_usd": trade.gross_pnl_usd,
            "spread_cost_usd": trade.spread_cost_usd,
            "commission_usd": trade.commission_usd,
            "slippage_cost_usd": trade.slippage_cost_usd,
            "total_cost_drag_usd": total_cost_usd,
            "slippage_pips": trade.slippage_pips,
            "net_pnl_usd": trade.net_pnl_usd,
        },
        "shadow_counterfactual": shadow_entry,
        "bars": bars,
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


@router.get("/analytics/tca")
def post_trade_tca(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Return Post-Trade Transaction Cost Analysis (Implementation Shortfall, Slippage & Spread Drag)."""
    from trading.analytics.tca import TransactionCostAnalyzer

    rt = _get_runtime(request, workspace, db=db)
    trades = rt.get_closed_trades()
    return TransactionCostAnalyzer().analyze(trades)
