"""Optional Adaptive Learner: Tracks per-market strategy performance, tunes weights & auto-benches laggards.

Strictly isolated by trading environment (`demo` vs `live`) so Demo learning never contaminates Live stats.
Bounded weights (0.40x–1.35x) prevent overfitting or uncontrolled risk amplification.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from shared.constants.markets import TradingEnvironment
from shared.utilities.time_utils import utc_now


class StrategyMarketPerformance(BaseModel):
    symbol: str
    strategy_id: str
    environment: str = TradingEnvironment.DEMO.value
    trades: int = 0
    wins: int = 0
    losses: int = 0
    consecutive_losses: int = 0
    cumulative_r: float = 0.0
    net_pnl_usd: float = 0.0
    weight_multiplier: float = 1.0
    benched: bool = False
    bench_reason: str | None = None
    updated_at: datetime = Field(default_factory=utc_now)

    @property
    def win_rate_pct(self) -> float:
        return round((self.wins / self.trades) * 100.0, 1) if self.trades > 0 else 0.0

    @property
    def avg_r(self) -> float:
        return round(self.cumulative_r / self.trades, 3) if self.trades > 0 else 0.0


class AdaptiveLearnerConfig(BaseModel):
    enabled: bool = False
    min_trades_before_adjust: int = Field(default=3, ge=2, le=30)
    bench_consecutive_losses: int = Field(default=3, ge=2, le=10)
    bench_negative_expectancy_r: float = Field(default=-0.25, ge=-2.0, le=0.0)
    min_weight_multiplier: float = Field(default=0.40, ge=0.10, le=1.0)
    max_weight_multiplier: float = Field(default=1.35, ge=1.0, le=2.0)


class AdaptiveStrategyLearner:
    """Opt-in per-market adaptive weighting & strategy benching engine (Demo/Live isolated)."""

    def __init__(self, config: AdaptiveLearnerConfig | None = None) -> None:
        self.config = config or AdaptiveLearnerConfig()
        # Keyed by (environment, symbol, strategy_id) for strict Demo vs Live isolation
        self._records: dict[tuple[str, str, str], StrategyMarketPerformance] = {}

    def set_enabled(self, enabled: bool) -> AdaptiveLearnerConfig:
        self.config.enabled = bool(enabled)
        return self.config

    def record_trade_outcome(
        self,
        *,
        symbol: str,
        strategy_id: str,
        r_multiple: float,
        net_pnl_usd: float,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
    ) -> StrategyMarketPerformance:
        sym = symbol.upper().replace("/", "")
        env = environment.value
        key = (env, sym, strategy_id)
        rec = self._records.get(key)
        if rec is None:
            rec = StrategyMarketPerformance(symbol=sym, strategy_id=strategy_id, environment=env)
            self._records[key] = rec

        rec.trades += 1
        rec.cumulative_r = round(rec.cumulative_r + float(r_multiple), 4)
        rec.net_pnl_usd = round(rec.net_pnl_usd + float(net_pnl_usd), 2)
        if net_pnl_usd > 0 or r_multiple > 0:
            rec.wins += 1
            rec.consecutive_losses = 0
        else:
            rec.losses += 1
            rec.consecutive_losses += 1

        # Recompute bounded weight multiplier & benching status
        if rec.consecutive_losses >= self.config.bench_consecutive_losses:
            rec.benched = True
            rec.weight_multiplier = 0.0
            rec.bench_reason = f"Auto-benched on {sym} after {rec.consecutive_losses} consecutive losses."
        elif (
            rec.trades >= max(5, self.config.min_trades_before_adjust)
            and rec.avg_r <= self.config.bench_negative_expectancy_r
        ):
            rec.benched = True
            rec.weight_multiplier = 0.0
            rec.bench_reason = (
                f"Auto-benched on {sym} due to negative expectancy "
                f"({rec.avg_r:+.2f}R across {rec.trades} trades)."
            )
        elif rec.trades >= self.config.min_trades_before_adjust:
            # Smooth bounded performance multiplier based on avg_r
            raw_mult = 1.0 + (rec.avg_r * 0.25)
            rec.weight_multiplier = round(
                max(self.config.min_weight_multiplier, min(self.config.max_weight_multiplier, raw_mult)),
                3,
            )
            rec.benched = False
            rec.bench_reason = None
        else:
            rec.weight_multiplier = 1.0
            rec.benched = False
            rec.bench_reason = None

        rec.updated_at = utc_now()
        return rec

    def get_multiplier(
        self,
        symbol: str,
        strategy_id: str,
        *,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
    ) -> tuple[float, bool, str | None]:
        """Return (weight_multiplier, is_benched, bench_reason). Returns (1.0, False, None) when disabled."""
        if not self.config.enabled:
            return 1.0, False, None
        rec = self._records.get((environment.value, symbol.upper().replace("/", ""), strategy_id))
        if rec is None:
            return 1.0, False, None
        return (0.0 if rec.benched else rec.weight_multiplier), rec.benched, rec.bench_reason

    def unbench(
        self,
        symbol: str,
        strategy_id: str,
        *,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
    ) -> bool:
        key = (environment.value, symbol.upper().replace("/", ""), strategy_id)
        rec = self._records.get(key)
        if rec is None:
            return False
        rec.benched = False
        rec.consecutive_losses = 0
        rec.bench_reason = None
        rec.weight_multiplier = 0.75  # Gradual probation weight on unbench
        rec.updated_at = utc_now()
        return True

    def list_performance(
        self,
        *,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
        symbol: str | None = None,
    ) -> list[dict[str, Any]]:
        sym_filter = symbol.upper().replace("/", "") if symbol else None
        out = []
        for (env, sym, _), rec in self._records.items():
            if env != environment.value:
                continue
            if sym_filter and sym != sym_filter:
                continue
            d = rec.model_dump(mode="json")
            d["win_rate_pct"] = rec.win_rate_pct
            d["avg_r"] = rec.avg_r
            out.append(d)
        out.sort(key=lambda r: (r["benched"], -r["weight_multiplier"], r["symbol"]))
        return out

    def export_state(self) -> dict[str, Any]:
        return {
            "config": self.config.model_dump(mode="json"),
            "records": [r.model_dump(mode="json") for r in self._records.values()],
        }

    def import_state(self, state: dict[str, Any]) -> None:
        if not state:
            return
        if "config" in state:
            self.config = AdaptiveLearnerConfig.model_validate(state["config"])
        self._records = {}
        for raw in state.get("records") or []:
            rec = StrategyMarketPerformance.model_validate(raw)
            self._records[(rec.environment, rec.symbol, rec.strategy_id)] = rec
