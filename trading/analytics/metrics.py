"""Quantitative performance analytics, statistical significance, risk-adjusted ratios & attribution."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

import numpy as np
from pydantic import BaseModel, Field
from scipy import stats

from shared.models.trading import ClosedTrade

_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MIN_STATISTICAL_SAMPLE = 30
_PROFIT_FACTOR_NO_LOSS_CAP = 99.999


class PerformanceSummary(BaseModel):
    """Comprehensive transparent trading performance metrics with statistical rigor (Foundation 1 & 9)."""

    initial_capital_usd: float
    ending_equity_usd: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    breakeven_trades: int
    win_rate_pct: float
    gross_profit_usd: float
    gross_loss_usd: float
    net_pnl_usd: float
    total_return_pct: float
    annualized_return_pct: float = 0.0
    total_spread_cost_usd: float
    total_commission_usd: float
    total_slippage_cost_usd: float
    total_swap_cost_usd: float = 0.0
    total_cost_drag_usd: float
    profit_factor: float
    profit_factor_censored: bool = False
    expected_value_usd: float
    average_win_usd: float
    average_loss_usd: float
    payoff_ratio: float
    average_r_multiple: float
    max_drawdown_usd: float
    max_drawdown_pct: float
    recovery_factor: float = 0.0
    max_consecutive_wins: int
    max_consecutive_losses: int
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    # Statistical significance & overfitting awareness (Foundation 1)
    t_statistic: float = 0.0
    p_value: float = 1.0
    statistically_significant_95: bool = False
    expectancy_ci_95_low_usd: float = 0.0
    expectancy_ci_95_high_usd: float = 0.0
    win_rate_ci_95_low_pct: float = 0.0
    win_rate_ci_95_high_pct: float = 0.0
    probabilistic_sharpe_ratio: float = 0.0
    deflated_sharpe_ratio: float = 0.0
    sample_size_sufficient: bool = False
    sample_size_warning: str | None = None
    # Provenance, benchmark & attribution (Foundation 9)
    execution_source: str = "mixed"
    benchmark_return_pct: float | None = None
    excess_return_pct: float | None = None
    pnl_by_weekday_usd: dict[str, float] = Field(default_factory=dict)
    strategy_attribution: dict[str, dict[str, Any]] = Field(default_factory=dict)
    instrument_attribution: dict[str, dict[str, Any]] = Field(default_factory=dict)


def _wilson_ci(successes: int, total: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """Wilson score 95% confidence interval for binomial win rate."""
    if total <= 0:
        return 0.0, 0.0
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return round(max(0.0, center - half) * 100.0, 2), round(min(1.0, center + half) * 100.0, 2)


def _probabilistic_and_deflated_sharpe(
    returns: np.ndarray,
    *,
    num_trials: int = 1,
) -> tuple[float, float]:
    """Compute Bailey & Lopez de Prado Probabilistic Sharpe Ratio (PSR) & Deflated Sharpe Ratio (DSR)."""
    n = len(returns)
    if n < 5:
        return 0.0, 0.0
    std = float(np.std(returns, ddof=1))
    if std <= 1e-12:
        return 0.0, 0.0
    sr_obs = float(np.mean(returns)) / std
    skew = float(stats.skew(returns, bias=False)) if n >= 3 else 0.0
    kurt = float(stats.kurtosis(returns, fisher=False, bias=False)) if n >= 4 else 3.0
    if not math.isfinite(skew):
        skew = 0.0
    if not math.isfinite(kurt):
        kurt = 3.0

    var_term = max(1e-9, 1.0 - skew * sr_obs + ((kurt - 1.0) / 4.0) * (sr_obs**2))
    sr_se = math.sqrt(var_term / max(1, n - 1))
    psr = float(stats.norm.cdf(sr_obs / sr_se)) if sr_se > 0 else 0.0

    trials = max(1, int(num_trials))
    if trials == 1:
        dsr = psr
    else:
        euler_gamma = 0.5772156649015329
        z1 = float(stats.norm.ppf(1.0 - 1.0 / trials))
        z2 = float(stats.norm.ppf(1.0 - 1.0 / (trials * math.e)))
        sr_benchmark = sr_se * ((1.0 - euler_gamma) * z1 + euler_gamma * z2)
        dsr = float(stats.norm.cdf((sr_obs - sr_benchmark) / sr_se)) if sr_se > 0 else 0.0
    return round(max(0.0, min(1.0, psr)), 4), round(max(0.0, min(1.0, dsr)), 4)


class AnalyticsEngine:
    """Computes institutional performance metrics, statistical significance, and structured journals."""

    def compute_summary(
        self,
        trades: list[ClosedTrade],
        *,
        initial_capital_usd: float = 10_000.0,
        equity_curve: list[float] | None = None,
        benchmark_return_pct: float | None = None,
        num_trials: int = 1,
        execution_source: str | None = None,
    ) -> PerformanceSummary:
        if initial_capital_usd <= 0:
            raise ValueError("initial_capital_usd must be positive")

        pnl_by_weekday = {day: 0.0 for day in _WEEKDAYS}
        if not trades:
            return PerformanceSummary(
                initial_capital_usd=round(initial_capital_usd, 2),
                ending_equity_usd=round(initial_capital_usd, 2),
                total_trades=0,
                winning_trades=0,
                losing_trades=0,
                breakeven_trades=0,
                win_rate_pct=0.0,
                gross_profit_usd=0.0,
                gross_loss_usd=0.0,
                net_pnl_usd=0.0,
                total_return_pct=0.0,
                annualized_return_pct=0.0,
                total_spread_cost_usd=0.0,
                total_commission_usd=0.0,
                total_slippage_cost_usd=0.0,
                total_swap_cost_usd=0.0,
                total_cost_drag_usd=0.0,
                profit_factor=0.0,
                profit_factor_censored=False,
                expected_value_usd=0.0,
                average_win_usd=0.0,
                average_loss_usd=0.0,
                payoff_ratio=0.0,
                average_r_multiple=0.0,
                max_drawdown_usd=0.0,
                max_drawdown_pct=0.0,
                recovery_factor=0.0,
                max_consecutive_wins=0,
                max_consecutive_losses=0,
                sharpe_ratio=0.0,
                sortino_ratio=0.0,
                calmar_ratio=0.0,
                sample_size_sufficient=False,
                sample_size_warning="0 completed trades — insufficient sample for statistical evaluation.",
                execution_source=execution_source or "none",
                benchmark_return_pct=benchmark_return_pct,
                excess_return_pct=(
                    round(-benchmark_return_pct, 2) if benchmark_return_pct is not None else None
                ),
                pnl_by_weekday_usd=pnl_by_weekday,
            )

        ordered = sorted(trades, key=lambda t: (t.closed_at, t.opened_at))
        net_pnls = [t.net_pnl_usd for t in ordered]
        wins = [p for p in net_pnls if p > 0]
        losses = [p for p in net_pnls if p < 0]
        breakevens = [p for p in net_pnls if p == 0]

        gross_profit = sum(wins)
        gross_loss = abs(sum(losses))
        net_pnl = sum(net_pnls)
        ending_equity = initial_capital_usd + net_pnl
        total_return_pct = (net_pnl / initial_capital_usd) * 100.0

        total_spread = sum(t.spread_cost_usd for t in ordered)
        total_comm = sum(t.commission_usd for t in ordered)
        total_slip = sum(t.slippage_cost_usd for t in ordered)
        total_swap = sum(t.swap_cost_usd for t in ordered)
        total_costs = total_spread + total_comm + total_slip + abs(total_swap)

        n_trades = len(ordered)
        win_rate = (len(wins) / n_trades) * 100.0
        pf_censored = False
        if gross_loss > 0:
            profit_factor = round(gross_profit / gross_loss, 3)
        elif gross_profit > 0:
            # Never return raw USD dollars as a dimensionless ratio
            profit_factor = _PROFIT_FACTOR_NO_LOSS_CAP
            pf_censored = True
        else:
            profit_factor = 0.0

        expected_value = net_pnl / n_trades
        avg_win = (gross_profit / len(wins)) if wins else 0.0
        avg_loss = (gross_loss / len(losses)) if losses else 0.0
        payoff_ratio = (avg_win / avg_loss) if avg_loss > 0 else 0.0
        avg_r = float(np.mean([t.r_multiple for t in ordered]))

        # Consecutive streaks
        max_w_streak = max_l_streak = cur_w = cur_l = 0
        for p in net_pnls:
            if p > 0:
                cur_w += 1
                cur_l = 0
                max_w_streak = max(max_w_streak, cur_w)
            elif p < 0:
                cur_l += 1
                cur_w = 0
                max_l_streak = max(max_l_streak, cur_l)
            else:
                cur_w = cur_l = 0

        # Weekday & strategy / instrument attribution
        strat_agg: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"trades": 0, "wins": 0, "net_pnl_usd": 0.0, "r_sum": 0.0, "cost_drag_usd": 0.0}
        )
        inst_agg: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"trades": 0, "wins": 0, "net_pnl_usd": 0.0, "r_sum": 0.0, "cost_drag_usd": 0.0}
        )
        sources: set[str] = set()
        for t in ordered:
            day_label = _WEEKDAYS[t.closed_at.weekday()]
            pnl_by_weekday[day_label] = round(pnl_by_weekday[day_label] + t.net_pnl_usd, 2)
            sources.add(t.execution_source)
            drag = t.spread_cost_usd + t.commission_usd + t.slippage_cost_usd + abs(t.swap_cost_usd)
            for bucket in (strat_agg[t.strategy_id], inst_agg[t.symbol]):
                bucket["trades"] += 1
                bucket["wins"] += 1 if t.net_pnl_usd > 0 else 0
                bucket["net_pnl_usd"] = round(bucket["net_pnl_usd"] + t.net_pnl_usd, 2)
                bucket["r_sum"] += t.r_multiple
                bucket["cost_drag_usd"] = round(bucket["cost_drag_usd"] + drag, 2)

        strategy_attr = {
            sid: {
                "trades": b["trades"],
                "win_rate_pct": round((b["wins"] / b["trades"]) * 100.0, 2),
                "net_pnl_usd": b["net_pnl_usd"],
                "avg_r_multiple": round(b["r_sum"] / b["trades"], 3),
                "cost_drag_usd": b["cost_drag_usd"],
            }
            for sid, b in strat_agg.items()
        }
        instrument_attr = {
            sym: {
                "trades": b["trades"],
                "win_rate_pct": round((b["wins"] / b["trades"]) * 100.0, 2),
                "net_pnl_usd": b["net_pnl_usd"],
                "avg_r_multiple": round(b["r_sum"] / b["trades"], 3),
                "cost_drag_usd": b["cost_drag_usd"],
            }
            for sym, b in inst_agg.items()
        }

        # Equity curve & drawdown
        if equity_curve and len(equity_curve) >= 2:
            curve = np.array(equity_curve, dtype=float)
        else:
            eq = [initial_capital_usd]
            running = initial_capital_usd
            for p in net_pnls:
                running += p
                eq.append(running)
            curve = np.array(eq, dtype=float)

        peaks = np.maximum.accumulate(curve)
        drawdowns_usd = peaks - curve
        max_dd_usd = float(np.max(drawdowns_usd)) if len(drawdowns_usd) else 0.0
        dd_pcts = np.where(peaks > 0, (drawdowns_usd / peaks) * 100.0, 0.0)
        max_dd_pct = float(np.max(dd_pcts)) if len(dd_pcts) else 0.0
        recovery_factor = round(net_pnl / max_dd_usd, 3) if max_dd_usd > 0 else 0.0

        # Trade-return series & observed duration
        trade_returns = []
        running_eq = initial_capital_usd
        for p in net_pnls:
            if running_eq > 0:
                trade_returns.append(p / running_eq)
            running_eq += p

        ret_arr = np.array(trade_returns, dtype=float)
        span_days = max(
            1.0,
            (ordered[-1].closed_at - ordered[0].opened_at).total_seconds() / 86400.0,
        )
        years = max(7.0 / 365.25, span_days / 365.25)

        if ending_equity > 0 and initial_capital_usd > 0:
            growth = ending_equity / initial_capital_usd
            # Cap extreme annualized extrapolation on ultra-short spans (<30 days)
            if span_days >= 30.0:
                cagr_pct = ((growth ** (1.0 / years)) - 1.0) * 100.0
            else:
                cagr_pct = total_return_pct * (365.25 / max(30.0, span_days))
        else:
            cagr_pct = -100.0

        if len(ret_arr) >= 2 and float(np.std(ret_arr, ddof=1)) > 0:
            mean_r = float(np.mean(ret_arr))
            std_r = float(np.std(ret_arr, ddof=1))
            ann_scale = math.sqrt(len(ret_arr) / years)
            sharpe = (mean_r / std_r) * ann_scale
            # Correct Sortino target downside deviation: divide by ALL N observations (MAR = 0)
            downside_sq = np.square(np.minimum(0.0, ret_arr))
            downside_dev = float(np.sqrt(np.mean(downside_sq)))
            sortino = (mean_r / downside_dev) * ann_scale if downside_dev > 1e-12 else sharpe
        else:
            sharpe = 0.0
            sortino = 0.0

        # Annualized Calmar ratio (CAGR / Max Drawdown %)
        calmar = (cagr_pct / max_dd_pct) if max_dd_pct > 0 else 0.0

        # Statistical significance: 1-sample t-test & 95% confidence intervals
        pnl_arr = np.array(net_pnls, dtype=float)
        t_stat = 0.0
        p_val = 1.0
        ci_low = expected_value
        ci_high = expected_value
        if n_trades >= 2:
            pnl_std = float(np.std(pnl_arr, ddof=1))
            if pnl_std > 1e-12:
                se = pnl_std / math.sqrt(n_trades)
                t_stat = expected_value / se
                p_val = float(2.0 * stats.t.sf(abs(t_stat), df=n_trades - 1))
                t_crit = float(stats.t.ppf(0.975, df=n_trades - 1))
                ci_low = expected_value - t_crit * se
                ci_high = expected_value + t_crit * se

        wr_lo, wr_hi = _wilson_ci(len(wins), n_trades)
        psr, dsr = _probabilistic_and_deflated_sharpe(ret_arr, num_trials=num_trials)

        sample_ok = n_trades >= _MIN_STATISTICAL_SAMPLE
        sample_warn = (
            None
            if sample_ok
            else (
                f"Small sample ({n_trades} < {_MIN_STATISTICAL_SAMPLE} trades): "
                "treat ratios and expectancy estimates with caution."
            )
        )
        resolved_source = execution_source or (next(iter(sources)) if len(sources) == 1 else "mixed")
        excess_ret = (
            round(total_return_pct - benchmark_return_pct, 2)
            if benchmark_return_pct is not None
            else None
        )

        return PerformanceSummary(
            initial_capital_usd=round(initial_capital_usd, 2),
            ending_equity_usd=round(ending_equity, 2),
            total_trades=n_trades,
            winning_trades=len(wins),
            losing_trades=len(losses),
            breakeven_trades=len(breakevens),
            win_rate_pct=round(win_rate, 2),
            gross_profit_usd=round(gross_profit, 2),
            gross_loss_usd=round(gross_loss, 2),
            net_pnl_usd=round(net_pnl, 2),
            total_return_pct=round(total_return_pct, 2),
            annualized_return_pct=round(cagr_pct, 2),
            total_spread_cost_usd=round(total_spread, 2),
            total_commission_usd=round(total_comm, 2),
            total_slippage_cost_usd=round(total_slip, 2),
            total_swap_cost_usd=round(total_swap, 2),
            total_cost_drag_usd=round(total_costs, 2),
            profit_factor=round(profit_factor, 3),
            profit_factor_censored=pf_censored,
            expected_value_usd=round(expected_value, 2),
            average_win_usd=round(avg_win, 2),
            average_loss_usd=round(avg_loss, 2),
            payoff_ratio=round(payoff_ratio, 3),
            average_r_multiple=round(avg_r, 3),
            max_drawdown_usd=round(max_dd_usd, 2),
            max_drawdown_pct=round(max_dd_pct, 2),
            recovery_factor=recovery_factor,
            max_consecutive_wins=max_w_streak,
            max_consecutive_losses=max_l_streak,
            sharpe_ratio=round(sharpe, 3),
            sortino_ratio=round(sortino, 3),
            calmar_ratio=round(calmar, 3),
            t_statistic=round(t_stat, 3),
            p_value=round(p_val, 4),
            statistically_significant_95=bool(sample_ok and p_val < 0.05 and expected_value > 0),
            expectancy_ci_95_low_usd=round(ci_low, 2),
            expectancy_ci_95_high_usd=round(ci_high, 2),
            win_rate_ci_95_low_pct=wr_lo,
            win_rate_ci_95_high_pct=wr_hi,
            probabilistic_sharpe_ratio=psr,
            deflated_sharpe_ratio=dsr,
            sample_size_sufficient=sample_ok,
            sample_size_warning=sample_warn,
            execution_source=resolved_source,
            benchmark_return_pct=benchmark_return_pct,
            excess_return_pct=excess_ret,
            pnl_by_weekday_usd=pnl_by_weekday,
            strategy_attribution=strategy_attr,
            instrument_attribution=instrument_attr,
        )

    def build_journal(self, trades: list[ClosedTrade]) -> list[dict[str, Any]]:
        """Serialize closed trades into structured trading journal entries."""
        return [t.model_dump(mode="json") for t in trades]
