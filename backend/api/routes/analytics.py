"""Analytics, trading journal, reproducible backtest execution, and 7-point audit trail routes."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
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
    report = engine.run_out_of_sample(
        strategy,
        bars,
        split_ratio=body.split_ratio,
        symbol=body.symbol,
        data_source=candle_source,
        is_synthetic=is_synthetic,
    )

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
        "volume_lots",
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


class Historical5YearRequest(BaseModel):
    strategy_id: str = Field(default="ema_scalping", min_length=2, max_length=64)
    symbol: str = Field(default="EURUSD", min_length=3, max_length=16)
    timeframe: Timeframe = Timeframe.H1
    years: float = Field(default=5.0, ge=0.25, le=10.0)
    initial_capital_usd: float = Field(default=10_000.0, ge=10.0, le=10_000_000.0)
    spread_pips: float = Field(default=1.0, ge=0.0, le=30.0)
    commission_per_lot_usd: float = Field(default=7.0, ge=0.0, le=100.0)
    slippage_pips: float = Field(default=0.3, ge=0.0, le=20.0)
    split_ratio: float = Field(default=0.70, ge=0.5, le=0.85)
    data_source: str = Field(default="auto", pattern="^(auto|csv|synthetic_benchmark)$")
    csv_content: str | None = None
    seed: int = Field(default=2021, ge=1, le=999999)


@router.post("/backtests/historical-5y")
def run_historical_5year_backtest(
    body: Historical5YearRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Run 5-Year Historical Data Execution Backtest with Year & Session Attribution."""
    from trading.backtesting.historical_runner import Historical5YearRunner, parse_mt5_or_broker_csv

    rt = _get_runtime(request, workspace, db=db)
    try:
        strategy = rt.strategy_registry.get(body.strategy_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    runner = Historical5YearRunner(
        initial_capital_usd=body.initial_capital_usd,
        cost_model=BacktestCostModel(
            spread_pips=body.spread_pips,
            commission_per_lot_round_turn_usd=body.commission_per_lot_usd,
            slippage_pips=body.slippage_pips,
        ),
        risk_limits=rt.risk_engine.limits,
    )

    sym = body.symbol.upper().replace("/", "")
    if body.csv_content and body.csv_content.strip():
        bars = parse_mt5_or_broker_csv(body.csv_content, symbol=sym, timeframe=body.timeframe)
        if len(bars) < 250:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Uploaded CSV yielded {len(bars)} valid bars for {sym}; "
                    "at least 250 bars are required."
                ),
            )
        data_source = "uploaded_broker_csv"
        is_synthetic = False
    elif body.data_source == "csv":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="data_source='csv' requires non-empty csv_content.",
        )
    else:
        bars = runner.build_benchmark_bars(
            symbol=sym,
            years=body.years,
            timeframe=body.timeframe,
            seed=body.seed,
        )
        data_source = "synthetic_multi_year_benchmark"
        is_synthetic = True

    try:
        report = runner.run(
            strategy,
            bars,
            symbol=sym,
            timeframe=body.timeframe,
            data_source=data_source,
            is_synthetic=is_synthetic,
            split_ratio=body.split_ratio,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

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
        "report": report.model_dump(mode="json"),
        "markdown": report.to_markdown(),
    }


@router.get("/analytics/two-week-audit")
def two_week_auditable_review(
    request: Request,
    window_days: int = 14,
    environment: str = "all",
    output_format: str = "json",
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> Any:
    """Return auditable 14-day live/paper evaluation dossier & adjustment decisions."""
    from trading.analytics.two_week_audit import TwoWeekEvaluationEngine

    rt = _get_runtime(request, workspace, db=db)
    trades = rt.get_closed_trades()
    audits = rt.execution_engine.audit_ledger.list_records(workspace_id=workspace.id)
    report = TwoWeekEvaluationEngine().evaluate(
        workspace_id=workspace.id,
        closed_trades=trades,
        audit_records=audits,
        initial_capital_usd=rt.get_equity_baseline(),
        window_days=max(1, min(90, window_days)),
        environment_filter=environment,
    )
    if output_format.lower() == "markdown":
        return Response(
            content=report.to_markdown(),
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="cyrvanta_{window_days}d_audit_{workspace.id[:8]}.md"'
                )
            },
        )
    return {"report": report.model_dump(mode="json"), "markdown": report.to_markdown()}


@router.get("/analytics/audit-export")
def export_tamper_evident_audit_bundle(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> Response:
    """Export complete workspace audit dossier with SHA-256 checksum & hash-chain integrity proof."""
    rt = _get_runtime(request, workspace, db=db)
    trades = [t.model_dump(mode="json") for t in rt.get_closed_trades()]
    decisions = [
        r.model_dump(mode="json")
        for r in rt.execution_engine.audit_ledger.list_records(workspace_id=workspace.id)
    ]
    chain_verification = rt.passport_ledger.verify_chain()
    body = {
        "workspace_id": workspace.id,
        "trading_environment": workspace.trading_environment,
        "operating_mode": getattr(workspace, "operating_mode", "paper_demo"),
        "exported_at": utc_now().isoformat(),
        "chain_verification": chain_verification,
        "closed_trades_count": len(trades),
        "risk_decisions_count": len(decisions),
        "closed_trades": trades,
        "risk_decisions": decisions,
    }
    canonical = json.dumps(body, sort_keys=True, default=str)
    body["bundle_sha256"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return Response(
        content=json.dumps(body, indent=2),
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": (
                f'attachment; filename="cyrvanta_audit_bundle_{workspace.id[:8]}.json"'
            )
        },
    )
