"""Strategy Competition Arena — consistent-data, cost-adjusted, risk-weighted strategy comparison."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from shared.models.trading import BacktestCostModel, OHLCVBar
from shared.utilities.time_utils import utc_now
from trading.analytics.metrics import PerformanceSummary
from trading.backtesting.engine import BacktestEngine
from trading.risk_engine.limits import RiskLimits
from trading.strategies.base import BaseStrategy


class ArenaStrategyEntry(BaseModel):
    strategy_id: str
    strategy_version: str
    rank: int
    composite_risk_score: float
    autonomous_ready: bool = False  # Always requires explicit human validation & authorization
    in_sample: PerformanceSummary
    out_of_sample: PerformanceSummary
    config_hash: str
    recommended_allocation_pct: float
    evaluation_notes: list[str] = Field(default_factory=list)


class StrategyCompetitionReport(BaseModel):
    symbol: str
    bars_evaluated: int
    split_ratio: float
    initial_capital_usd: float
    cost_model: BacktestCostModel
    entries: list[ArenaStrategyEntry]
    methodology_note: str = (
        "Strategies are ranked by a composite risk-adjusted out-of-sample score "
        "(Sharpe, Profit Factor, Expectancy, Drawdown penalty, and IS/OOS stability) — "
        "never by raw historical profit alone. Autonomous trading requires separate authorization."
    )
    generated_at: datetime = Field(default_factory=utc_now)


class StrategyCompetitionArena:
    """Runs multiple versioned strategies side-by-side on identical data, costs, and risk rules."""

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

    @staticmethod
    def _score_candidate(is_sum: PerformanceSummary, oos_sum: PerformanceSummary) -> tuple[float, list[str]]:
        notes: list[str] = []
        if oos_sum.total_trades == 0:
            notes.append("Zero out-of-sample trades; insufficient sample for allocation.")
            return -10.0, notes

        # Composite risk-adjusted score emphasizing OOS robustness & drawdown control
        pf_component = min(oos_sum.profit_factor, 3.0) * 20.0
        sharpe_component = max(-2.0, min(oos_sum.sharpe_ratio, 3.0)) * 15.0
        dd_penalty = oos_sum.max_drawdown_pct * 3.5
        stability_penalty = abs(oos_sum.profit_factor - is_sum.profit_factor) * 8.0
        sample_bonus = min(oos_sum.total_trades, 25) * 0.6

        score = round(
            pf_component + sharpe_component + sample_bonus - dd_penalty - stability_penalty,
            2,
        )
        if oos_sum.max_drawdown_pct > 8.0:
            notes.append(f"Elevated OOS drawdown ({oos_sum.max_drawdown_pct:.2f}%).")
        if oos_sum.profit_factor < 1.0:
            notes.append("Negative OOS expectancy after realistic transaction costs.")
        else:
            notes.append(
                f"Positive OOS profit factor ({oos_sum.profit_factor:.2f}) after "
                f"${oos_sum.total_cost_drag_usd:.2f} cost drag."
            )
        return score, notes

    def compete(
        self,
        strategies: list[BaseStrategy],
        m15_bars: list[OHLCVBar],
        *,
        symbol: str = "EURUSD",
        split_ratio: float = 0.70,
    ) -> StrategyCompetitionReport:
        engine = BacktestEngine(
            initial_capital_usd=self.initial_capital_usd,
            cost_model=self.cost_model,
            risk_limits=self.risk_limits,
        )

        raw_entries: list[tuple[float, ArenaStrategyEntry]] = []
        for strat in strategies:
            oos_rep = engine.run_out_of_sample(strat, m15_bars, split_ratio=split_ratio, symbol=symbol)
            score, notes = self._score_candidate(oos_rep.in_sample.summary, oos_rep.out_of_sample.summary)
            raw_entries.append(
                (
                    score,
                    ArenaStrategyEntry(
                        strategy_id=strat.strategy_id,
                        strategy_version=strat.version,
                        rank=0,
                        composite_risk_score=score,
                        autonomous_ready=False,
                        in_sample=oos_rep.in_sample.summary,
                        out_of_sample=oos_rep.out_of_sample.summary,
                        config_hash=oos_rep.config_hash,
                        recommended_allocation_pct=0.0,
                        evaluation_notes=notes,
                    ),
                )
            )

        raw_entries.sort(key=lambda item: item[0], reverse=True)
        positive_scores = [max(0.0, s) for s, _ in raw_entries]
        total_pos = sum(positive_scores)

        ranked: list[ArenaStrategyEntry] = []
        for idx, (score, entry) in enumerate(raw_entries, start=1):
            entry.rank = idx
            if total_pos > 0 and score > 0 and entry.out_of_sample.profit_factor >= 1.0:
                entry.recommended_allocation_pct = round((score / total_pos) * 100.0, 1)
            ranked.append(entry)

        return StrategyCompetitionReport(
            symbol=symbol.upper().replace("/", ""),
            bars_evaluated=len(m15_bars),
            split_ratio=split_ratio,
            initial_capital_usd=self.initial_capital_usd,
            cost_model=self.cost_model,
            entries=ranked,
        )
