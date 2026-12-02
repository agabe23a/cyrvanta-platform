"""Abstract market data provider interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

from shared.constants.markets import Timeframe
from shared.models.trading import OHLCVBar, Tick


class MarketDataProvider(ABC):
    """Broker-agnostic contract for historical and live market data retrieval."""

    @abstractmethod
    def get_latest_tick(self, symbol: str) -> Tick:
        """Fetch the latest normalized bid/ask quote for a symbol."""

    @abstractmethod
    def get_bars(
        self,
        symbol: str,
        timeframe: Timeframe,
        limit: int = 200,
        end_time: datetime | None = None,
    ) -> list[OHLCVBar]:
        """Fetch historical completed OHLCV bars ordered chronologically (oldest -> newest)."""
