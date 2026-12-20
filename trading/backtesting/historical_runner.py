"""5-Year Multi-Regime Historical Execution Backtest Runner & CSV Importer."""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

from shared.constants.markets import Timeframe, get_instrument_spec
from shared.models.trading import BacktestCostModel, ClosedTrade, OHLCVBar
from trading.analytics.metrics import AnalyticsEngine
from trading.backtesting.engine import BacktestEngine
from trading.market_data.historical import generate_synthetic_bars_for_symbol, resample_bars_causal
from trading.risk_engine.limits import RiskLimits
from trading.strategies.base import BaseStrategy


class YearlyBreakdown(BaseModel):
    year: int
    trades: int
    win_rate_pct: float
    net_pnl_usd: float
    profit_factor: float
    max_drawdown_pct: float
    sharpe_ratio: float


class SessionBreakdown(BaseModel):
    session_name: str
    trades: int
    win_rate_pct: float
    net_pnl_usd: float
    expectancy_usd: float


class Historical5YearReport(BaseModel):
    symbol: str
    strategy_id: str
    strategy_version: str
    timeframe: str
    data_source: str
    is_synthetic_data: bool
    bars_analyzed: int
    start_timestamp: datetime | None = None
    end_timestamp: datetime | None = None
    span_days: float = 0.0
    span_years: float = 0.0
    cost_model: dict[str, Any] = Field(default_factory=dict)
    overall_summary: dict[str, Any] = Field(default_factory=dict)
    in_sample_summary: dict[str, Any] = Field(default_factory=dict)
    out_of_sample_summary: dict[str, Any] = Field(default_factory=dict)
    yearly_breakdown: list[YearlyBreakdown] = Field(default_factory=list)
    session_breakdown: list[SessionBreakdown] = Field(default_factory=list)
    scalping_diagnostics: dict[str, Any] = Field(default_factory=dict)
    recommendations: list[str] = Field(default_factory=list)
    config_hash: str
    dataset_hash: str

    def to_markdown(self) -> str:
        o = self.overall_summary
        lines = [
            f"# CYRVANTA 5-Year Historical Execution Report — {self.symbol} ({self.strategy_id})",
            (
                f"- **Timeframe**: {self.timeframe} | **Bars**: {self.bars_analyzed:,} | "
                f"**Span**: {self.span_years:.2f} yrs ({self.span_days:.0f} days)"
            ),
            f"- **Data Provenance**: `{self.data_source}` | **Synthetic Data**: `{self.is_synthetic_data}`",
            f"- **Config Hash**: `{self.config_hash}` | **Dataset Hash**: `{self.dataset_hash}`",
            "",
            "## Overall Performance",
            (
                f"- Trades: {o.get('total_trades', 0)} | Win Rate: {o.get('win_rate_pct', 0):.2f}% | "
                f"Profit Factor: {o.get('profit_factor', 0):.2f}"
            ),
            (
                f"- Net PnL: ${o.get('net_pnl_usd', 0):+.2f} | "
                f"Max Drawdown: {o.get('max_drawdown_pct', 0):.2f}% | "
                f"Sharpe: {o.get('sharpe_ratio', 0):.2f}"
            ),
            "",
            "## Yearly Attribution",
        ]
        for y in self.yearly_breakdown:
            lines.append(
                f"- **{y.year}**: {y.trades} trades, WR {y.win_rate_pct:.1f}%, "
                f"PF {y.profit_factor:.2f}, MaxDD {y.max_drawdown_pct:.2f}%, Net ${y.net_pnl_usd:+.2f}"
            )
        lines.append("")
        lines.append("## Session Attribution (UTC)")
        for s in self.session_breakdown:
            lines.append(
                f"- **{s.session_name}**: {s.trades} trades, WR {s.win_rate_pct:.1f}%, "
                f"Exp ${s.expectancy_usd:+.2f}, Net ${s.net_pnl_usd:+.2f}"
            )
        if self.recommendations:
            lines.append("")
            lines.append("## Engineering & Strategy Recommendations")
            for rec in self.recommendations:
                lines.append(f"- {rec}")
        return "\n".join(lines)


