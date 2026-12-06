"""Linux-safe MetaTrader 5 HTTP/JSON Bridge Client.

IMPORTANT ARCHITECTURAL REQUIREMENT:
The official Python `MetaTrader5` package requires a Windows MT5 terminal.
This adapter NEVER imports `MetaTrader5` on Linux. Instead, it communicates over an
authenticated HTTP/JSON bridge with `trading/brokers/mt5/windows_mt5_worker.py` running
on an isolated Windows host connected to a DEMO MT5 terminal.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from shared.constants.markets import Timeframe, TradingEnvironment
from shared.models.trading import (
    AccountSnapshot,
    ClosedTrade,
    ExecutionReport,
    OHLCVBar,
    OrderRequest,
    Position,
    Tick,
)
from shared.utilities.exceptions import (
    BrokerConnectionError,
    ExecutionError,
    LiveTradingBlockedError,
)
from trading.brokers.base import BrokerAdapter


class MT5BridgeClient(BrokerAdapter):
    """HTTP client adapter for the isolated Windows MetaTrader 5 execution worker."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout_seconds: float = 10.0,
        demo_only_enforced: bool = True,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._demo_only_enforced = demo_only_enforced
        self._environment = environment
        self._client = httpx.Client(
            base_url=self._base_url,
            timeout=timeout_seconds,
            headers={
                "X-Cyrvanta-Bridge-Key": api_key,
                "X-Cyrvanta-Demo-Only": "true" if demo_only_enforced else "false",
            },
            transport=transport,
        )

    @property
    def broker_name(self) -> str:
        return "mt5_bridge"

    @property
    def environment(self) -> TradingEnvironment:
        return self._environment

    def close(self) -> None:
        self._client.close()

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            resp = self._client.request(method, path, **kwargs)
        except httpx.RequestError as exc:
            raise BrokerConnectionError(
                f"MT5 Windows bridge unreachable at {self._base_url}: {exc}",
                retryable=True,
            ) from exc

        if resp.status_code >= 500:
            raise BrokerConnectionError(
                f"MT5 bridge server error ({resp.status_code}): {resp.text}",
                retryable=True,
            )
        if resp.status_code == 403:
            raise LiveTradingBlockedError(f"MT5 bridge rejected request: {resp.text}")
        if resp.status_code >= 400:
            raise ExecutionError(
                f"MT5 bridge rejected request ({resp.status_code}): {resp.text}",
                code="MT5_BRIDGE_ERROR",
            )
        return resp.json()

    def health_check(self) -> bool:
        try:
            data = self._request("GET", "/health")
            if self._demo_only_enforced and not data.get("is_demo_account", False):
                return False
            return bool(data.get("terminal_connected", False))
        except Exception:
            return False

    def get_account_snapshot(self, workspace_id: str = "default") -> AccountSnapshot:
        data = self._request("GET", "/account")
        if self._demo_only_enforced and data.get("environment") != TradingEnvironment.DEMO.value:
            raise LiveTradingBlockedError("MT5 bridge reported non-demo account; access blocked.")
        data["workspace_id"] = workspace_id
        return AccountSnapshot.model_validate(data)

    def get_latest_tick(self, symbol: str) -> Tick:
        sym = symbol.upper().replace("/", "")
        data = self._request("GET", f"/ticks/{sym}")
        return Tick.model_validate(data)

    def get_historical_bars(
        self,
        symbol: str,
        timeframe: Timeframe,
        limit: int = 200,
        end_time: datetime | None = None,
    ) -> list[OHLCVBar]:
        sym = symbol.upper().replace("/", "")
        params: dict[str, Any] = {"timeframe": timeframe.value, "limit": limit}
        if end_time is not None:
            params["end_time"] = end_time.isoformat()
        data = self._request("GET", f"/bars/{sym}", params=params)
        return [OHLCVBar.model_validate(item) for item in data.get("bars", [])]

    def submit_order(self, order: OrderRequest, approved_lots: float) -> ExecutionReport:
        if self._demo_only_enforced and order.environment != TradingEnvironment.DEMO:
            raise LiveTradingBlockedError()
        payload = order.model_dump(mode="json")
        payload["approved_lots"] = approved_lots
        data = self._request("POST", "/orders", json=payload)
        return ExecutionReport.model_validate(data)

    def find_order_by_client_id(self, client_order_id: str) -> ExecutionReport | None:
        try:
            data = self._request("GET", f"/orders/{client_order_id}")
        except ExecutionError:
            return None
        if not data or not data.get("found", True):
            return None
        return ExecutionReport.model_validate(data["report"] if "report" in data else data)

    def get_open_positions(self, symbol: str | None = None) -> list[Position]:
        params = {"symbol": symbol.upper().replace("/", "")} if symbol else {}
        data = self._request("GET", "/positions", params=params)
        return [Position.model_validate(item) for item in data.get("positions", [])]

    def close_position(self, position_id: str, reason: str = "manual") -> ExecutionReport:
        data = self._request("POST", f"/positions/{position_id}/close", json={"reason": reason})
        return ExecutionReport.model_validate(data)

    def cancel_pending_orders(self) -> int:
        data = self._request("POST", "/orders/cancel-all")
        return int(data.get("cancelled_count", 0))

    def get_recent_closed_trades(
        self,
        since: datetime | None = None,
        limit: int = 50,
    ) -> list[ClosedTrade]:
        params: dict[str, Any] = {"limit": limit}
        if since is not None:
            params["since"] = since.isoformat()
        try:
            data = self._request("GET", "/history/deals", params=params)
        except Exception:
            return []
        return [ClosedTrade.model_validate(item) for item in data.get("closed_trades", [])]

    def get_symbol_trading_terms(self, symbol: str) -> dict[str, Any]:
        sym = symbol.upper().replace("/", "")
        try:
            return self._request("GET", f"/symbol-terms/{sym}")
        except Exception:
            return super().get_symbol_trading_terms(sym)
