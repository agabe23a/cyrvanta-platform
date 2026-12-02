"""Abstract versioned strategy interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from shared.constants.markets import Timeframe
from shared.models.trading import MarketContext, OHLCVBar, TradeSignal


class BaseStrategy(ABC):
    """Base contract for all CYRVANTA trading strategies.

    Strategies are pure analytical decision modules: they emit immutable TradeSignal objects
    and NEVER hold execution adapters or bypass the Risk Engine.
    """

    strategy_id: str
    version: str
    supported_symbols: tuple[str, ...]
    entry_timeframe: Timeframe
    context_timeframe: Timeframe

    def __init__(self, parameters: dict[str, Any] | None = None) -> None:
        self._parameters: dict[str, Any] = self.default_parameters()
        if parameters:
            self._parameters.update(parameters)

    @classmethod
    @abstractmethod
    def default_parameters(cls) -> dict[str, Any]:
        """Return default immutable parameter dictionary for this strategy version."""

    @property
    def parameters(self) -> dict[str, Any]:
        return dict(self._parameters)

    def update_parameters(self, updates: dict[str, Any]) -> None:
        self._parameters.update(updates)

    @abstractmethod
    def evaluate(
        self,
        symbol: str,
        m15_bars: list[OHLCVBar],
        h4_bars: list[OHLCVBar],
        market_context: MarketContext | None = None,
    ) -> TradeSignal | None:
        """Evaluate strictly completed bars and return a TradeSignal or None."""
