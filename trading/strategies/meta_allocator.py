"""Innovative Feature #2: Regime-Adaptive Meta-Allocator across all 6 Core CYRVANTA Strategies."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from shared.models.trading import MarketContext
from shared.utilities.time_utils import utc_now


class StrategyAllocationSlice(BaseModel):
    strategy_id: str
    display_name: str
    category: str
    weight_pct: float
    regime_fit: str  # "optimal" | "neutral" | "throttled"
    rationale: str


class MetaAllocationReport(BaseModel):
    symbol: str
    evaluated_at: datetime = Field(default_factory=utc_now)
    market_regime: str
    volatility_regime: str
    h4_bias: str
    h4_adx: float
    portfolio_risk_multiplier: float
    allocations: list[StrategyAllocationSlice] = Field(default_factory=list)
    governance_note: str = (
        "Meta-Allocator dynamically adjusts strategy risk budgets by market regime; "
        "every resulting trade still requires independent 17-Rule Risk Engine approval."
    )


# Base regime affinity matrix across the 6 core strategy families
_REGIME_WEIGHTS: dict[str, dict[str, tuple[float, str]]] = {
    "trending_bullish": {
        "eurusd_trend_following": (28.0, "optimal"),
        "macd_momentum": (22.0, "optimal"),
        "smc_structure_pullback": (20.0, "optimal"),
        "breakout_strategy": (14.0, "neutral"),
        "ema_scalping": (12.0, "neutral"),
        "mean_reversion": (4.0, "throttled"),
    },
    "trending_bearish": {
        "eurusd_trend_following": (28.0, "optimal"),
        "macd_momentum": (22.0, "optimal"),
        "smc_structure_pullback": (20.0, "optimal"),
        "breakout_strategy": (14.0, "neutral"),
        "ema_scalping": (12.0, "neutral"),
        "mean_reversion": (4.0, "throttled"),
    },
    "ranging": {
        "mean_reversion": (36.0, "optimal"),
        "ema_scalping": (24.0, "optimal"),
        "smc_structure_pullback": (16.0, "neutral"),
        "macd_momentum": (10.0, "neutral"),
        "eurusd_trend_following": (8.0, "throttled"),
        "breakout_strategy": (6.0, "throttled"),
    },
    "high_volatility": {
        "breakout_strategy": (32.0, "optimal"),
        "smc_structure_pullback": (22.0, "optimal"),
        "macd_momentum": (18.0, "neutral"),
        "eurusd_trend_following": (14.0, "neutral"),
        "mean_reversion": (8.0, "throttled"),
        "ema_scalping": (6.0, "throttled"),
    },
    "low_volatility": {
        "mean_reversion": (34.0, "optimal"),
        "ema_scalping": (26.0, "optimal"),
        "smc_structure_pullback": (15.0, "neutral"),
        "eurusd_trend_following": (10.0, "throttled"),
        "macd_momentum": (10.0, "throttled"),
        "breakout_strategy": (5.0, "throttled"),
    },
}

_META_LABELS: dict[str, tuple[str, str]] = {
    "eurusd_trend_following": ("Trend Following (M15/H4)", "trend"),
    "mean_reversion": ("Bollinger + RSI Mean Reversion", "mean_reversion"),
    "breakout_strategy": ("Donchian Volatility Breakout", "breakout"),
    "macd_momentum": ("MACD + EMA50 Momentum", "momentum"),
    "ema_scalping": ("EMA 5/13/34 Ribbon Scalping", "scalping"),
    "smc_structure_pullback": ("Smart-Money Structure (BOS+Fib)", "structure"),
}


class RegimeAdaptiveMetaAllocator:
    """Computes dynamic regime-aware strategy capital weights across all 6 core strategies."""

    def compute(
        self,
        context: MarketContext,
        *,
        enabled_strategy_ids: set[str] | None = None,
        oos_scores: dict[str, float] | None = None,
    ) -> MetaAllocationReport:
        regime_key = context.regime.value
        base_map = _REGIME_WEIGHTS.get(regime_key, _REGIME_WEIGHTS["ranging"])
        enabled = enabled_strategy_ids if enabled_strategy_ids is not None else set(_META_LABELS.keys())

        raw_weights: dict[str, float] = {}
        fit_map: dict[str, str] = {}
        for sid, (base_w, fit) in base_map.items():
            if sid not in enabled:
                raw_weights[sid] = 0.0
                fit_map[sid] = "throttled"
                continue
            adj = base_w
            if oos_scores and sid in oos_scores:
                # Modest +/-25% tilt from out-of-sample risk-adjusted score
                tilt = max(-0.25, min(0.25, oos_scores[sid] / 100.0))
                adj = max(2.0, base_w * (1.0 + tilt))
            raw_weights[sid] = adj
            fit_map[sid] = fit

        total = sum(raw_weights.values())
        slices: list[StrategyAllocationSlice] = []
        for sid, (label, cat) in _META_LABELS.items():
            w = round((raw_weights[sid] / total) * 100.0, 1) if total > 0 else 0.0
            fit = fit_map[sid]
            if sid not in enabled:
                rationale = "Paused by trader in Strategy Registry (0% allocation)."
            elif fit == "optimal":
                rationale = (
                    f"High structural alignment with {regime_key.replace('_', ' ')} "
                    f"(ADX {context.h4_adx:.1f})."
                )
            elif fit == "neutral":
                rationale = f"Secondary allocation during {regime_key.replace('_', ' ')} regime."
            else:
                rationale = (
                    f"Throttled automatically to prevent drawdown during {regime_key.replace('_', ' ')}."
                )
            slices.append(
                StrategyAllocationSlice(
                    strategy_id=sid,
                    display_name=label,
                    category=cat,
                    weight_pct=w,
                    regime_fit=fit,
                    rationale=rationale,
                )
            )
        slices.sort(key=lambda s: s.weight_pct, reverse=True)

        # Reduce overall portfolio risk multiplier during extreme volatility expansion
        risk_mult = (
            0.65
            if context.volatility_regime == "high"
            else (0.85 if context.volatility_regime == "low" else 1.0)
        )
        return MetaAllocationReport(
            symbol=context.symbol,
            market_regime=regime_key,
            volatility_regime=context.volatility_regime,
            h4_bias=context.h4_bias,
            h4_adx=round(context.h4_adx, 1),
            portfolio_risk_multiplier=risk_mult,
            allocations=slices,
        )

    @staticmethod
    def to_dict(report: MetaAllocationReport) -> dict[str, Any]:
        return report.model_dump(mode="json")
