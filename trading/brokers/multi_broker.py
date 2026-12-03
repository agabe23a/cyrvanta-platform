"""Competitive Reality #4: Native Linux-Friendly Multi-Broker Demo Adapters (OANDA v20, cTrader, IBKR)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from shared.constants.markets import OrderSide, OrderStatus, Timeframe, TradingEnvironment
from shared.models.trading import (
    AccountSnapshot,
    ExecutionReport,
    OHLCVBar,
    OrderRequest,
    Position,
    Tick,
)
from shared.utilities.exceptions import BrokerConnectionError, ExecutionError
from shared.utilities.time_utils import ensure_utc
from trading.brokers.base import BrokerAdapter


def _to_oanda_instrument(symbol: str) -> str:
    clean = symbol.upper().replace("/", "").replace("_", "")
    return f"{clean[:3]}_{clean[3:6]}" if len(clean) >= 6 else clean


class OandaV20DemoAdapter(BrokerAdapter):
    """Linux-native REST adapter for OANDA v20 fxTrade Practice (DEMO locked by default)."""

    def __init__(
        self,
        *,
        account_id: str,
        access_token: str,
        base_url: str = "https://api-fxpractice.oanda.com/v3",
        demo_only_enforced: bool = True,
        timeout_seconds: float = 8.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if demo_only_enforced and "fxpractice" not in base_url and "127.0.0.1" not in base_url:
            raise BrokerConnectionError(
                "OANDA live endpoint rejected while demo_only_enforced=True. Use api-fxpractice.oanda.com."
            )
        self._account_id = account_id.strip()
        self._base_url = base_url.rstrip("/")
        self._demo_only = demo_only_enforced
        self._client = httpx.Client(
            timeout=timeout_seconds,
            headers={"Authorization": f"Bearer {access_token.strip()}"},
            transport=transport,
        )

    @property
    def broker_name(self) -> str:
        return "oanda_demo"

    @property
    def environment(self) -> TradingEnvironment:
        return TradingEnvironment.DEMO

    def health_check(self) -> bool:
        if not self._account_id:
            return False
        try:
            resp = self._client.get(f"{self._base_url}/accounts/{self._account_id}/summary")
            return resp.status_code == 200
        except Exception:
            return False

    def get_account_snapshot(self, workspace_id: str = "default") -> AccountSnapshot:
        resp = self._client.get(f"{self._base_url}/accounts/{self._account_id}/summary")
        if resp.status_code != 200:
            raise BrokerConnectionError(f"OANDA summary failed ({resp.status_code}).")
        acct = resp.json().get("account") or {}
        bal = float(acct.get("balance", 0.0))
        nav = float(acct.get("NAV", bal))
        margin_used = float(acct.get("marginUsed", 0.0))
        margin_avail = float(acct.get("marginAvailable", nav))
        unrealized = float(acct.get("unrealizedPL", 0.0))
        return AccountSnapshot(
            workspace_id=workspace_id,
            environment=TradingEnvironment.DEMO,
            balance_usd=bal,
            equity_usd=nav,
            margin_used_usd=margin_used,
            free_margin_usd=margin_avail,
            start_of_day_equity_usd=bal,
            high_water_mark_equity_usd=max(bal, nav),
            daily_unrealized_pnl_usd=unrealized,
            open_positions_count=int(acct.get("openPositionCount", 0)),
        )

    def get_latest_tick(self, symbol: str) -> Tick:
        inst = _to_oanda_instrument(symbol)
        resp = self._client.get(
            f"{self._base_url}/accounts/{self._account_id}/pricing",
            params={"instruments": inst},
        )
        if resp.status_code != 200:
            raise BrokerConnectionError(f"OANDA pricing failed ({resp.status_code}).")
        prices = resp.json().get("prices") or []
        if not prices:
            raise BrokerConnectionError(f"OANDA returned no pricing for {inst}.")
        p = prices[0]
        bid = float((p.get("bids") or [{}])[0].get("price", 0.0))
        ask = float((p.get("asks") or [{}])[0].get("price", 0.0))
        ts = ensure_utc(datetime.fromisoformat(str(p.get("time")).replace("Z", "+00:00")))
        return Tick(symbol=symbol.upper().replace("/", ""), bid=bid, ask=ask, timestamp=ts)

    def get_historical_bars(
        self,
        symbol: str,
        timeframe: Timeframe,
        limit: int = 200,
        end_time: datetime | None = None,
    ) -> list[OHLCVBar]:
        inst = _to_oanda_instrument(symbol)
        params: dict[str, Any] = {"granularity": timeframe.value, "count": min(500, limit), "price": "M"}
        if end_time is not None:
            params["to"] = ensure_utc(end_time).isoformat()
        resp = self._client.get(f"{self._base_url}/instruments/{inst}/candles", params=params)
        if resp.status_code != 200:
            raise BrokerConnectionError(f"OANDA candles failed ({resp.status_code}).")
        bars: list[OHLCVBar] = []
        for c in resp.json().get("candles") or []:
            mid = c.get("mid") or {}
            ts = ensure_utc(datetime.fromisoformat(str(c["time"]).replace("Z", "+00:00")))
            bars.append(
                OHLCVBar(
                    symbol=symbol.upper().replace("/", ""),
                    timeframe=timeframe,
                    timestamp=ts,
                    open=float(mid["o"]),
                    high=float(mid["h"]),
                    low=float(mid["l"]),
                    close=float(mid["c"]),
                    volume=float(c.get("volume", 0.0)),
                )
            )
        return bars

    def get_open_positions(self, symbol: str | None = None) -> list[Position]:
        resp = self._client.get(f"{self._base_url}/accounts/{self._account_id}/openTrades")
        if resp.status_code != 200:
            return []
        target_sym = symbol.upper().replace("/", "") if symbol else None
        positions: list[Position] = []
        for tr in resp.json().get("trades") or []:
            sym = str(tr["instrument"]).replace("_", "")
            if target_sym and sym != target_sym:
                continue
            units = float(tr.get("currentUnits", 0.0))
            side = OrderSide.BUY if units >= 0 else OrderSide.SELL
            positions.append(
                Position(
                    position_id=str(tr["id"]),
                    client_order_id=str(tr.get("clientExtensions", {}).get("id", tr["id"])),
                    symbol=sym,
                    side=side,
                    volume_lots=round(abs(units) / 100_000.0, 5),
                    entry_price=float(tr["price"]),
                    current_price=float(tr["price"]),
                    unrealized_pnl_usd=float(tr.get("unrealizedPL", 0.0)),
                    strategy_id="oanda_v20",
                    strategy_version="1.0.0",
                    opened_at=ensure_utc(datetime.fromisoformat(str(tr["openTime"]).replace("Z", "+00:00"))),
                )
            )
        return positions

    def find_order_by_client_id(self, client_order_id: str) -> ExecutionReport | None:
        return None

    def submit_order(self, order: OrderRequest, approved_lots: float) -> ExecutionReport:
        if approved_lots <= 0:
            raise ExecutionError("Order rejected: approved_lots must be positive.")
        if self._demo_only and order.environment != TradingEnvironment.DEMO:
            raise ExecutionError("OANDA live execution blocked while demo_only_enforced=True.")

        units = int(round(approved_lots * 100_000.0))
        if order.side == OrderSide.SELL:
            units = -units
        payload: dict[str, Any] = {
            "order": {
                "units": str(units),
                "instrument": _to_oanda_instrument(order.symbol),
                "timeInForce": "FOK",
                "type": "MARKET",
                "positionFill": "DEFAULT",
                "clientExtensions": {"id": order.client_order_id[:128]},
            }
        }
        if order.stop_loss:
            payload["order"]["stopLossOnFill"] = {"price": str(order.stop_loss)}
        if order.take_profit:
            payload["order"]["takeProfitOnFill"] = {"price": str(order.take_profit)}

        resp = self._client.post(f"{self._base_url}/accounts/{self._account_id}/orders", json=payload)
        if resp.status_code not in (200, 201):
            raise ExecutionError(f"OANDA order rejected ({resp.status_code}): {resp.text[:200]}")
        fill = resp.json().get("orderFillTransaction") or {}
        return ExecutionReport(
            client_order_id=order.client_order_id,
            broker_order_id=str(fill.get("id", "oanda-fill")),
            symbol=order.symbol,
            side=order.side,
            status=OrderStatus.FILLED,
            requested_lots=approved_lots,
            filled_lots=approved_lots,
            requested_price=order.requested_price,
            fill_price=float(fill.get("price", order.requested_price)),
            stop_loss=order.stop_loss,
            take_profit=order.take_profit,
        )

    def close_position(self, position_id: str, reason: str = "manual") -> ExecutionReport:
        resp = self._client.put(f"{self._base_url}/accounts/{self._account_id}/trades/{position_id}/close")
        if resp.status_code != 200:
            raise ExecutionError(f"OANDA close failed ({resp.status_code}).")
        tx = resp.json().get("orderFillTransaction") or {}
        return ExecutionReport(
            client_order_id=f"close-{position_id}",
            broker_order_id=str(tx.get("id", position_id)),
            position_id=position_id,
            symbol=str(tx.get("instrument", "EURUSD")).replace("_", ""),
            side=OrderSide.SELL,
            status=OrderStatus.FILLED,
            requested_lots=0.0,
            filled_lots=0.0,
            requested_price=float(tx.get("price", 0.0)),
            fill_price=float(tx.get("price", 0.0)),
        )

    def cancel_pending_orders(self) -> int:
        return 0


class CTraderOpenApiAdapter(BrokerAdapter):
    """cTrader Open API Demo connector blueprint with honest OAuth/gateway reachability probing."""

    def __init__(
        self,
        *,
        gateway_url: str = "https://demo.ctraderapi.com",
        access_token: str = "",
        timeout_seconds: float = 4.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._gateway_url = gateway_url.rstrip("/")
        self._access_token = access_token.strip()
        self._client = httpx.Client(timeout=timeout_seconds, transport=transport)

    @property
    def broker_name(self) -> str:
        return "ctrader_demo"

    @property
    def environment(self) -> TradingEnvironment:
        return TradingEnvironment.DEMO

    def health_check(self) -> bool:
        if not self._access_token:
            return False
        try:
            resp = self._client.get(
                f"{self._gateway_url}/health",
                headers={"Authorization": f"Bearer {self._access_token}"},
            )
            return resp.status_code == 200
        except Exception:
            return False

    def get_account_snapshot(self, workspace_id: str = "default") -> AccountSnapshot:
        raise BrokerConnectionError("cTrader Open API Protobuf/OAuth bridge not connected.")

    def get_latest_tick(self, symbol: str) -> Tick:
        raise BrokerConnectionError("cTrader Open API feed not connected.")

    def get_historical_bars(
        self,
        symbol: str,
        timeframe: Timeframe,
        limit: int = 200,
        end_time: datetime | None = None,
    ) -> list[OHLCVBar]:
        raise BrokerConnectionError("cTrader Open API historical feed not connected.")

    def find_order_by_client_id(self, client_order_id: str) -> ExecutionReport | None:
        return None

    def get_open_positions(self, symbol: str | None = None) -> list[Position]:
        return []

    def submit_order(self, order: OrderRequest, approved_lots: float) -> ExecutionReport:
        raise ExecutionError("cTrader Open API gateway must be authenticated before submitting orders.")

    def close_position(self, position_id: str, reason: str = "manual") -> ExecutionReport:
        raise ExecutionError("cTrader Open API gateway must be authenticated before closing orders.")

    def cancel_pending_orders(self) -> int:
        return 0


class InteractiveBrokersClientPortalAdapter(BrokerAdapter):
    """Interactive Brokers Client Portal Paper Gateway adapter (localhost:5000 /v1/api)."""

    def __init__(
        self,
        *,
        gateway_url: str = "https://127.0.0.1:5000/v1/api",
        timeout_seconds: float = 4.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._gateway_url = gateway_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout_seconds, verify=False, transport=transport)  # noqa: S501

    @property
    def broker_name(self) -> str:
        return "ibkr_paper"

    @property
    def environment(self) -> TradingEnvironment:
        return TradingEnvironment.DEMO

    def health_check(self) -> bool:
        try:
            resp = self._client.post(f"{self._gateway_url}/iserver/auth/status")
            if resp.status_code != 200:
                return False
            data = resp.json()
            return bool(data.get("authenticated"))
        except Exception:
            return False

    def get_account_snapshot(self, workspace_id: str = "default") -> AccountSnapshot:
        raise BrokerConnectionError("IBKR Client Portal Paper Gateway session not authenticated.")

    def get_latest_tick(self, symbol: str) -> Tick:
        raise BrokerConnectionError("IBKR Client Portal feed not authenticated.")

    def get_historical_bars(
        self,
        symbol: str,
        timeframe: Timeframe,
        limit: int = 200,
        end_time: datetime | None = None,
    ) -> list[OHLCVBar]:
        raise BrokerConnectionError("IBKR Client Portal historical data not authenticated.")

    def find_order_by_client_id(self, client_order_id: str) -> ExecutionReport | None:
        return None

    def get_open_positions(self, symbol: str | None = None) -> list[Position]:
        return []

    def submit_order(self, order: OrderRequest, approved_lots: float) -> ExecutionReport:
        raise ExecutionError("IBKR Client Portal Paper Gateway must be running & authenticated.")

    def close_position(self, position_id: str, reason: str = "manual") -> ExecutionReport:
        raise ExecutionError("IBKR Client Portal Paper Gateway must be running & authenticated.")

    def cancel_pending_orders(self) -> int:
        return 0