def _session_bucket(ts: datetime) -> str:
    h = ts.astimezone(UTC).hour
    if 0 <= h < 7:
        return "Asian (00-07 UTC)"
    if 7 <= h < 12:
        return "London Open (07-12 UTC)"
    if 12 <= h < 16:
        return "London/NY Overlap (12-16 UTC)"
    if 16 <= h < 21:
        return "New York Afternoon (16-21 UTC)"
    return "Rollover / Off-Peak (21-00 UTC)"


def _parse_timestamp_flexible(raw: str) -> datetime | None:
    s = raw.strip()
    if not s:
        return None
    # Unix epoch
    if s.isdigit():
        val = int(s)
        if val > 10_000_000_000:
            val //= 1000
        return datetime.fromtimestamp(val, tz=UTC)
    s_norm = s.replace("/", "-").replace(".", "-", 2)
    try:
        dt = datetime.fromisoformat(s_norm.replace("Z", "+00:00"))
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y.%m.%d %H:%M:%S", "%Y.%m.%d %H:%M"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


def parse_mt5_or_broker_csv(
    csv_text: str,
    *,
    symbol: str,
    timeframe: Timeframe = Timeframe.H1,
) -> list[OHLCVBar]:
    """Parse standard OHLCV CSV or MetaTrader 5 History Center CSV/TSV export."""
    clean = symbol.upper().replace("/", "")
    sample = csv_text[:1024]
    delimiter = "\t" if "\t" in sample else ","
    reader = csv.reader(io.StringIO(csv_text.strip()), delimiter=delimiter)
    rows = [r for r in reader if r and any(c.strip() for c in r)]
    if not rows:
        return []

    header = [c.strip().strip("<>").lower() for c in rows[0]]
    has_header = any(k in header for k in ("open", "close", "high", "low", "time", "date", "timestamp"))
    data_rows = rows[1:] if has_header else rows

    bars: list[OHLCVBar] = []
    seen_ts: set[datetime] = set()
    for row in data_rows:
        if has_header:
            mapped = {header[i]: row[i].strip() for i in range(min(len(header), len(row)))}
            date_part = mapped.get("date") or ""
            time_part = mapped.get("time") or ""
            ts_raw = (
                mapped.get("timestamp")
                or mapped.get("datetime")
                or (
                    f"{date_part} {time_part}".strip()
                    if date_part and time_part
                    else (time_part or date_part)
                )
            )
            o_s = mapped.get("open", "")
            h_s = mapped.get("high", "")
            l_s = mapped.get("low", "")
            c_s = mapped.get("close", "")
            v_s = mapped.get("tickvol") or mapped.get("vol") or mapped.get("volume") or "100"
        else:
            # Headerless MT5 standard: Date, Time, Open, High, Low, Close, TickVol... OR Timestamp,O,H,L,C,V
            if len(row) >= 6 and (":" in row[1] and ("." in row[0] or "-" in row[0])):
                ts_raw = f"{row[0].strip()} {row[1].strip()}"
                o_s, h_s, l_s, c_s = row[2], row[3], row[4], row[5]
                v_s = row[6] if len(row) > 6 else "100"
            elif len(row) >= 5:
                ts_raw = row[0]
                o_s, h_s, l_s, c_s = row[1], row[2], row[3], row[4]
                v_s = row[5] if len(row) > 5 else "100"
            else:
                continue

        ts = _parse_timestamp_flexible(ts_raw)
        if ts is None or ts in seen_ts:
            continue
        try:
            o, h, low, c = float(o_s), float(h_s), float(l_s), float(c_s)
            vol = float(v_s) if v_s else 100.0
        except ValueError:
            continue
        if min(o, h, low, c) <= 0 or h < low:
            continue
        seen_ts.add(ts)
        bars.append(
            OHLCVBar(
                symbol=clean,
                timeframe=timeframe,
                timestamp=ts,
                open=o,
                high=max(h, o, c),
                low=min(low, o, c),
                close=c,
                volume=max(0.0, vol),
            )
        )

    bars.sort(key=lambda b: b.timestamp)
    return bars


