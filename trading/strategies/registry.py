"""Strategy registry and multi-strategy signal coordinator."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from shared.models.trading import OHLCVBar, TradeSignal
from trading.strategies.base import BaseStrategy
from trading.strategies.eurusd_trend_following import EURUSDTrendFollowingStrategy


@dataclass
class StrategyRegistration:
    strategy: BaseStrategy
    enabled: bool = True
    description: str = ""
    status: str = "active"  # "active" | "paused" | "planned"


class StrategyRegistry:
    """Central registry of versioned strategies available in CYRVANTA."""

    def __init__(self) -> None:
        self._strategies: dict[str, StrategyRegistration] = {}
        self.register(
            EURUSDTrendFollowingStrategy(),
            enabled=True,
            description="Multi-timeframe EUR/USD trend-following strategy (M15 entry, H4 directional bias).",
            status="active",
        )

    def register(
        self,
        strategy: BaseStrategy,
        *,
        enabled: bool = True,
        description: str = "",
        status: str = "active",
    ) -> None:
        self._strategies[strategy.strategy_id] = StrategyRegistration(
            strategy=strategy,
            enabled=enabled,
            description=description,
            status=status,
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
    ) -> list[TradeSignal]:
        signals: list[TradeSignal] = []
        sym = symbol.upper().replace("/", "")
        for reg in self._registry._strategies.values():
            if not reg.enabled:
                continue
            if sym not in reg.strategy.supported_symbols:
                continue
            sig = reg.strategy.evaluate(sym, m15_bars, h4_bars)
            if sig is not None:
                signals.append(sig)

        # Conflict resolution: if multiple strategies disagree on direction for same symbol, drop both
        if len(signals) > 1:
            sides = {s.side for s in signals}
            if len(sides) > 1:
                return []
            signals.sort(key=lambda s: s.confidence, reverse=True)
            return [signals[0]]
        return signals
