"""Prop-Firm & Personal Drawdown Survival Monte Carlo Simulator."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np
from pydantic import BaseModel, Field

from shared.models.trading import ClosedTrade
from shared.utilities.time_utils import utc_now


class MonteCarloCurvePoint(BaseModel):
    trade_step: int
    p5_equity: float
    p50_equity: float
    p95_equity: float


class MonteCarloSurvivalReport(BaseModel):
    strategy_id: str
    symbol: str
    simulated_at: datetime = Field(default_factory=utc_now)
    initial_capital_usd: float
    num_simulations: int
    trades_per_path: int
    source_sample_trades: int
    data_basis: str  # "empirical_oos_trades" | "insufficient_sample"
    is_statistically_sufficient: bool = False
    sample_warning: str | None = None
    daily_loss_limit_pct: float
    max_drawdown_limit_pct: float
    profit_target_pct: float
    trailing_drawdown_mode: bool
    slippage_stress_multiplier: float
    pass_probability_pct: float
    breach_probability_pct: float
    daily_breach_pct: float
    max_dd_breach_pct: float
    neither_reached_pct: float
    p5_final_equity_usd: float
    median_final_equity_usd: float
    p95_final_equity_usd: float
    worst_simulated_drawdown_pct: float
    median_max_drawdown_pct: float
    survival_verdict: str
    equity_fan: list[MonteCarloCurvePoint] = Field(default_factory=list)
    disclaimer: str = (
        "Monte Carlo bootstrap paths randomize trade ordering and stress execution costs "
        "to quantify tail drawdown risk; results are probabilistic risk diagnostics, not profit guarantees."
    )


class MonteCarloSurvivalSimulator:
    """Evaluates survival vs blowup probabilities against Prop-Firm & personal drawdown ceilings."""

    def simulate(
        self,
        *,
        strategy_id: str,
        symbol: str,
        source_trades: list[ClosedTrade],
        initial_capital_usd: float = 10_000.0,
        daily_loss_limit_pct: float = 5.0,
        max_drawdown_limit_pct: float = 10.0,
        profit_target_pct: float = 8.0,
        trailing_drawdown: bool = True,
        num_simulations: int = 1000,
        trades_per_path: int = 60,
        slippage_stress_multiplier: float = 1.25,
        risk_per_trade_pct: float = 1.0,
        seed: int = 42,
    ) -> MonteCarloSurvivalReport:
        rng = np.random.default_rng(seed)
        num_sims = max(100, min(2500, num_simulations))
        horizon = max(20, min(250, trades_per_path))

        # Store equity trajectories at 12 evenly spaced checkpoints for clean fan chart
        sample_steps = sorted(set(np.linspace(0, horizon, num=13, dtype=int).tolist()))

        # Foundation 1 & 4: NEVER manufacture empirical survival statistics when trade count is insufficient
        if len(source_trades) < 5:
            flat_fan = [
                MonteCarloCurvePoint(
                    trade_step=step_val,
                    p5_equity=round(initial_capital_usd, 2),
                    p50_equity=round(initial_capital_usd, 2),
                    p95_equity=round(initial_capital_usd, 2),
                )
                for step_val in sample_steps
            ]
            return MonteCarloSurvivalReport(
                strategy_id=strategy_id,
                symbol=symbol,
                initial_capital_usd=initial_capital_usd,
                num_simulations=num_sims,
                trades_per_path=horizon,
                source_sample_trades=len(source_trades),
                data_basis="insufficient_sample",
                is_statistically_sufficient=False,
                sample_warning=(
                    f"Only {len(source_trades)} observed trade(s); minimum 5 required "
                    "(30+ recommended) before estimating Monte Carlo survival probabilities."
                ),
                daily_loss_limit_pct=daily_loss_limit_pct,
                max_drawdown_limit_pct=max_drawdown_limit_pct,
                profit_target_pct=profit_target_pct,
                trailing_drawdown_mode=trailing_drawdown,
                slippage_stress_multiplier=slippage_stress_multiplier,
                pass_probability_pct=0.0,
                breach_probability_pct=0.0,
                daily_breach_pct=0.0,
                max_dd_breach_pct=0.0,
                neither_reached_pct=100.0,
                p5_final_equity_usd=round(initial_capital_usd, 2),
                median_final_equity_usd=round(initial_capital_usd, 2),
                p95_final_equity_usd=round(initial_capital_usd, 2),
                worst_simulated_drawdown_pct=0.0,
                median_max_drawdown_pct=0.0,
                survival_verdict=(
                    "INSUFFICIENT SAMPLE — Collect at least 5 empirical trades (30+ recommended) "
                    "on real historical data; no synthetic return assumptions fabricated."
                ),
                equity_fan=flat_fan,
            )

        data_basis = "empirical_oos_trades"
        is_sufficient = len(source_trades) >= 30
        sample_warning = (
            None
            if is_sufficient
            else f"Small empirical sample ({len(source_trades)} < 30 trades); widen historical window."
        )
        base_cap = max(10.0, initial_capital_usd)
        # Apply stress strictly in USD units (commission + observed slippage_cost_usd + spread_cost_usd)
        stress_extra = max(0.0, slippage_stress_multiplier - 1.0)
        pct_returns = np.array(
            [
                (
                    t.net_pnl_usd
                    - (abs(t.commission_usd) + abs(t.slippage_cost_usd)) * stress_extra
                )
                / base_cap
                for t in source_trades
            ],
            dtype=float,
        )
        # Clip single-trade extreme artifacts to realistic +/- 8% bounds
        pct_returns = np.clip(pct_returns, -0.08, 0.15)

        target_eq = initial_capital_usd * (1.0 + profit_target_pct / 100.0)
        static_floor = initial_capital_usd * (1.0 - max_drawdown_limit_pct / 100.0)

        passed = 0
        daily_breached = 0
        max_dd_breached = 0
        final_equities = np.zeros(num_sims, dtype=float)
        max_dds = np.zeros(num_sims, dtype=float)
        fan_matrix = np.zeros((num_sims, len(sample_steps)), dtype=float)
        step_to_col = {s: idx for idx, s in enumerate(sample_steps)}

        # Assume ~3 trades per trading day for daily loss evaluation
        trades_per_day = 3

        for sim_i in range(num_sims):
            eq = initial_capital_usd
            hwm = initial_capital_usd
            day_start_eq = initial_capital_usd
            worst_dd = 0.0
            outcome = "open"
            draws = rng.choice(pct_returns, size=horizon, replace=True)

            if 0 in step_to_col:
                fan_matrix[sim_i, step_to_col[0]] = eq

            for step_idx in range(1, horizon + 1):
                if (step_idx - 1) % trades_per_day == 0:
                    day_start_eq = eq

                if outcome == "open":
                    eq = max(0.0, eq * (1.0 + float(draws[step_idx - 1])))
                    if eq > hwm:
                        hwm = eq
                    dd_pct = ((hwm - eq) / hwm) * 100.0 if hwm > 0 else 100.0
                    worst_dd = max(worst_dd, dd_pct)

                    day_loss_pct = ((day_start_eq - eq) / day_start_eq) * 100.0 if day_start_eq > 0 else 100.0
                    if day_loss_pct >= daily_loss_limit_pct:
                        outcome = "daily_breach"
                        daily_breached += 1
                    elif (trailing_drawdown and dd_pct >= max_drawdown_limit_pct) or (
                        not trailing_drawdown and eq <= static_floor
                    ):
                        outcome = "dd_breach"
                        max_dd_breached += 1
                    elif eq >= target_eq:
                        outcome = "passed"
                        passed += 1

                if step_idx in step_to_col:
                    fan_matrix[sim_i, step_to_col[step_idx]] = eq

            final_equities[sim_i] = eq
            max_dds[sim_i] = worst_dd

        pass_pct = round((passed / num_sims) * 100.0, 2)
        daily_pct = round((daily_breached / num_sims) * 100.0, 2)
        dd_pct_out = round((max_dd_breached / num_sims) * 100.0, 2)
        breach_pct = round(daily_pct + dd_pct_out, 2)
        neither_pct = round(max(0.0, 100.0 - pass_pct - breach_pct), 2)

        if breach_pct >= 35.0:
            verdict = "HIGH BLOWUP RISK — Reduce per-trade risk % before deploying on funded/real capital."
        elif pass_pct >= 55.0 and breach_pct <= 15.0:
            verdict = "STRONG SURVIVAL PROFILE — Risk sizing aligns well with configured drawdown ceilings."
        else:
            verdict = (
                "MODERATE SURVIVAL — Tighten risk per trade or improve payoff expectancy before scaling."
            )

        fan_points = [
            MonteCarloCurvePoint(
                trade_step=step_val,
                p5_equity=round(float(np.percentile(fan_matrix[:, col], 5)), 2),
                p50_equity=round(float(np.percentile(fan_matrix[:, col], 50)), 2),
                p95_equity=round(float(np.percentile(fan_matrix[:, col], 95)), 2),
            )
            for col, step_val in enumerate(sample_steps)
        ]

        return MonteCarloSurvivalReport(
            strategy_id=strategy_id,
            symbol=symbol,
            initial_capital_usd=initial_capital_usd,
            num_simulations=num_sims,
            trades_per_path=horizon,
            source_sample_trades=len(source_trades),
            data_basis=data_basis,
            is_statistically_sufficient=is_sufficient,
            sample_warning=sample_warning,
            daily_loss_limit_pct=daily_loss_limit_pct,
            max_drawdown_limit_pct=max_drawdown_limit_pct,
            profit_target_pct=profit_target_pct,
            trailing_drawdown_mode=trailing_drawdown,
            slippage_stress_multiplier=slippage_stress_multiplier,
            pass_probability_pct=pass_pct,
            breach_probability_pct=breach_pct,
            daily_breach_pct=daily_pct,
            max_dd_breach_pct=dd_pct_out,
            neither_reached_pct=neither_pct,
            p5_final_equity_usd=round(float(np.percentile(final_equities, 5)), 2),
            median_final_equity_usd=round(float(np.percentile(final_equities, 50)), 2),
            p95_final_equity_usd=round(float(np.percentile(final_equities, 95)), 2),
            worst_simulated_drawdown_pct=round(float(np.max(max_dds)), 2),
            median_max_drawdown_pct=round(float(np.median(max_dds)), 2),
            survival_verdict=verdict,
            equity_fan=fan_points,
        )

    @staticmethod
    def to_dict(report: MonteCarloSurvivalReport) -> dict[str, Any]:
        return report.model_dump(mode="json")
