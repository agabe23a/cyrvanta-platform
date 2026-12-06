"""Quantitative performance analytics, risk-adjusted ratios, and trading journal engine."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from pydantic import BaseModel, Field

from shared.models.trading import ClosedTrade

_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class PerformanceSummary(BaseModel):
    """Comprehensive transparent trading performance metrics (gross vs net after costs)."""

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
    total_spread_cost_usd: float
    total_commission_usd: float
    total_slippage_cost_usd: float
    total_cost_drag_usd: float
    profit_factor: float
    expected_value_usd: float
    average_win_usd: float
    average_loss_usd: float
    payoff_ratio: float
    average_r_multiple: float
    max_drawdown_usd: float
    max_drawdown_pct: float
    max_consecutive_wins: int
    max_consecutive_losses: int
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    pnl_by_weekday_usd: dict[str, float] = Field(default_factory=dict)


class AnalyticsEngine:
    """Computes institutional performance metrics and structured trading journals."""

    def compute_summary(
        self,
        trades: list[ClosedTrade],
        *,
        initial_capital_usd: float = 10_000.0,
        equity_curve: list[float] | None = None,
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
                total_spread_cost_usd=0.0,
                total_commission_usd=0.0,
                total_slippage_cost_usd=0.0,
                total_cost_drag_usd=0.0,
                profit_factor=0.0,
                expected_value_usd=0.0,
                average_win_usd=0.0,
                average_loss_usd=0.0,
                payoff_ratio=0.0,
                average_r_multiple=0.0,
                max_drawdown_usd=0.0,
                max_drawdown_pct=0.0,
                max_consecutive_wins=0,
                max_consecutive_losses=0,
                sharpe_ratio=0.0,
                sortino_ratio=0.0,
                calmar_ratio=0.0,
                pnl_by_weekday_usd=pnl_by_weekday,
            )

        net_pnls = [t.net_pnl_usd for t in trades]
        wins = [p for p in net_pnls if p > 0]
        losses = [p for p in net_pnls if p < 0]
        breakevens = [p for p in net_pnls if p == 0]

        gross_profit = sum(wins)
        gross_loss = abs(sum(losses))
        net_pnl = sum(net_pnls)
        ending_equity = initial_capital_usd + net_pnl
        total_return_pct = (net_pnl / initial_capital_usd) * 100.0

        total_spread = sum(t.spread_cost_usd for t in trades)
        total_comm = sum(t.commission_usd for t in trades)
        total_slip = sum(t.slippage_cost_usd for t in trades)
        total_costs = total_spread + total_comm + total_slip

        win_rate = (len(wins) / len(trades)) * 100.0
        profit_factor = (
            round(gross_profit / gross_loss, 3)
            if gross_loss > 0
            else (round(gross_profit, 3) if gross_profit > 0 else 0.0)
        )
        expected_value = net_pnl / len(trades)
        avg_win = (gross_profit / len(wins)) if wins else 0.0
        avg_loss = (gross_loss / len(losses)) if losses else 0.0
        payoff_ratio = (avg_win / avg_loss) if avg_loss > 0 else 0.0
        avg_r = float(np.mean([t.r_multiple for t in trades]))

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

        # Weekday aggregation
        for t in trades:
            day_label = _WEEKDAYS[t.closed_at.weekday()]
            pnl_by_weekday[day_label] = round(pnl_by_weekday[day_label] + t.net_pnl_usd, 2)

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

        # Trade-return based Sharpe / Sortino annualized strictly over observed trading duration
        trade_returns = []
        running_eq = initial_capital_usd
        for p in net_pnls:
            if running_eq > 0:
                trade_returns.append(p / running_eq)
            running_eq += p

        ret_arr = np.array(trade_returns, dtype=float)
        if len(ret_arr) >= 2 and float(np.std(ret_arr, ddof=1)) > 0:
            mean_r = float(np.mean(ret_arr))
            std_r = float(np.std(ret_arr, ddof=1))
            span_days = max(
                1.0,
                (trades[-1].closed_at - trades[0].opened_at).total_seconds() / 86400.0,
            )
            years = max(1.0 / 252.0, span_days / 365.25)
            ann_scale = math.sqrt(len(ret_arr) / years)
            sharpe = (mean_r / std_r) * ann_scale
            downside = ret_arr[ret_arr < 0]
            if len(downside) >= 1:
                downside_dev = float(np.sqrt(np.mean(np.square(downside))))
                sortino = (mean_r / downside_dev) * ann_scale if downside_dev > 0 else 0.0
            else:
                sortino = sharpe
        else:
            sharpe = 0.0
            sortino = 0.0

        calmar = (total_return_pct / max_dd_pct) if max_dd_pct > 0 else 0.0

        return PerformanceSummary(
            initial_capital_usd=round(initial_capital_usd, 2),
            ending_equity_usd=round(ending_equity, 2),
            total_trades=len(trades),
            winning_trades=len(wins),
            losing_trades=len(losses),
            breakeven_trades=len(breakevens),
            win_rate_pct=round(win_rate, 2),
            gross_profit_usd=round(gross_profit, 2),
            gross_loss_usd=round(gross_loss, 2),
            net_pnl_usd=round(net_pnl, 2),
            total_return_pct=round(total_return_pct, 2),
            total_spread_cost_usd=round(total_spread, 2),
            total_commission_usd=round(total_comm, 2),
            total_slippage_cost_usd=round(total_slip, 2),
            total_cost_drag_usd=round(total_costs, 2),
            profit_factor=round(profit_factor, 3),
            expected_value_usd=round(expected_value, 2),
            average_win_usd=round(avg_win, 2),
            average_loss_usd=round(avg_loss, 2),
            payoff_ratio=round(payoff_ratio, 3),
            average_r_multiple=round(avg_r, 3),
            max_drawdown_usd=round(max_dd_usd, 2),
            max_drawdown_pct=round(max_dd_pct, 2),
            max_consecutive_wins=max_w_streak,
            max_consecutive_losses=max_l_streak,
            sharpe_ratio=round(sharpe, 3),
            sortino_ratio=round(sortino, 3),
            calmar_ratio=round(calmar, 3),
            pnl_by_weekday_usd=pnl_by_weekday,
        )

    def build_journal(self, trades: list[ClosedTrade]) -> list[dict[str, Any]]:
        """Serialize closed trades into structured trading journal entries."""
        return [t.model_dump(mode="json") for t in trades]