class Historical5YearRunner:
    """Executes multi-year realistic historical backtests with year & session attribution."""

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
        self.analytics = AnalyticsEngine()

    def build_benchmark_bars(
        self,
        *,
        symbol: str,
        years: float = 5.0,
        timeframe: Timeframe = Timeframe.H1,
        seed: int = 2021,
    ) -> list[OHLCVBar]:
        bars_per_year_m15 = 24_960
        m15_total = max(800, min(125_000, int(round(years * bars_per_year_m15))))
        m15_bars = generate_synthetic_bars_for_symbol(symbol, num_bars=m15_total, seed=seed)
        if timeframe == Timeframe.M15:
            return m15_bars
        return resample_bars_causal(m15_bars, timeframe)

    def run(
        self,
        strategy: BaseStrategy,
        bars: list[OHLCVBar],
        *,
        symbol: str,
        timeframe: Timeframe = Timeframe.H1,
        data_source: str = "historical_csv",
        is_synthetic: bool = False,
        split_ratio: float = 0.70,
    ) -> Historical5YearReport:
        clean = symbol.upper().replace("/", "")
        spec = get_instrument_spec(clean)
        if len(bars) < 250:
            raise ValueError(
                f"Need at least 250 bars for {clean}; received {len(bars)}."
            )
        h4_check = (
            bars
            if timeframe == Timeframe.H4
            else resample_bars_causal(bars, Timeframe.H4)
        )
        if len(h4_check) < 25:
            raise ValueError(
                f"Bar timestamps on {timeframe.value} must have continuous hourly/M15 density "
                f"so H4 resampling yields >= 25 bars (found {len(h4_check)} complete H4 bars)."
            )
        engine = BacktestEngine(
            initial_capital_usd=self.initial_capital_usd,
            cost_model=self.cost_model,
            risk_limits=self.risk_limits,
        )
        full_result = engine.run(
            strategy,
            bars,
            symbol=clean,
            data_source=data_source,
            is_synthetic=is_synthetic,
        )
        trades = full_result.trades
        if len(bars) < 2000:
            oos_report = engine.run_out_of_sample(
                strategy,
                bars,
                split_ratio=split_ratio,
                symbol=clean,
                data_source=data_source,
                is_synthetic=is_synthetic,
            )
            in_sample_summary = oos_report.in_sample.summary
            out_of_sample_summary = oos_report.out_of_sample.summary
        else:
            split_idx = max(1, min(len(bars) - 1, int(len(bars) * split_ratio)))
            split_ts = bars[split_idx].timestamp
            is_trades = [t for t in trades if t.opened_at < split_ts]
            oos_trades = [t for t in trades if t.opened_at >= split_ts]
            in_sample_summary = self.analytics.compute_summary(
                is_trades, initial_capital_usd=self.initial_capital_usd
            )
            out_of_sample_summary = self.analytics.compute_summary(
                oos_trades, initial_capital_usd=self.initial_capital_usd
            )

        by_year: dict[int, list[ClosedTrade]] = defaultdict(list)
        by_session: dict[str, list[ClosedTrade]] = defaultdict(list)
        hold_minutes: list[float] = []
        cost_drag_total = 0.0
        gross_total = 0.0
        for tr in trades:
            by_year[tr.opened_at.year].append(tr)
            by_session[_session_bucket(tr.opened_at)].append(tr)
            hold_minutes.append(max(0.0, (tr.closed_at - tr.opened_at).total_seconds() / 60.0))
            cost_drag_total += tr.spread_cost_usd + tr.commission_usd + tr.slippage_cost_usd
            gross_total += tr.gross_pnl_usd

        yearly_rows: list[YearlyBreakdown] = []
        for yr in sorted(by_year.keys()):
            yr_trades = by_year[yr]
            ys = self.analytics.compute_summary(yr_trades, initial_capital_usd=self.initial_capital_usd)
            yearly_rows.append(
                YearlyBreakdown(
                    year=yr,
                    trades=ys.total_trades,
                    win_rate_pct=ys.win_rate_pct,
                    net_pnl_usd=ys.net_pnl_usd,
                    profit_factor=ys.profit_factor,
                    max_drawdown_pct=ys.max_drawdown_pct,
                    sharpe_ratio=ys.sharpe_ratio,
                )
            )

        session_rows: list[SessionBreakdown] = []
        for s_name, s_trades in sorted(
            by_session.items(),
            key=lambda kv: sum(t.net_pnl_usd for t in kv[1]),
            reverse=True,
        ):
            ss = self.analytics.compute_summary(s_trades, initial_capital_usd=self.initial_capital_usd)
            session_rows.append(
                SessionBreakdown(
                    session_name=s_name,
                    trades=ss.total_trades,
                    win_rate_pct=ss.win_rate_pct,
                    net_pnl_usd=ss.net_pnl_usd,
                    expectancy_usd=ss.expected_value_usd,
                )
            )

        start_ts = bars[0].timestamp if bars else None
        end_ts = bars[-1].timestamp if bars else None
        span_days = round((end_ts - start_ts).total_seconds() / 86400.0, 1) if (start_ts and end_ts) else 0.0
        span_years = round(span_days / 365.25, 2) if span_days > 0 else 0.0

        cost_pct_of_gross = (
            round((cost_drag_total / abs(gross_total)) * 100.0, 2) if abs(gross_total) > 1e-6 else 0.0
        )
        avg_hold_min = round(sum(hold_minutes) / len(hold_minutes), 1) if hold_minutes else 0.0
        losing_years = [y.year for y in yearly_rows if y.net_pnl_usd < 0]

        recommendations: list[str] = []
        if is_synthetic:
            recommendations.append(
                "Benchmark ran on synthetic multi-regime candles; import your broker's real "
                "5-year MT5/CSV history before live parameter locking."
            )
        if span_years < 3.0:
            recommendations.append(
                f"Span covers {span_years:.2f} years ({len(bars):,} bars). Upload full 5-year "
                "broker history (~31,200 H1 or ~124,800 M15 bars) for multi-cycle validation."
            )
        if losing_years:
            recommendations.append(
                f"Negative annual expectancy detected in year(s) {losing_years} — verify regime "
                "filters or higher-timeframe bias during those macro regimes."
            )
        weak_sessions = [s.session_name for s in session_rows if s.trades >= 10 and s.net_pnl_usd < 0]
        if weak_sessions:
            recommendations.append(
                f"Unprofitable scalping sessions detected: {', '.join(weak_sessions)}. "
                "Restrict `allowed_sessions` in Bot Automation to profitable hours."
            )
        if cost_pct_of_gross > 45.0:
            recommendations.append(
                f"Transaction cost drag is {cost_pct_of_gross:.1f}% of gross move (avg spread "
                f"{self.cost_model.spread_pips}p + comm "
                f"${self.cost_model.commission_per_lot_round_turn_usd}/lot). Prefer Raw ECN or wider TP."
            )
        if out_of_sample_summary.total_trades < 30:
            recommendations.append(
                "Out-of-sample trade count is under 30; lower timeframe or multi-pair portfolio "
                "evaluation needed for statistical power."
            )
        if not recommendations:
            recommendations.append(
                "Multi-year edge, cost resilience, and out-of-sample stability passed baseline gates. "
                "Proceed to the 2-Week Live/Paper Auditable Run before scaling capital."
            )

        return Historical5YearReport(
            symbol=clean,
            strategy_id=strategy.strategy_id,
            strategy_version=strategy.version,
            timeframe=timeframe.value,
            data_source=data_source,
            is_synthetic_data=is_synthetic,
            bars_analyzed=len(bars),
            start_timestamp=start_ts,
            end_timestamp=end_ts,
            span_days=span_days,
            span_years=span_years,
            cost_model={
                "spread_pips": self.cost_model.spread_pips,
                "commission_per_lot_round_turn_usd": self.cost_model.commission_per_lot_round_turn_usd,
                "slippage_pips": self.cost_model.slippage_pips,
                "default_max_spread_pips": spec.default_max_spread_pips,
            },
            overall_summary=full_result.summary.model_dump(mode="json"),
            in_sample_summary=in_sample_summary.model_dump(mode="json"),
            out_of_sample_summary=out_of_sample_summary.model_dump(mode="json"),
            yearly_breakdown=yearly_rows,
            session_breakdown=session_rows,
            scalping_diagnostics={
                "avg_hold_minutes": avg_hold_min,
                "total_cost_drag_usd": round(cost_drag_total, 2),
                "cost_drag_pct_of_gross": cost_pct_of_gross,
                "walk_forward_efficiency": round(
                    out_of_sample_summary.sharpe_ratio
                    / max(0.05, abs(in_sample_summary.sharpe_ratio)),
                    3,
                )
                if in_sample_summary.sharpe_ratio > 0
                else 0.0,
            },
            recommendations=recommendations,
            config_hash=full_result.config_hash,
            dataset_hash=full_result.dataset_hash,
        )
