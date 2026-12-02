"""Market Simulation Laboratory — causal historical replay, parameter scenarios & stress testing."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from shared.models.trading import BacktestCostModel, OHLCVBar
from shared.utilities.time_utils import utc_now
from trading.analytics.metrics import PerformanceSummary
from trading.backtesting.engine import BacktestEngine
from trading.risk_engine.limits import RiskLimits
from trading.strategies.base import BaseStrategy


class ReplayTimelineFrame(BaseModel):
    """Single causal historical replay frame (strictly uses no future candle data)."""

    frame_index: int
    timestamp: datetime
    close_price: float
    equity_usd: float
    event_type: str  # "trade_open" | "trade_close" | "equity_checkpoint"
    details: dict[str, Any] = Field(default_factory=dict)


class SimulationScenarioResult(BaseModel):
    scenario_name: str
    description: str
    parameters: dict[str, Any]
    summary: PerformanceSummary


class SimulationLabReport(BaseModel):
    symbol: str
    strategy_id: str
    strategy_version: str
    initial_capital_usd: float
    baseline_summary: PerformanceSummary
    scenarios: list[SimulationScenarioResult]
    replay_timeline: list[ReplayTimelineFrame]
    look_ahead_protection: str = (
        "Strictly causal bar-by-bar replay: signals use only completed bars <= t, "
        "fills execute on next bar open + spread/slippage, and SL hits precede TP on intrabar ties."
    )
    generated_at: datetime = Field(default_factory=utc_now)


class MarketSimulationLab:
    """Runs causal historical trade replay, alternative sizing/SL/cost matrices, and market shocks."""

    @staticmethod
    def _apply_volatility_shock(bars: list[OHLCVBar], *, shock_multiplier: float = 2.2) -> list[OHLCVBar]:
        """Inject a hypothetical mid-period volatility & spread shock to stress-test capital safety."""
        if len(bars) < 100:
            return list(bars)
        start = len(bars) // 2
        end = min(len(bars), start + 120)
        stressed: list[OHLCVBar] = []
        for idx, b in enumerate(bars):
            if start <= idx < end:
                mid = (b.high + b.low) / 2.0
                half_range = ((b.high - b.low) / 2.0) * shock_multiplier
                new_high = round(max(b.open, b.close, mid + half_range), 5)
                new_low = round(max(0.0001, min(b.open, b.close, mid - half_range)), 5)
                stressed.append(
                    OHLCVBar(
                        symbol=b.symbol,
                        timeframe=b.timeframe,
                        timestamp=b.timestamp,
                        open=b.open,
                        high=new_high,
                        low=new_low,
                        close=b.close,
                        volume=b.volume,
                        spread_pips=round(b.spread_pips * 2.0, 2),
                    )
                )
            else:
                stressed.append(b)
        return stressed

    def run_experiment(
        self,
        strategy: BaseStrategy,
        m15_bars: list[OHLCVBar],
        *,
        symbol: str = "EURUSD",
        initial_capital_usd: float = 10_000.0,
        base_risk_pct: float = 1.0,
        base_cost_model: BacktestCostModel | None = None,
    ) -> SimulationLabReport:
        cost_base = base_cost_model or BacktestCostModel()
        base_limits = RiskLimits(max_per_trade_pct=base_risk_pct)

        base_engine = BacktestEngine(
            initial_capital_usd=initial_capital_usd,
            cost_model=cost_base,
            risk_limits=base_limits,
        )
        baseline = base_engine.run(strategy, m15_bars, symbol=symbol)

        scenarios: list[SimulationScenarioResult] = [
            SimulationScenarioResult(
                scenario_name="baseline",
                description="Baseline risk, SL, and realistic transaction costs.",
                parameters={"risk_pct": base_risk_pct, "spread_pips": cost_base.spread_pips},
                summary=baseline.summary,
            )
        ]

        # Scenario 2: Conservative Half-Risk Position Sizing
        half_risk = max(0.25, round(base_risk_pct * 0.5, 2))
        s_half = BacktestEngine(
            initial_capital_usd=initial_capital_usd,
            cost_model=cost_base,
            risk_limits=RiskLimits(max_per_trade_pct=half_risk),
        ).run(strategy, m15_bars, symbol=symbol)
        scenarios.append(
            SimulationScenarioResult(
                scenario_name="conservative_sizing",
                description=f"Half per-trade risk ({half_risk}% equity per trade).",
                parameters={"risk_pct": half_risk},
                summary=s_half.summary,
            )
        )

        # Scenario 3: Stressed Execution Costs (2x spread & 2.5x slippage)
        stressed_costs = BacktestCostModel(
            spread_pips=round(cost_base.spread_pips * 2.0, 2),
            commission_per_lot_round_turn_usd=round(cost_base.commission_per_lot_round_turn_usd * 1.5, 2),
            slippage_pips=round(max(0.5, cost_base.slippage_pips * 2.5), 2),
            use_bar_spread_when_available=False,
        )
        s_costs = BacktestEngine(
            initial_capital_usd=initial_capital_usd,
            cost_model=stressed_costs,
            risk_limits=base_limits,
        ).run(strategy, m15_bars, symbol=symbol)
        scenarios.append(
            SimulationScenarioResult(
                scenario_name="stressed_transaction_costs",
                description="2x widened spreads, 1.5x commissions, and 2.5x adverse slippage.",
                parameters=stressed_costs.model_dump(),
                summary=s_costs.summary,
            )
        )

        # Scenario 4: Synthetic Volatility & Spread Shock Stress Test
        shocked_bars = self._apply_volatility_shock(m15_bars, shock_multiplier=2.2)
        s_shock = BacktestEngine(
            initial_capital_usd=initial_capital_usd,
            cost_model=cost_base,
            risk_limits=base_limits,
        ).run(strategy, shocked_bars, symbol=symbol)
        scenarios.append(
            SimulationScenarioResult(
                scenario_name="volatility_shock_stress",
                description="Hypothetical 2.2x intraday range & 2x spread shock over 120 M15 bars.",
                parameters={"shock_multiplier": 2.2, "shock_bars": 120},
                summary=s_shock.summary,
            )
        )

        # Build visual replay timeline from baseline trades & sampled equity checkpoints
        frames: list[ReplayTimelineFrame] = []
        running_eq = initial_capital_usd
        frame_idx = 0
        for trade in baseline.trades:
            frames.append(
                ReplayTimelineFrame(
                    frame_index=frame_idx,
                    timestamp=trade.opened_at,
                    close_price=trade.entry_price,
                    equity_usd=round(running_eq, 2),
                    event_type="trade_open",
                    details={
                        "trade_id": trade.trade_id,
                        "side": trade.side.value,
                        "volume_lots": trade.volume_lots,
                        "stop_loss": trade.stop_loss,
                        "take_profit": trade.take_profit,
                    },
                )
            )
            frame_idx += 1
            running_eq = round(running_eq + trade.net_pnl_usd, 2)
            frames.append(
                ReplayTimelineFrame(
                    frame_index=frame_idx,
                    timestamp=trade.closed_at,
                    close_price=trade.exit_price,
                    equity_usd=running_eq,
                    event_type="trade_close",
                    details={
                        "trade_id": trade.trade_id,
                        "close_reason": trade.close_reason,
                        "net_pnl_usd": trade.net_pnl_usd,
                        "r_multiple": trade.r_multiple,
                    },
                )
            )
            frame_idx += 1

        return SimulationLabReport(
            symbol=symbol.upper().replace("/", ""),
            strategy_id=strategy.strategy_id,
            strategy_version=strategy.version,
            initial_capital_usd=initial_capital_usd,
            baseline_summary=baseline.summary,
            scenarios=scenarios,
            replay_timeline=frames,
        )
