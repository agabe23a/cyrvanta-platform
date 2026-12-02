"""Strategy registry and multi-strategy signal coordinator."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from shared.constants.markets import ALL_CANONICAL_FOREX_PAIRS
from shared.models.trading import OHLCVBar, TradeSignal
from trading.strategies.base import BaseStrategy
from trading.strategies.breakout import BreakoutStrategy
from trading.strategies.eurusd_trend_following import EURUSDTrendFollowingStrategy
from trading.strategies.mean_reversion import MeanReversionStrategy


class MultiPairTrendFollowingStrategy(EURUSDTrendFollowingStrategy):
    """Multi-pair extension of the validated M15/H4 Trend Following strategy across all 43 FX pairs."""

    strategy_id = "multi_pair_trend_following"
    version = "2.0.0"
    supported_symbols = ALL_CANONICAL_FOREX_PAIRS


@dataclass
class StrategyRegistration:
    strategy: BaseStrategy
    enabled: bool = True
    description: str = ""
    status: str = "active"  # "active" | "paused" | "planned"
    autonomous_authorized: bool = False


class StrategyRegistry:
    """Central registry of versioned strategies available in CYRVANTA."""

    def __init__(self) -> None:
        self._strategies: dict[str, StrategyRegistration] = {}
        self.register(
            EURUSDTrendFollowingStrategy(),
            enabled=True,
            description="Milestone 1 EUR/USD M15/H4 trend-following strategy.",
            status="active",
        )
        self.register(
            MultiPairTrendFollowingStrategy(),
            enabled=True,
            description="Multi-pair Forex M15/H4 trend-following strategy across Majors, Minors & Exotics.",
            status="active",
        )
        self.register(
            MeanReversionStrategy(),
            enabled=True,
            description="Bollinger Z-score + RSI mean-reversion strategy for ranging FX regimes.",
            status="active",
        )
        self.register(
            BreakoutStrategy(),
            enabled=True,
            description="Donchian volatility-expansion breakout strategy with ATR risk sizing.",
            status="active",
        )

    def register(
        self,
        strategy: BaseStrategy,
        *,
        enabled: bool = True,
        description: str = "",
        status: str = "active",
        autonomous_authorized: bool = False,
    ) -> None:
        self._strategies[strategy.strategy_id] = StrategyRegistration(
            strategy=strategy,
            enabled=enabled,
            description=description,
            status=status,
            autonomous_authorized=autonomous_authorized,
        )

    def get(self, strategy_id: str) -> BaseStrategy:
        if strategy_id not in self._strategies:
            raise KeyError(f"Unknown strategy_id: {strategy_id}")
        return self._strategies[strategy_id].strategy

    def get_registration(self, strategy_id: str) -> StrategyRegistration:
        if strategy_id not in self._strategies:
            raise KeyError(f"Unknown strategy_id: {strategy_id}")
        return self._strategies[strategy_id]

    def set_enabled(self, strategy_id: str, enabled: bool) -> StrategyRegistration:
        reg = self.get_registration(strategy_id)
        reg.enabled = enabled
        reg.status = "active" if enabled else "paused"
        return reg

    def list_all(self) -> list[dict[str, Any]]:
        result = []
        for reg in self._strategies.values():
            s = reg.strategy
            result.append(
                {
                    "strategy_id": s.strategy_id,
                    "version": s.version,
                    "supported_symbols": list(s.supported_symbols),
                    "entry_timeframe": s.entry_timeframe.value,
                    "context_timeframe": s.context_timeframe.value,
                    "enabled": reg.enabled,
                    "status": reg.status,
                    "autonomous_authorized": reg.autonomous_authorized,
                    "description": reg.description,
                    "parameters": s.parameters,
                }
            )
        return result

    def enabled_ids(self) -> set[str]:
        return {sid for sid, reg in self._strategies.items() if reg.enabled}


class StrategyCoordinator:
    """Evaluates active strategies for a symbol and resolves conflicting signals conservatively."""

    def __init__(self, registry: StrategyRegistry) -> None:
        self._registry = registry

    def collect_signals(
        self,
        symbol: str,
        m15_bars: list[OHLCVBar],
        h4_bars: list[OHLCVBar],
        *,
        strategy_ids: list[str] | None = None,
    ) -> list[TradeSignal]:
        signals: list[TradeSignal] = []
        sym = symbol.upper().replace("/", "")
        allowed = set(strategy_ids) if strategy_ids else None
        for sid, reg in self._registry._strategies.items():
            if not reg.enabled:
                continue
            if allowed is not None and sid not in allowed:
                continue
            if sym not in reg.strategy.supported_symbols:
                continue
            sig = reg.strategy.evaluate(sym, m15_bars, h4_bars)
            if sig is not None:
                signals.append(sig)

        # Conservative conflict resolution: conflicting directional signals cancel out
        if len(signals) > 1:
            sides = {s.side for s in signals}
            if len(sides) > 1:
                return []
            signals.sort(key=lambda s: s.confidence, reverse=True)
            return [signals[0]]
        return signals
