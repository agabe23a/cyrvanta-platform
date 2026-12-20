"""Competitive Reality #1: Real OHLCV CSV Importer & Multi-Fold Walk-Forward Validation Engine."""

from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from shared.constants.markets import Timeframe
from shared.models.trading import BacktestCostModel, OHLCVBar
from shared.utilities.time_utils import ensure_utc, utc_now
from trading.analytics.metrics import PerformanceSummary
from trading.backtesting.engine import BacktestEngine
from trading.market_data.historical import resample_bars_causal
from trading.risk_engine.limits import RiskLimits
from trading.strategies.base import BaseStrategy


def parse_ohlcv_csv(
    csv_text: str,
    *,
    symbol: str = "EURUSD",
    timeframe: Timeframe = Timeframe.M15,
) -> list[OHLCVBar]:
    """Parse standard MT5, Dukascopy, or TradingView OHLCV CSV text into validated bars."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        raise ValueError("CSV must contain header columns (timestamp/date, open, high, low, close).")

    norm_fields = {f.strip().lower(): f for f in reader.fieldnames}
    ts_col = (
        norm_fields.get("timestamp")
        or norm_fields.get("datetime")
        or norm_fields.get("date")
        or norm_fields.get("time")
    )
    o_col = norm_fields.get("open")
    h_col = norm_fields.get("high")
    l_col = norm_fields.get("low")
    c_col = norm_fields.get("close")
    v_col = norm_fields.get("volume") or norm_fields.get("tick_volume")

    if not all([ts_col, o_col, h_col, l_col, c_col]):
        raise ValueError("CSV missing required columns: timestamp/date, open, high, low, close.")

    bars: list[OHLCVBar] = []
    sym = symbol.upper().replace("/", "")
    for row in reader:
        raw_ts = str(row[ts_col or ""]).strip().replace(".", "-").replace(" ", "T")
        if not raw_ts:
            continue
        ts = ensure_utc(datetime.fromisoformat(raw_ts.replace("Z", "+00:00")))
        o, h, lo, c = (
            float(row[o_col or ""]),
            float(row[h_col or ""]),
            float(row[l_col or ""]),
            float(row[c_col or ""]),
        )
        vol = float(row[v_col]) if v_col and row.get(v_col) else 0.0
        bars.append(
            OHLCVBar(
                symbol=sym,
                timeframe=timeframe,
                timestamp=ts,
                open=o,
                high=max(h, o, c),
                low=min(lo, o, c),
                close=c,
                volume=max(0.0, vol),
            )
        )
    bars.sort(key=lambda b: b.timestamp)
    if len(bars) < 200:
        raise ValueError(f"Parsed only {len(bars)} bars; at least 200 historical bars required.")
    return bars


class WalkForwardFoldResult(BaseModel):
    fold_index: int
    train_bars: int
    test_bars: int
    in_sample: PerformanceSummary
    out_of_sample: PerformanceSummary
    estimated_swap_drag_usd: float


class WalkForwardReport(BaseModel):
    strategy_id: str
    strategy_version: str
    symbol: str
    evaluated_at: datetime = Field(default_factory=utc_now)
    total_bars: int
    folds_count: int
    data_source: str
    aggregate_oos_net_pnl_usd: float
    aggregate_oos_trades: int
    walk_forward_efficiency_ratio: float
    positive_folds_pct: float
    overfitting_risk: str  # "low" | "moderate" | "elevated"
    folds: list[WalkForwardFoldResult] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class WalkForwardValidator:
    """Runs rolling multi-fold out-of-sample walk-forward evaluation with swap/rollover drag."""

    def __init__(
        self,
        *,
        initial_capital_usd: float = 10_000.0,
        cost_model: BacktestCostModel | None = None,
        risk_limits: RiskLimits | None = None,
    ) -> None:
        self.initial_capital_usd = initial_capital_usd
        self.cost_model = cost_model or BacktestCostModel()
        self.risk_limits = risk_limits or RiskLimits()

    def run(
        self,
        strategy: BaseStrategy,
        bars: list[OHLCVBar],
        *,
        symbol: str = "EURUSD",
        folds: int = 3,
        train_ratio: float = 0.65,
        swap_per_overnight_usd: float = 1.25,
        data_source: str = "synthetic_or_uploaded",
    ) -> WalkForwardReport:
        n = len(bars)
        k = max(2, min(6, folds))
        window_size = n // k
        if window_size < 180:
            k = max(2, n // 200)
            window_size = n // k

        engine = BacktestEngine(
            initial_capital_usd=self.initial_capital_usd,
            cost_model=self.cost_model,
            risk_limits=self.risk_limits,
        )

        fold_results: list[WalkForwardFoldResult] = []
        is_returns: list[float] = []
        oos_returns: list[float] = []
        total_oos_pnl = 0.0
        total_oos_trades = 0
        full_h4 = resample_bars_causal(bars, Timeframe.H4)

        for idx in range(k):
            start = idx * window_size
            end = n if idx == k - 1 else (idx + 1) * window_size
            segment = bars[start:end]
            split = int(len(segment) * train_ratio)
            is_bars = segment[:split]
            oos_bars = segment[split:]

            is_h4 = [b for b in full_h4 if b.timestamp <= is_bars[-1].timestamp] if is_bars else []
            oos_h4 = [b for b in full_h4 if b.timestamp <= oos_bars[-1].timestamp] if oos_bars else []
            is_res = engine.run(strategy, is_bars, h4_bars=is_h4, symbol=symbol)
            oos_res = engine.run(strategy, oos_bars, h4_bars=oos_h4, symbol=symbol)

            # Estimate overnight swap/rollover drag from OOS holding durations
            overnight_days = sum(
                max(0.0, (t.closed_at - t.opened_at).total_seconds() / 86400.0) for t in oos_res.trades
            )
            swap_drag = round(overnight_days * abs(swap_per_overnight_usd), 2)
            adj_oos_pnl = round(oos_res.summary.net_pnl_usd - swap_drag, 2)

            is_returns.append(is_res.summary.total_return_pct)
            oos_returns.append(oos_res.summary.total_return_pct)
            total_oos_pnl += adj_oos_pnl
            total_oos_trades += oos_res.summary.total_trades

            fold_results.append(
                WalkForwardFoldResult(
                    fold_index=idx + 1,
                    train_bars=len(is_bars),
                    test_bars=len(oos_bars),
                    in_sample=is_res.summary,
                    out_of_sample=oos_res.summary,
                    estimated_swap_drag_usd=swap_drag,
                )
            )

        avg_is = sum(is_returns) / len(is_returns) if is_returns else 0.0
        avg_oos = sum(oos_returns) / len(oos_returns) if oos_returns else 0.0
        # Never treat negative/negative return ratio as positive walk-forward efficiency
        if avg_is > 0.05:
            wfe = round(avg_oos / avg_is, 2)
        elif avg_is <= 0.0 and avg_oos <= 0.0:
            wfe = 0.0
        else:
            wfe = 1.0 if avg_oos > 0 else 0.0
        pos_folds = sum(1 for r in oos_returns if r > 0)
        pos_pct = round((pos_folds / len(oos_returns)) * 100.0, 1) if oos_returns else 0.0

        overfit = (
            "low"
            if (avg_oos > 0 and wfe >= 0.65 and pos_pct >= 60.0 and total_oos_trades >= 15)
            else ("moderate" if (avg_oos >= 0 and wfe >= 0.35) else "elevated")
        )
        notes = [
            f"Evaluated across {k} chronological walk-forward folds with spread, commission & swap drag.",
            f"Walk-Forward Efficiency (OOS/IS): {wfe:.2f}; Positive OOS folds: {pos_pct:.1f}%.",
        ]
        if total_oos_trades < 15:
            notes.append(
                "Sample size warning: upload 1–5 years of real broker M15 CSV data "
                "for statistically significant walk-forward conclusions."
            )

        return WalkForwardReport(
            strategy_id=strategy.strategy_id,
            strategy_version=strategy.version,
            symbol=symbol.upper().replace("/", ""),
            total_bars=n,
            folds_count=k,
            data_source=data_source,
            aggregate_oos_net_pnl_usd=round(total_oos_pnl, 2),
            aggregate_oos_trades=total_oos_trades,
            walk_forward_efficiency_ratio=wfe,
            positive_folds_pct=pos_pct,
            overfitting_risk=overfit,
            folds=fold_results,
            notes=notes,
        )

    @staticmethod
    def to_dict(report: WalkForwardReport) -> dict[str, Any]:
        return report.model_dump(mode="json")
