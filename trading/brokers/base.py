"""Broker-agnostic execution and market-data adapter interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from shared.constants.markets import Timeframe, TradingEnvironment, get_instrument_spec
from shared.models.trading import (
    AccountSnapshot,
    ClosedTrade,
    ExecutionReport,
    OHLCVBar,
    OrderRequest,
    Position,
    Tick,
)


class BrokerAdapter(ABC):
    """Abstract interface isolating broker specifics (MT5, simulated demo, future brokers)."""

    @property
    @abstractmethod
    def broker_name(self) -> str:
        """Human-readable adapter identifier."""

    @property
    @abstractmethod
    def environment(self) -> TradingEnvironment:
        """Broker environment (must be DEMO unless explicitly authorized)."""

    @abstractmethod
    def health_check(self) -> bool:
        """Return True if broker connection is healthy and authenticated."""

    @abstractmethod
    def get_account_snapshot(self, workspace_id: str = "default") -> AccountSnapshot:
        """Fetch current account balance, equity, margin, and exposure summary."""

    @abstractmethod
    def get_latest_tick(self, symbol: str) -> Tick:
        """Fetch current bid/ask tick for a symbol."""

    @abstractmethod
    def get_historical_bars(
        self,
        symbol: str,
        timeframe: Timeframe,
        limit: int = 200,
        end_time: datetime | None = None,
    ) -> list[OHLCVBar]:
        """Fetch completed historical OHLCV bars."""

    @abstractmethod
    def submit_order(self, order: OrderRequest, approved_lots: float) -> ExecutionReport:
        """Submit a risk-approved order to the broker."""

    @abstractmethod
    def find_order_by_client_id(self, client_order_id: str) -> ExecutionReport | None:
        """Query whether a client_order_id already exists on the broker (idempotency check)."""

    @abstractmethod
    def get_open_positions(self, symbol: str | None = None) -> list[Position]:
        """List currently open positions reported by the broker."""

    @abstractmethod
    def close_position(self, position_id: str, reason: str = "manual") -> ExecutionReport:
        """Close an open position at market."""

    @abstractmethod
    def cancel_pending_orders(self) -> int:
        """Cancel all unfilled pending orders and return count cancelled."""

    @property
    def execution_supported(self) -> bool:
        """Whether live/demo order placement is implemented on this adapter (False = probe-only)."""
        return True

    def get_recent_closed_trades(
        self,
        since: datetime | None = None,
        limit: int = 50,
    ) -> list[ClosedTrade]:
        """Return recently closed broker trades (including manual phone/terminal closes)."""
        _ = since, limit
        return []

    def modify_position(
        self,
        position_id: str,
        *,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        trailing_stop: bool | None = None,
    ) -> Position:
        """Modify SL/TP/trailing stop directly on the broker (override in capable adapters)."""
        from shared.utilities.exceptions import ExecutionError

        _ = position_id, stop_loss, take_profit, trailing_stop
        raise ExecutionError(
            f"Broker adapter '{self.broker_name}' does not support live position SL/TP modification.",
            code="MODIFY_NOT_SUPPORTED",
        )

    def get_symbol_trading_terms(self, symbol: str) -> dict[str, Any]:
        """Return dynamic margin, leverage, contract-size, and swap terms for a symbol."""
        sym = symbol.upper().replace("/", "")
        spec = get_instrument_spec(sym)
        return {
            "symbol": sym,
            "contract_size": spec.contract_size,
            "effective_leverage": 30.0,
            "margin_rate": round(1.0 / 30.0, 6),
            "swap_long": spec.swap_long,
            "swap_short": spec.swap_short,
            "triple_swap_day": "Wednesday",
            "source": "catalog_reference",
        }
