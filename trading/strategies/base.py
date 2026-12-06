"""Abstract versioned strategy interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from shared.constants.markets import AssetClass, ForexCategory, InstrumentSpec, Timeframe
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

    @staticmethod
    def compute_volatility_stop_pips(
        *,
        spec: InstrumentSpec,
        atr_price: float,
        reference_price: float,
        atr_multiplier: float,
        min_sl_pips: float,
        max_sl_pips: float,
        spread_pips: float = 0.0,
        max_sl_pct_of_price: float = 0.03,
    ) -> float:
        """Compute ATR-scaled Stop-Loss distance in pips without choking high-nominal non-FX assets."""
        pip_sz = max(spec.pip_size, 1e-9)
        raw_sl = (atr_price * atr_multiplier) / pip_sz
        if spec.asset_class != AssetClass.FOREX or spec.forex_category == ForexCategory.EXOTIC:
            nominal_cap_pips = (max(reference_price, atr_price) * max_sl_pct_of_price) / pip_sz
            effective_max = max(max_sl_pips, nominal_cap_pips)
        else:
            effective_max = max_sl_pips
        spread_floor = max(min_sl_pips, spread_pips * 1.5 if spread_pips > 0 else 0.0)
        return round(max(spread_floor, min(effective_max, raw_sl)), 2)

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
