"""Look-ahead-free, cost-aware, Risk-Engine-coupled backtesting and out-of-sample engine."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pandas as pd
from pydantic import BaseModel, Field

from shared.constants.markets import (
    AutonomyMode,
    MarketRegime,
    OrderSide,
    Timeframe,
    TradingEnvironment,
    get_instrument_spec,
)
from shared.models.trading import (
    AccountSnapshot,
    BacktestCostModel,
    ClosedTrade,
    MarketContext,
    OHLCVBar,
    OrderRequest,
    Tick,
    TradeSignal,
)
from shared.utilities.time_utils import stable_hash, utc_now
from trading.analytics.metrics import AnalyticsEngine, PerformanceSummary
from trading.intelligence.indicators import compute_adx, compute_atr, compute_ema, compute_rsi
from trading.market_data.historical import bars_to_dataframe, resample_bars_causal
from trading.risk_engine.engine import RiskEngine
from trading.risk_engine.limits import KillSwitchState, RiskLimits
from trading.strategies.base import BaseStrategy
from trading.strategies.eurusd_trend_following import EURUSDTrendFollowingStrategy


@dataclass
class _SimPosition:
    client_order_id: str
    symbol: str
    side: OrderSide
    volume_lots: float
    entry_price: float
    stop_loss: float
    take_profit: float
    opened_at: datetime
    entry_spread_cost_usd: float
    entry_slippage_cost_usd: float
    entry_slippage_pips: float
    risk_usd: float


class BacktestResult(BaseModel):
    """Single reproducible backtest run result."""

    strategy_id: str
    strategy_version: str
    symbol: str
    config_hash: str
    dataset_hash: str
    bars_evaluated: int
    signals_generated: int
    signals_risk_rejected: int
    cost_model: BacktestCostModel
    summary: PerformanceSummary
    trades: list[ClosedTrade] = Field(default_factory=list)
    equity_curve: list[float] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=utc_now)


class OutOfSampleReport(BaseModel):
    """Chronological in-sample vs out-of-sample robustness evaluation report."""

    strategy_id: str
    strategy_version: str
    symbol: str
    split_ratio: float
    config_hash: str
    dataset_hash: str
    in_sample: BacktestResult
    out_of_sample: BacktestResult
    robustness_notes: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=utc_now)

    def to_markdown(self) -> str:
        is_s = self.in_sample.summary
        oos_s = self.out_of_sample.summary
        cm = self.in_sample.cost_model
        lines = [
            f"# CYRVANTA Quantitative Backtest & Out-of-Sample Report — {self.symbol}",
            "",
            f"- **Strategy**: `{self.strategy_id}` v`{self.strategy_version}`",
            f"- **Config Hash**: `{self.config_hash[:16]}`",
            f"- **Dataset Hash**: `{self.dataset_hash[:16]}`",
            f"- **Split**: {int(self.split_ratio * 100)}% In-Sample / "
            f"{int((1 - self.split_ratio) * 100)}% Out-of-Sample",
            f"- **Cost Model**: Spread {cm.spread_pips} pips, "
            f"Commission ${cm.commission_per_lot_round_turn_usd}/lot, "
            f"Slippage {cm.slippage_pips} pips",
            "",
            "> **Note**: Results are generated from historical/synthetic data with explicit "
            "transaction costs and Risk Engine enforcement. Past or simulated performance does "
            "not guarantee future results.",
            "",
            "## Performance Comparison",
            "",
            "| Metric | In-Sample | Out-of-Sample |",
            "| :--- | ---: | ---: |",
            f"| Bars Evaluated | {self.in_sample.bars_evaluated} | {self.out_of_sample.bars_evaluated} |",
            f"| Signals Generated | {self.in_sample.signals_generated} | "
            f"{self.out_of_sample.signals_generated} |",
            f"| Signals Rejected by Risk Engine | {self.in_sample.signals_risk_rejected} | "
            f"{self.out_of_sample.signals_risk_rejected} |",
            f"| Completed Trades | {is_s.total_trades} | {oos_s.total_trades} |",
            f"| Win Rate (%) | {is_s.win_rate_pct:.2f}% | {oos_s.win_rate_pct:.2f}% |",
            f"| Profit Factor | {is_s.profit_factor:.3f} | {oos_s.profit_factor:.3f} |",
            f"| Expected Value ($ / trade) | ${is_s.expected_value_usd:.2f} | "
            f"${oos_s.expected_value_usd:.2f} |",
            f"| Net P/L ($) | ${is_s.net_pnl_usd:.2f} | ${oos_s.net_pnl_usd:.2f} |",
            f"| Total Return (%) | {is_s.total_return_pct:.2f}% | {oos_s.total_return_pct:.2f}% |",
            f"| Total Transaction Cost Drag ($) | ${is_s.total_cost_drag_usd:.2f} | "
            f"${oos_s.total_cost_drag_usd:.2f} |",
            f"| Max Drawdown (%) | {is_s.max_drawdown_pct:.2f}% | {oos_s.max_drawdown_pct:.2f}% |",
            f"| Sharpe Ratio | {is_s.sharpe_ratio:.3f} | {oos_s.sharpe_ratio:.3f} |",
            f"| Sortino Ratio | {is_s.sortino_ratio:.3f} | {oos_s.sortino_ratio:.3f} |",
            "",
            "## Robustness Observations",
            "",
        ]
        for note in self.robustness_notes:
            lines.append(f"- {note}")
        return "\n".join(lines) + "\n"


class BacktestEngine:
    """Strictly causal bar-by-bar backtesting engine coupled to the real RiskEngine."""

    def __init__(
        self,
        *,
        initial_capital_usd: float = 10_000.0,
        cost_model: BacktestCostModel | None = None,
        risk_limits: RiskLimits | None = None,
    ) -> None:
        self.initial_capital_usd = float(initial_capital_usd)
        self.cost_model = cost_model or BacktestCostModel()
        self.risk_limits = risk_limits or RiskLimits()
        self.analytics = AnalyticsEngine()

    def run(
        self,
        strategy: BaseStrategy,
        m15_bars: list[OHLCVBar],
        h4_bars: list[OHLCVBar] | None = None,
        *,
        symbol: str = "EURUSD",
    ) -> BacktestResult:
        """Execute a strictly causal backtest on chronological M15 & H4 bars."""
        sym = symbol.upper().replace("/", "")
        spec = get_instrument_spec(sym)
        if h4_bars is None:
            h4_bars = resample_bars_causal(m15_bars, Timeframe.H4)

        config_hash = stable_hash(
            {
                "strategy_id": strategy.strategy_id,
                "strategy_version": strategy.version,
                "parameters": strategy.parameters,
                "cost_model": self.cost_model.model_dump(),
                "risk_limits": self.risk_limits.model_dump(),
                "initial_capital_usd": self.initial_capital_usd,
            }
        )
        dataset_hash = stable_hash(
            {
                "symbol": sym,
                "count": len(m15_bars),
                "first": m15_bars[0].timestamp.isoformat() if m15_bars else None,
                "last": m15_bars[-1].timestamp.isoformat() if m15_bars else None,
                "first_close": m15_bars[0].close if m15_bars else None,
                "last_close": m15_bars[-1].close if m15_bars else None,
            }
        )

        risk_engine = RiskEngine(
            limits=self.risk_limits,
            kill_switch=KillSwitchState(
                autonomy_mode=AutonomyMode.AUTONOMOUS,
                authorized_autonomous_strategies={strategy.strategy_id},
            ),
        )

        m15_df = bars_to_dataframe(m15_bars)
        h4_df = bars_to_dataframe(h4_bars)
        params = strategy.parameters

        # Precompute strictly causal indicators (ewm adjust=False depends ONLY on indices <= t)
        h4_fast = compute_ema(h4_df["close"], int(params.get("h4_ema_fast", 20))).to_numpy()
        h4_slow = compute_ema(h4_df["close"], int(params.get("h4_ema_slow", 50))).to_numpy()
        h4_adx = compute_adx(h4_df, int(params.get("h4_adx_period", 14))).to_numpy()
        h4_close = h4_df["close"].to_numpy()

        m15_fast = compute_ema(m15_df["close"], int(params.get("m15_ema_fast", 9))).to_numpy()
        m15_slow = compute_ema(m15_df["close"], int(params.get("m15_ema_slow", 21))).to_numpy()
        m15_atr_series = compute_atr(m15_df, int(params.get("m15_atr_period", 14)))
        m15_atr = m15_atr_series.to_numpy()
        m15_atr_med = m15_atr_series.rolling(96, min_periods=20).median().to_numpy()
        m15_rsi = compute_rsi(m15_df["close"], int(params.get("m15_rsi_period", 14))).to_numpy()

        balance = self.initial_capital_usd
        bal_digits = 4 if balance < 500.0 else 2
        high_water_mark = self.initial_capital_usd
        start_of_day_equity = self.initial_capital_usd
        daily_realized_pnl = 0.0
        current_day = m15_bars[0].timestamp.date() if m15_bars else None

        open_positions: list[_SimPosition] = []
        closed_trades: list[ClosedTrade] = []
        equity_curve: list[float] = [balance]
        signals_generated = 0
        signals_rejected = 0

        warmup_h4 = int(params.get("h4_ema_slow", 50)) + 2
        h4_timestamps = [b.timestamp for b in h4_bars]
        h4_ptr = 0

        for idx in range(len(m15_bars) - 1):
            bar = m15_bars[idx]
            next_bar = m15_bars[idx + 1]

            if current_day != bar.timestamp.date():
                current_day = bar.timestamp.date()
                unreal = self._compute_unrealized(open_positions, bar.close, spec, balance_digits=bal_digits)
                start_of_day_equity = balance + unreal
                daily_realized_pnl = 0.0

            # 1. Conservative intrabar SL/TP evaluation (SL executes before TP on collision)
            still_open: list[_SimPosition] = []
            for pos in open_positions:
                exit_price, close_reason = self._check_exit_on_bar(pos, bar, spec)
                if exit_price is not None and close_reason is not None:
                    trade = self._finalize_trade(
                        pos=pos,
                        exit_price=exit_price,
                        closed_at=bar.timestamp,
                        close_reason=close_reason,
                        spec=spec,
                        strategy=strategy,
                        balance_digits=bal_digits,
                    )
                    closed_trades.append(trade)
                    bal_digits = 4 if balance < 500.0 else 2
                    balance = round(balance + trade.net_pnl_usd, bal_digits)
                    daily_realized_pnl = round(daily_realized_pnl + trade.net_pnl_usd, bal_digits)
                    dd_pct = (
                        ((high_water_mark - balance) / high_water_mark) * 100.0
                        if high_water_mark > 0 and balance < high_water_mark
                        else 0.0
                    )
                    risk_engine.record_trade_outcome(
                        is_win=trade.net_pnl_usd > 0,
                        current_drawdown_pct=dd_pct,
                        environment=TradingEnvironment.DEMO,
                        now=bar.timestamp,
                    )
                else:
                    still_open.append(pos)
            open_positions = still_open

            unreal = self._compute_unrealized(open_positions, bar.close, spec, balance_digits=bal_digits)
            equity = round(balance + unreal, bal_digits)
            high_water_mark = max(high_water_mark, equity)
            equity_curve.append(equity)

            # Advance closed H4 pointer strictly causally
            while h4_ptr < len(h4_timestamps) and h4_timestamps[h4_ptr] <= bar.timestamp:
                h4_ptr += 1

            if idx < 40 or h4_ptr < warmup_h4:
                continue

            h_i = h4_ptr - 1
            if isinstance(strategy, EURUSDTrendFollowingStrategy):
                signal = self._evaluate_eurusd_fast(
                    strategy=strategy,
                    sym=sym,
                    spec=spec,
                    bar=bar,
                    prev_bar=m15_bars[idx - 1],
                    h4_fast_curr=float(h4_fast[h_i]),
                    h4_fast_prev=float(h4_fast[h_i - 1]),
                    h4_slow_curr=float(h4_slow[h_i]),
                    h4_close_curr=float(h4_close[h_i]),
                    h4_adx_curr=float(h4_adx[h_i]),
                    ef_curr=float(m15_fast[idx]),
                    ef_prev=float(m15_fast[idx - 1]),
                    es_curr=float(m15_slow[idx]),
                    es_prev=float(m15_slow[idx - 1]),
                    atr_curr=float(m15_atr[idx]),
                    atr_med=float(m15_atr_med[idx]),
                    rsi_curr=float(m15_rsi[idx]),
                )
            else:
                signal = strategy.evaluate(
                    sym,
                    m15_bars[max(0, idx - 120) : idx + 1],
                    h4_bars[max(0, h4_ptr - 120) : h4_ptr],
                )

            if signal is None:
                continue

            signals_generated += 1

            bar_spread_pips = (
                bar.spread_pips
                if self.cost_model.use_bar_spread_when_available and bar.spread_pips > 0
                else self.cost_model.spread_pips
            )
            effective_spread_pips = max(bar_spread_pips, self.cost_model.spread_pips)
            half_sp = (effective_spread_pips * spec.pip_size) / 2.0
            tick = Tick(
                symbol=sym,
                timestamp=bar.timestamp,
                bid=round(bar.close - half_sp, spec.digits),
                ask=round(bar.close + half_sp, spec.digits),
                pip_size=spec.pip_size,
            )

            total_exp = sum(
                (p.volume_lots * spec.notional_usd_per_standard_lot(bar.close))
                / self.risk_limits.leverage
                for p in open_positions
            )
            open_risk_usd = sum(
                (abs(p.entry_price - p.stop_loss) / max(spec.pip_size, 1e-9))
                * spec.pip_value_per_standard_lot(bar.close)
                * p.volume_lots
                for p in open_positions
            )
            current_open_risk_pct = round((open_risk_usd / equity) * 100.0, 3) if equity > 0 else 0.0
            snapshot = AccountSnapshot(
                workspace_id="backtest",
                environment=TradingEnvironment.DEMO,
                balance_usd=balance,
                equity_usd=equity,
                margin_used_usd=round(total_exp, 2),
                free_margin_usd=round(max(0.0, equity - total_exp), 2),
                start_of_day_equity_usd=start_of_day_equity,
                high_water_mark_equity_usd=high_water_mark,
                daily_realized_pnl_usd=daily_realized_pnl,
                daily_unrealized_pnl_usd=unreal,
                open_positions_count=len(open_positions),
                total_exposure_usd=round(total_exp, 2),
                exposure_by_symbol_usd={sym: round(total_exp, 2)} if total_exp > 0 else {},
                timestamp=bar.timestamp,
            )

            order = OrderRequest(
                client_order_id=f"bt-{idx}-{signal.side.value}",
                workspace_id="backtest",
                symbol=sym,
                side=signal.side,
                requested_price=next_bar.open,
                stop_loss=signal.stop_loss,
                take_profit=signal.take_profit,
                strategy_id=strategy.strategy_id,
                strategy_version=strategy.version,
                signal_id=signal.signal_id,
                environment=TradingEnvironment.DEMO,
                timestamp=bar.timestamp,
            )

            approval = risk_engine.evaluate(
                order,
                snapshot,
                tick,
                now=bar.timestamp,
                current_open_risk_pct=current_open_risk_pct,
            )
            if not approval.approved:
                signals_rejected += 1
                continue

            # Execute strictly at NEXT bar open + spread/2 + adverse slippage
            slip_pips = self.cost_model.slippage_pips
            slip_px = slip_pips * spec.pip_size
            if signal.side == OrderSide.BUY:
                entry_fill = round(next_bar.open + half_sp + slip_px, spec.digits)
            else:
                entry_fill = round(next_bar.open - half_sp - slip_px, spec.digits)

            sl_dist = abs(signal.entry_price - signal.stop_loss)
            tp_dist = abs(signal.take_profit - signal.entry_price)
            if signal.side == OrderSide.BUY:
                adj_sl = round(entry_fill - sl_dist, spec.digits)
                adj_tp = round(entry_fill + tp_dist, spec.digits)
            else:
                adj_sl = round(entry_fill + sl_dist, spec.digits)
                adj_tp = round(entry_fill - tp_dist, spec.digits)

            pip_val = spec.pip_value_per_standard_lot(entry_fill)
            spread_cost = round(effective_spread_pips * pip_val * approval.approved_lots, 2)
            slip_cost = round(slip_pips * pip_val * approval.approved_lots, 2)

            open_positions.append(
                _SimPosition(
                    client_order_id=order.client_order_id,
                    symbol=sym,
                    side=signal.side,
                    volume_lots=approval.approved_lots,
                    entry_price=entry_fill,
                    stop_loss=adj_sl,
                    take_profit=adj_tp,
                    opened_at=next_bar.timestamp,
                    entry_spread_cost_usd=spread_cost,
                    entry_slippage_cost_usd=slip_cost,
                    entry_slippage_pips=slip_pips,
                    risk_usd=approval.estimated_risk_usd,
                )
            )

        if m15_bars and open_positions:
            final_bar = m15_bars[-1]
            final_sp_pips = max(
                final_bar.spread_pips
                if self.cost_model.use_bar_spread_when_available and final_bar.spread_pips > 0
                else self.cost_model.spread_pips,
                self.cost_model.spread_pips,
            )
            final_half_sp = (final_sp_pips * spec.pip_size) / 2.0
            for pos in open_positions:
                liq_px = (
                    round(final_bar.close - final_half_sp, spec.digits)
                    if pos.side == OrderSide.BUY
                    else round(final_bar.close + final_half_sp, spec.digits)
                )
                trade = self._finalize_trade(
                    pos=pos,
                    exit_price=liq_px,
                    closed_at=final_bar.timestamp,
                    close_reason="end_of_test",
                    spec=spec,
                    strategy=strategy,
                    balance_digits=bal_digits,
                )
                closed_trades.append(trade)
                bal_digits = 4 if balance < 500.0 else 2
                balance = round(balance + trade.net_pnl_usd, bal_digits)
                dd_pct = (
                    ((high_water_mark - balance) / high_water_mark) * 100.0
                    if high_water_mark > 0 and balance < high_water_mark
                    else 0.0
                )
                risk_engine.record_trade_outcome(
                    is_win=trade.net_pnl_usd > 0,
                    current_drawdown_pct=dd_pct,
                    environment=TradingEnvironment.DEMO,
                    now=final_bar.timestamp,
                )
            equity_curve.append(balance)

        summary = self.analytics.compute_summary(
            closed_trades,
            initial_capital_usd=self.initial_capital_usd,
            equity_curve=equity_curve,
        )

        return BacktestResult(
            strategy_id=strategy.strategy_id,
            strategy_version=strategy.version,
            symbol=sym,
            config_hash=config_hash,
            dataset_hash=dataset_hash,
            bars_evaluated=len(m15_bars),
            signals_generated=signals_generated,
            signals_risk_rejected=signals_rejected,
            cost_model=self.cost_model,
            summary=summary,
            trades=closed_trades,
            equity_curve=equity_curve,
        )

    def _evaluate_eurusd_fast(
        self,
        *,
        strategy: EURUSDTrendFollowingStrategy,
        sym: str,
        spec: Any,
        bar: OHLCVBar,
        prev_bar: OHLCVBar,
        h4_fast_curr: float,
        h4_fast_prev: float,
        h4_slow_curr: float,
        h4_close_curr: float,
        h4_adx_curr: float,
        ef_curr: float,
        ef_prev: float,
        es_curr: float,
        es_prev: float,
        atr_curr: float,
        atr_med: float,
        rsi_curr: float,
    ) -> TradeSignal | None:
        params = strategy.parameters
        if pd.isna(atr_curr) or atr_curr <= 0:
            return None
        if bar.spread_pips > float(params["max_spread_pips"]):
            return None

        vol_regime = "normal"
        if not pd.isna(atr_med) and atr_med > 0:
            if atr_curr > atr_med * 2.2:
                vol_regime = "high"
            elif atr_curr < atr_med * 0.55:
                vol_regime = "low"
        if vol_regime == "high":
            return None

        min_adx = float(params["h4_min_adx"])
        if (
            h4_fast_curr > h4_slow_curr
            and h4_close_curr > h4_fast_curr
            and h4_fast_curr > h4_fast_prev
            and h4_adx_curr >= min_adx
        ):
            h4_bias = "bullish"
            regime = MarketRegime.TRENDING_BULLISH
        elif (
            h4_fast_curr < h4_slow_curr
            and h4_close_curr < h4_fast_curr
            and h4_fast_curr < h4_fast_prev
            and h4_adx_curr >= min_adx
        ):
            h4_bias = "bearish"
            regime = MarketRegime.TRENDING_BEARISH
        else:
            return None

        tol = float(params["pullback_tolerance_atr"]) * atr_curr
        side: OrderSide | None = None
        trigger_desc = ""

        if h4_bias == "bullish":
            fresh_cross = ef_prev <= es_prev and ef_curr > es_curr
            pullback = (
                ef_curr > es_curr
                and min(prev_bar.low, bar.low) <= ef_curr + tol
                and bar.close > bar.open
                and bar.close > ef_curr
            )
            rsi_ok = float(params["rsi_long_min"]) <= rsi_curr <= float(params["rsi_long_max"])
            if (fresh_cross or pullback) and rsi_ok:
                side = OrderSide.BUY
                trigger_desc = (
                    "M15 bullish EMA crossover" if fresh_cross else "M15 bullish pullback continuation"
                )
        else:
            fresh_cross = ef_prev >= es_prev and ef_curr < es_curr
            pullback = (
                ef_curr < es_curr
                and max(prev_bar.high, bar.high) >= ef_curr - tol
                and bar.close < bar.open
                and bar.close < ef_curr
            )
            rsi_ok = float(params["rsi_short_min"]) <= rsi_curr <= float(params["rsi_short_max"])
            if (fresh_cross or pullback) and rsi_ok:
                side = OrderSide.SELL
                trigger_desc = (
                    "M15 bearish EMA crossover" if fresh_cross else "M15 bearish pullback continuation"
                )

        if side is None:
            return None

        sl_pips = strategy.compute_volatility_stop_pips(
            spec=spec,
            atr_price=atr_curr,
            reference_price=bar.close,
            atr_multiplier=float(params["atr_sl_multiplier"]),
            min_sl_pips=float(params["min_sl_pips"]),
            max_sl_pips=float(params["max_sl_pips"]),
            spread_pips=bar.spread_pips,
        )
        sl_dist = sl_pips * spec.pip_size
        rr = float(params["reward_risk_ratio"])
        tp_dist = sl_dist * rr

        if side == OrderSide.BUY:
            sl = round(bar.close - sl_dist, spec.digits)
            tp = round(bar.close + tp_dist, spec.digits)
        else:
            sl = round(bar.close + sl_dist, spec.digits)
            tp = round(bar.close - tp_dist, spec.digits)

        ctx = MarketContext(
            symbol=sym,
            timestamp=bar.timestamp,
            regime=regime,
            h4_bias=h4_bias,
            h4_ema_fast=round(h4_fast_curr, 5),
            h4_ema_slow=round(h4_slow_curr, 5),
            h4_adx=round(h4_adx_curr, 2),
            m15_ema_fast=round(ef_curr, 5),
            m15_ema_slow=round(es_curr, 5),
            m15_atr=round(atr_curr, 6),
            m15_rsi=round(rsi_curr, 2),
            current_spread_pips=bar.spread_pips,
            volatility_regime=vol_regime,
        )
        conf = min(0.95, max(0.50, 0.50 + (h4_adx_curr / 100.0)))
        return TradeSignal(
            strategy_id=strategy.strategy_id,
            strategy_version=strategy.version,
            symbol=sym,
            timeframe=strategy.entry_timeframe,
            side=side,
            timestamp=bar.timestamp,
            entry_price=round(bar.close, spec.digits),
            stop_loss=sl,
            take_profit=tp,
            confidence=round(conf, 3),
            rationale=f"{trigger_desc} aligned with {h4_bias} H4 bias (ADX={h4_adx_curr:.1f}).",
            market_context=ctx,
            strategy_parameters=params,
        )

    def run_out_of_sample(
        self,
        strategy: BaseStrategy,
        m15_bars: list[OHLCVBar],
        *,
        split_ratio: float = 0.70,
        symbol: str = "EURUSD",
    ) -> OutOfSampleReport:
        """Split historical data chronologically into In-Sample and Out-of-Sample windows."""
        if not 0.5 <= split_ratio <= 0.85:
            raise ValueError("split_ratio must be between 0.50 and 0.85")
        split_idx = int(len(m15_bars) * split_ratio)
        in_sample_bars = m15_bars[:split_idx]
        out_sample_bars = m15_bars[split_idx:]
        full_h4 = resample_bars_causal(m15_bars, Timeframe.H4)
        in_h4 = [b for b in full_h4 if b.timestamp <= in_sample_bars[-1].timestamp] if in_sample_bars else []
        out_h4 = (
            [b for b in full_h4 if b.timestamp <= out_sample_bars[-1].timestamp]
            if out_sample_bars
            else []
        )

        in_res = self.run(strategy, in_sample_bars, h4_bars=in_h4, symbol=symbol)
        out_res = self.run(strategy, out_sample_bars, h4_bars=out_h4, symbol=symbol)

        notes: list[str] = []
        if out_res.summary.total_trades == 0:
            notes.append("Out-of-sample window generated 0 trades; expand sample length before conclusions.")
        else:
            pf_delta = out_res.summary.profit_factor - in_res.summary.profit_factor
            notes.append(
                f"Out-of-sample Profit Factor ({out_res.summary.profit_factor:.3f}) vs "
                f"In-Sample ({in_res.summary.profit_factor:.3f}), delta={pf_delta:+.3f}."
            )
            notes.append(
                f"Out-of-sample Max Drawdown remained at {out_res.summary.max_drawdown_pct:.2f}% "
                f"(policy cap {self.risk_limits.max_drawdown_pct:.1f}%)."
            )
            notes.append(
                f"Transaction cost drag absorbed ${out_res.summary.total_cost_drag_usd:.2f} "
                "in out-of-sample testing (spread + commission + slippage)."
            )

        return OutOfSampleReport(
            strategy_id=strategy.strategy_id,
            strategy_version=strategy.version,
            symbol=symbol.upper().replace("/", ""),
            split_ratio=split_ratio,
            config_hash=in_res.config_hash,
            dataset_hash=stable_hash([in_res.dataset_hash, out_res.dataset_hash]),
            in_sample=in_res,
            out_of_sample=out_res,
            robustness_notes=notes,
        )

    def _compute_unrealized(
        self,
        positions: list[_SimPosition],
        price: float,
        spec: Any,
        *,
        balance_digits: int = 2,
    ) -> float:
        total = 0.0
        pip_val = spec.pip_value_per_standard_lot(price)
        for pos in positions:
            pips = (
                (price - pos.entry_price) / spec.pip_size
                if pos.side == OrderSide.BUY
                else (pos.entry_price - price) / spec.pip_size
            )
            total += pips * pip_val * pos.volume_lots
        return round(total, balance_digits)

    def _check_exit_on_bar(
        self,
        pos: _SimPosition,
        bar: OHLCVBar,
        spec: Any,
    ) -> tuple[float | None, str | None]:
        """Conservative intrabar SL/TP check: if both hit in same candle, SL executes first."""
        slip = self.cost_model.slippage_pips * spec.pip_size
        if pos.side == OrderSide.BUY:
            sl_hit = bar.low <= pos.stop_loss
            tp_hit = bar.high >= pos.take_profit
            if sl_hit:
                return round(pos.stop_loss - slip, spec.digits), "stop_loss"
            if tp_hit:
                return round(pos.take_profit, spec.digits), "take_profit"
        else:
            sl_hit = bar.high >= pos.stop_loss
            tp_hit = bar.low <= pos.take_profit
            if sl_hit:
                return round(pos.stop_loss + slip, spec.digits), "stop_loss"
            if tp_hit:
                return round(pos.take_profit, spec.digits), "take_profit"
        return None, None

    def _finalize_trade(
        self,
        *,
        pos: _SimPosition,
        exit_price: float,
        closed_at: datetime,
        close_reason: str,
        spec: Any,
        strategy: BaseStrategy,
        balance_digits: int = 2,
    ) -> ClosedTrade:
        pips = (
            (exit_price - pos.entry_price) / spec.pip_size
            if pos.side == OrderSide.BUY
            else (pos.entry_price - exit_price) / spec.pip_size
        )
        pip_val = spec.pip_value_per_standard_lot(exit_price)
        gross_pnl = round(pips * pip_val * pos.volume_lots, balance_digits)
        commission = round(
            self.cost_model.commission_per_lot_round_turn_usd * pos.volume_lots, balance_digits
        )
        exit_slip_cost = (
            round(self.cost_model.slippage_pips * pip_val * pos.volume_lots, balance_digits)
            if close_reason == "stop_loss"
            else 0.0
        )
        net_pnl = round(gross_pnl - commission, balance_digits)
        r_mult = round(net_pnl / pos.risk_usd, 3) if pos.risk_usd > 0 else 0.0

        return ClosedTrade(
            client_order_id=pos.client_order_id,
            symbol=pos.symbol,
            side=pos.side,
            strategy_id=strategy.strategy_id,
            strategy_version=strategy.version,
            volume_lots=pos.volume_lots,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            stop_loss=pos.stop_loss,
            take_profit=pos.take_profit,
            opened_at=pos.opened_at,
            closed_at=closed_at,
            close_reason=close_reason,
            gross_pnl_usd=gross_pnl,
            spread_cost_usd=pos.entry_spread_cost_usd,
            commission_usd=commission,
            slippage_cost_usd=round(pos.entry_slippage_cost_usd + exit_slip_cost, 2),
            net_pnl_usd=net_pnl,
            slippage_pips=pos.entry_slippage_pips,
            r_multiple=r_mult,
        )
