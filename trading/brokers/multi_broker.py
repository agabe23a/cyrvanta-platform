"""Competitive Reality #4: Native Linux-Friendly Multi-Broker Demo Adapters (OANDA v20, cTrader, IBKR)."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import httpx

from shared.constants.markets import (
    OrderSide,
    OrderStatus,
    Timeframe,
    TradingEnvironment,
    get_instrument_spec,
)
from shared.models.trading import (
    AccountSnapshot,
    ClosedTrade,
    ExecutionReport,
    OHLCVBar,
    OrderRequest,
    Position,
    Tick,
)
from shared.utilities.exceptions import BrokerConnectionError, ExecutionError
from shared.utilities.time_utils import ensure_utc
from trading.brokers.base import BrokerAdapter

_OANDA_NON_FX_MAP: dict[str, str] = {
    "XAUUSD": "XAU_USD",
    "XAGUSD": "XAG_USD",
    "XPTUSD": "XPT_USD",
    "XPDUSD": "XPD_USD",
    "US100": "NAS100_USD",
    "NAS100": "NAS100_USD",
    "US30": "US30_USD",
    "US500": "SPX500_USD",
    "SPX500": "SPX500_USD",
    "GER40": "DE30_EUR",
    "DE40": "DE30_EUR",
    "UK100": "UK100_GBP",
    "JP225": "JP225_USD",
    "AUS200": "AU200_AUD",
    "WTICO": "WTICO_USD",
    "USOIL": "WTICO_USD",
    "UKOIL": "BCO_USD",
    "BRENT": "BCO_USD",
    "NATGAS": "NATGAS_USD",
    "BTCUSD": "BTC_USD",
    "ETHUSD": "ETH_USD",
}


_OANDA_REVERSE_MAP: dict[str, str] = {
    "XAU_USD": "XAUUSD",
    "XAG_USD": "XAGUSD",
    "XPT_USD": "XPTUSD",
    "XPD_USD": "XPDUSD",
    "NAS100_USD": "US100",
    "US30_USD": "US30",
    "SPX500_USD": "US500",
    "DE30_EUR": "GER40",
    "UK100_GBP": "UK100",
    "JP225_USD": "JP225",
    "AU200_AUD": "AUS200",
    "WTICO_USD": "WTICO",
    "BCO_USD": "BRENT",
    "NATGAS_USD": "NATGAS",
    "BTC_USD": "BTCUSD",
    "ETH_USD": "ETHUSD",
}


def _to_oanda_instrument(symbol: str) -> str:
    clean = symbol.upper().replace("/", "").replace("_", "")
    if clean in _OANDA_NON_FX_MAP:
        return _OANDA_NON_FX_MAP[clean]
    return f"{clean[:3]}_{clean[3:6]}" if len(clean) >= 6 else clean


def _from_oanda_instrument(instrument: str) -> str:
    raw = instrument.strip().upper()
    if raw in _OANDA_REVERSE_MAP:
        return _OANDA_REVERSE_MAP[raw]
    return raw.replace("_", "")


class OandaV20DemoAdapter(BrokerAdapter):
    """Linux-native REST adapter for OANDA v20 fxTrade Practice (DEMO) and Live accounts."""

    def __init__(
        self,
        *,
        account_id: str,
        access_token: str,
        base_url: str | None = None,
        demo_only_enforced: bool = True,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
        timeout_seconds: float = 8.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        from shared.utilities.network_security import validate_outbound_broker_url

        resolved_url = (
            base_url
            if base_url
            else (
                "https://api-fxtrade.oanda.com/v3"
                if environment == TradingEnvironment.LIVE
                else "https://api-fxpractice.oanda.com/v3"
            )
        )
        allowed_oanda_hosts = (
            frozenset({"api-fxpractice.oanda.com"})
            if demo_only_enforced
            else frozenset({"api-fxpractice.oanda.com", "api-fxtrade.oanda.com"})
        )
        resolved_url = validate_outbound_broker_url(
            resolved_url,
            allow_loopback=True,
            allowed_hosts=allowed_oanda_hosts,
            require_https_for_remote=True,
        )
        self._account_id = account_id.strip()
        self._base_url = resolved_url.rstrip("/")
        self._demo_only = demo_only_enforced
        self._environment = environment
        self._client = httpx.Client(
            timeout=timeout_seconds,
            headers={"Authorization": f"Bearer {access_token.strip()}"},
            transport=transport,
        )

    @property
    def broker_name(self) -> str:
        return "oanda_live" if self._environment == TradingEnvironment.LIVE else "oanda_demo"

    @property
    def environment(self) -> TradingEnvironment:
        return self._environment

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
            environment=self._environment,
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
        try:
            resp = self._client.get(
                f"{self._base_url}/accounts/{self._account_id}/pricing",
                params={"instruments": inst},
            )
        except httpx.RequestError as exc:
            raise BrokerConnectionError(f"OANDA pricing connection error: {exc}", retryable=True) from exc
        if resp.status_code != 200:
            raise BrokerConnectionError(f"OANDA pricing failed ({resp.status_code}).")
        prices = resp.json().get("prices") or []
        if not prices:
            raise BrokerConnectionError(f"OANDA returned no pricing for {inst}.")
        p = prices[0]
        bid = float((p.get("bids") or [{}])[0].get("price", 0.0))
        ask = float((p.get("asks") or [{}])[0].get("price", 0.0))
        ts = ensure_utc(datetime.fromisoformat(str(p.get("time")).replace("Z", "+00:00")))
        sym = symbol.upper().replace("/", "")
        try:
            pip_size = get_instrument_spec(sym).pip_size
        except KeyError:
            pip_size = 0.01 if sym.endswith("JPY") else 0.0001
        return Tick(symbol=sym, bid=bid, ask=ask, pip_size=pip_size, timestamp=ts)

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
            sym = _from_oanda_instrument(str(tr["instrument"]))
            if target_sym and sym != target_sym:
                continue
            try:
                contract_size = get_instrument_spec(sym).contract_size
            except KeyError:
                contract_size = 100_000.0
            units = float(tr.get("currentUnits", 0.0))
            side = OrderSide.BUY if units >= 0 else OrderSide.SELL
            positions.append(
                Position(
                    position_id=str(tr["id"]),
                    client_order_id=str(tr.get("clientExtensions", {}).get("id", tr["id"])),
                    symbol=sym,
                    side=side,
                    volume_lots=round(abs(units) / contract_size, 5) if contract_size > 0 else 0.0,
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
        target = client_order_id[:128]
        try:
            for pos in self.get_open_positions():
                if pos.client_order_id == target:
                    return ExecutionReport(
                        client_order_id=client_order_id,
                        broker_order_id=pos.position_id,
                        position_id=pos.position_id,
                        symbol=pos.symbol,
                        side=pos.side,
                        status=OrderStatus.FILLED,
                        requested_lots=pos.volume_lots,
                        filled_lots=pos.volume_lots,
                        requested_price=pos.entry_price,
                        fill_price=pos.entry_price,
                    )
        except Exception:
            return None
        return None

    def submit_order(self, order: OrderRequest, approved_lots: float) -> ExecutionReport:
        if approved_lots <= 0:
            raise ExecutionError("Order rejected: approved_lots must be positive.")
        if self._demo_only and order.environment != TradingEnvironment.DEMO:
            raise ExecutionError("OANDA live execution blocked while demo_only_enforced=True.")

        try:
            contract_size = get_instrument_spec(order.symbol).contract_size
        except KeyError:
            contract_size = 100_000.0
        units = max(1, int(round(approved_lots * contract_size)))
        if order.side == OrderSide.SELL:
            units = -units
        from shared.constants.markets import OrderType

        oanda_order_type = {
            OrderType.MARKET: "MARKET",
            OrderType.LIMIT: "LIMIT",
            OrderType.STOP: "STOP",
        }.get(order.order_type, "MARKET")
        order_body: dict[str, Any] = {
            "units": str(units),
            "instrument": _to_oanda_instrument(order.symbol),
            "timeInForce": "FOK" if oanda_order_type == "MARKET" else "GTC",
            "type": oanda_order_type,
            "positionFill": "DEFAULT",
            "clientExtensions": {"id": order.client_order_id[:128]},
        }
        if oanda_order_type != "MARKET":
            order_body["price"] = str(order.requested_price)
        payload: dict[str, Any] = {"order": order_body}
        if order.stop_loss:
            payload["order"]["stopLossOnFill"] = {"price": str(order.stop_loss)}
        if order.take_profit:
            payload["order"]["takeProfitOnFill"] = {"price": str(order.take_profit)}

        try:
            resp = self._client.post(f"{self._base_url}/accounts/{self._account_id}/orders", json=payload)
        except httpx.RequestError as exc:
            raise BrokerConnectionError(f"OANDA order network error: {exc}", retryable=True) from exc
        if resp.status_code >= 500:
            raise BrokerConnectionError(f"OANDA server error ({resp.status_code}).", retryable=True)
        if resp.status_code not in (200, 201):
            raise ExecutionError(f"OANDA order rejected ({resp.status_code}): {resp.text[:200]}")
        body_json = resp.json()
        fill = body_json.get("orderFillTransaction") or {}
        if not fill and oanda_order_type != "MARKET":
            created = body_json.get("orderCreateTransaction") or {}
            return ExecutionReport(
                client_order_id=order.client_order_id,
                broker_order_id=str(created.get("id", "oanda-pending")),
                position_id=None,
                symbol=order.symbol,
                side=order.side,
                status=OrderStatus.PENDING,
                requested_lots=approved_lots,
                filled_lots=0.0,
                requested_price=order.requested_price,
                fill_price=None,
                stop_loss=order.stop_loss,
                take_profit=order.take_profit,
            )
        trade_opened = fill.get("tradeOpened") or {}
        pos_id = str(trade_opened.get("tradeID") or fill.get("id") or "")
        filled_units = abs(float(fill.get("units", units) or units))
        filled_lots = round(filled_units / contract_size, 5) if contract_size > 0 else approved_lots
        ord_status = (
            OrderStatus.PARTIALLY_FILLED if filled_lots + 1e-6 < approved_lots else OrderStatus.FILLED
        )
        return ExecutionReport(
            client_order_id=order.client_order_id,
            broker_order_id=str(fill.get("id", "oanda-fill")),
            position_id=pos_id or None,
            symbol=order.symbol,
            side=order.side,
            status=ord_status,
            requested_lots=approved_lots,
            filled_lots=filled_lots,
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
        sym = _from_oanda_instrument(str(tx.get("instrument", "EUR_USD")))
        try:
            contract_size = get_instrument_spec(sym).contract_size
        except KeyError:
            contract_size = 100_000.0
        raw_units = float(tx.get("units", 0.0) or 0.0)
        filled_lots = round(abs(raw_units) / contract_size, 5) if contract_size > 0 else 0.0
        close_side = OrderSide.BUY if raw_units < 0 else OrderSide.SELL
        return ExecutionReport(
            client_order_id=f"close-{position_id}",
            broker_order_id=str(tx.get("id", position_id)),
            position_id=position_id,
            symbol=sym,
            side=close_side,
            status=OrderStatus.CLOSED,
            requested_lots=filled_lots,
            filled_lots=filled_lots,
            requested_price=float(tx.get("price", 0.0)),
            fill_price=float(tx.get("price", 0.0)),
        )

    def cancel_pending_orders(self) -> int:
        return 0

    def get_recent_closed_trades(
        self,
        since: datetime | None = None,
        limit: int = 50,
    ) -> list[ClosedTrade]:
        resp = self._client.get(
            f"{self._base_url}/accounts/{self._account_id}/trades",
            params={"state": "CLOSED", "count": min(250, max(1, limit))},
        )
        if resp.status_code != 200:
            return []
        closed: list[ClosedTrade] = []
        since_utc = ensure_utc(since) if since is not None else None
        for tr in resp.json().get("trades") or []:
            close_raw = tr.get("closeTime")
            open_raw = tr.get("openTime") or close_raw
            if not close_raw or not open_raw:
                continue
            closed_at = ensure_utc(datetime.fromisoformat(str(close_raw).replace("Z", "+00:00")))
            if since_utc is not None and closed_at < since_utc:
                continue
            opened_at = ensure_utc(datetime.fromisoformat(str(open_raw).replace("Z", "+00:00")))
            sym = _from_oanda_instrument(str(tr.get("instrument", "EUR_USD")))
            try:
                contract_size = get_instrument_spec(sym).contract_size
            except KeyError:
                contract_size = 100_000.0
            initial_units = float(tr.get("initialUnits", 0.0) or 0.0)
            lots = (
                round(abs(initial_units) / contract_size, 5)
                if contract_size > 0 and initial_units
                else 0.01
            )
            side = OrderSide.BUY if initial_units >= 0 else OrderSide.SELL
            entry_px = float(tr.get("price", 1.0) or 1.0)
            exit_px = float(tr.get("averageClosePrice", entry_px) or entry_px)
            realized = float(tr.get("realizedPL", 0.0) or 0.0)
            financing = float(tr.get("financing", 0.0) or 0.0)
            net_pnl = round(realized + financing, 2)
            client_id = str(tr.get("clientExtensions", {}).get("id") or f"oanda-{tr['id']}")
            closed.append(
                ClosedTrade(
                    client_order_id=client_id,
                    symbol=sym,
                    side=side,
                    strategy_id="oanda_v20",
                    strategy_version="1.0.0",
                    volume_lots=max(0.00001, lots),
                    entry_price=entry_px,
                    exit_price=exit_px,
                    opened_at=opened_at,
                    closed_at=closed_at,
                    close_reason="broker_closed",
                    gross_pnl_usd=round(realized, 2),
                    commission_usd=round(-financing if financing < 0 else 0.0, 2),
                    net_pnl_usd=net_pnl,
                )
            )
        return closed

    def get_symbol_trading_terms(self, symbol: str) -> dict[str, Any]:
        sym = symbol.upper().replace("/", "")
        inst = _to_oanda_instrument(sym)
        base_terms = super().get_symbol_trading_terms(sym)
        try:
            resp = self._client.get(
                f"{self._base_url}/accounts/{self._account_id}/instruments",
                params={"instruments": inst},
            )
            if resp.status_code == 200:
                items = resp.json().get("instruments") or []
                if items:
                    margin_rate = float(items[0].get("marginRate") or base_terms["margin_rate"])
                    eff_lev = (
                        round(1.0 / margin_rate, 1)
                        if margin_rate > 0
                        else base_terms["effective_leverage"]
                    )
                    return {
                        **base_terms,
                        "margin_rate": round(margin_rate, 6),
                        "effective_leverage": eff_lev,
                        "source": "oanda_v20_live",
                    }
        except Exception as exc:
            logging.getLogger(__name__).debug("OANDA symbol terms fallback for %s: %s", sym, exc)
        return base_terms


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
    def execution_supported(self) -> bool:
        return False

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
        verify_ssl: bool | str = True,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._gateway_url = gateway_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout_seconds, verify=verify_ssl, transport=transport)

    @property
    def broker_name(self) -> str:
        return "ibkr_paper"

    @property
    def execution_supported(self) -> bool:
        return False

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
