"""Cloud MT5 Gateway Adapter (Zero-Local-Worker MetaAPI / Cloud MT5 REST Bridge).

Allows any trader on macOS, Linux, Windows, or mobile to connect an MT5 Demo account using ONLY
Login + Password + Server (via a cloud MT5 gateway token) without installing or running a local
Windows Python worker. Strictly enforces DEMO-only account verification by default.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from shared.constants.markets import (
    ALL_GLOBAL_INSTRUMENTS,
    OrderSide,
    OrderStatus,
    Timeframe,
    TradingEnvironment,
    get_instrument_spec,
)
from shared.models.trading import (
    AccountSnapshot,
    ExecutionReport,
    OHLCVBar,
    OrderRequest,
    Position,
    Tick,
)
from shared.utilities.exceptions import BrokerConnectionError, LiveTradingBlockedError
from shared.utilities.time_utils import utc_now
from trading.brokers.base import BrokerAdapter


class CloudMT5BridgeAdapter(BrokerAdapter):
    """Cloud-hosted MT5 REST adapter (MetaAPI-compatible) with strict DEMO-only safety."""

    broker_name = "cloud_mt5_gateway"
    environment = TradingEnvironment.DEMO

    def __init__(
        self,
        *,
        gateway_url: str = "https://mt-client-api-v1.new-york.agiliumtrade.ai",
        account_id: str = "",
        auth_token: str = "",
        demo_only_enforced: bool = True,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
        timeout_seconds: float = 10.0,
    ) -> None:
        self.gateway_url = gateway_url.rstrip("/")
        self.account_id = account_id.strip()
        self.auth_token = auth_token.strip()
        self.demo_only_enforced = demo_only_enforced
        self.environment = environment
        self.timeout_seconds = timeout_seconds
        self._client: httpx.Client | None = None
        self._verified_demo_account: bool = False

    def _get_client(self) -> httpx.Client:
        if self._client is None or self._client.is_closed:
            self._client = httpx.Client(timeout=self.timeout_seconds)
        return self._client

    def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            self._client.close()

    def _headers(self) -> dict[str, str]:
        return {"auth-token": self.auth_token, "Accept": "application/json"}

    def _require_configured(self) -> None:
        if not self.account_id or not self.auth_token:
            raise BrokerConnectionError(
                "Cloud MT5 Gateway requires both an Account ID and Cloud Gateway Token."
            )

    def health_check(self) -> bool:
        if not self.account_id or not self.auth_token:
            return False
        try:
            r = self._get_client().get(
                f"{self.gateway_url}/users/current/accounts/{self.account_id}/account-information",
                headers=self._headers(),
                timeout=min(5.0, self.timeout_seconds),
            )
            if r.status_code != 200:
                return False
            data = r.json()
            if self.demo_only_enforced and str(data.get("type", "")).upper() == "ACCOUNT_TRADE_MODE_REAL":
                self._verified_demo_account = False
                return False
            self._verified_demo_account = (
                str(data.get("type", "")).upper() == "ACCOUNT_TRADE_MODE_DEMO"
            )
            return True
        except Exception:
            return False

    def verify_connection(self) -> dict[str, Any]:
        """Honest connectivity & DEMO-mode probe for Settings Hub verification."""
        if not self.account_id or not self.auth_token:
            return {
                "reachable": False,
                "broker_type": self.broker_name,
                "demo_verified": False,
                "detail": (
                    "Cloud MT5 Gateway token not configured. Supply a MetaAPI/Cloud MT5 token or "
                    "run the 1-Click Windows MT5 Connector (scripts/mt5_windows_connector.bat)."
                ),
            }
        try:
            with httpx.Client(timeout=min(6.0, self.timeout_seconds)) as client:
                r = client.get(
                    f"{self.gateway_url}/users/current/accounts/{self.account_id}/account-information",
                    headers=self._headers(),
                )
            if r.status_code != 200:
                return {
                    "reachable": False,
                    "broker_type": self.broker_name,
                    "demo_verified": False,
                    "detail": f"Cloud MT5 Gateway returned HTTP {r.status_code}.",
                }
            info = r.json()
            is_demo = str(info.get("type", "")).upper() != "ACCOUNT_TRADE_MODE_REAL"
            if self.demo_only_enforced and not is_demo:
                return {
                    "reachable": True,
                    "broker_type": self.broker_name,
                    "demo_verified": False,
                    "detail": "Blocked: Live MT5 account detected while DEMO-only safety lock is active.",
                }
            return {
                "reachable": True,
                "broker_type": self.broker_name,
                "demo_verified": is_demo,
                "server": info.get("server"),
                "balance": info.get("balance"),
                "currency": info.get("currency", "USD"),
                "detail": "Cloud MT5 Demo Gateway verified and ready.",
            }
        except Exception as exc:
            return {
                "reachable": False,
                "broker_type": self.broker_name,
                "demo_verified": False,
                "detail": f"Unable to reach Cloud MT5 Gateway: {exc}",
            }

    def get_latest_tick(self, symbol: str) -> Tick:
        self._require_configured()
        sym = symbol.upper().replace("/", "")
        spec = get_instrument_spec(sym)
        r = self._get_client().get(
            f"{self.gateway_url}/users/current/accounts/{self.account_id}/symbols/{sym}/current-price",
            headers=self._headers(),
        )
        if r.status_code != 200:
            raise BrokerConnectionError(f"Cloud MT5 tick fetch failed ({r.status_code}) for {sym}.")
        d = r.json()
        return Tick(
            symbol=sym,
            timestamp=utc_now(),
            bid=float(d["bid"]),
            ask=float(d["ask"]),
            pip_size=spec.pip_size,
        )

    def get_historical_bars(
        self,
        symbol: str,
        timeframe: Timeframe,
        limit: int = 120,
        end_time: datetime | None = None,
    ) -> list[OHLCVBar]:
        self._require_configured()
        raise BrokerConnectionError(
            "Historical bar retrieval via Cloud MT5 requires an active provisioned MetaAPI account."
        )

    def get_account_snapshot(self, workspace_id: str = "default") -> AccountSnapshot:
        self._require_configured()
        r = self._get_client().get(
            f"{self.gateway_url}/users/current/accounts/{self.account_id}/account-information",
            headers=self._headers(),
        )
        if r.status_code != 200:
            raise BrokerConnectionError(f"Cloud MT5 account fetch failed ({r.status_code}).")
        d = r.json()
        bal = float(d.get("balance", 0.0))
        eq = float(d.get("equity", bal))
        margin = float(d.get("margin", 0.0))
        free_m = float(d.get("freeMargin", max(0.0, eq - margin)))
        return AccountSnapshot(
            workspace_id=workspace_id,
            environment=self.environment,
            balance_usd=bal,
            equity_usd=eq,
            margin_used_usd=margin,
            free_margin_usd=free_m,
            start_of_day_equity_usd=bal,
            high_water_mark_equity_usd=max(bal, eq),
            daily_realized_pnl_usd=0.0,
            daily_unrealized_pnl_usd=round(eq - bal, 2),
        )

    def get_open_positions(self, symbol: str | None = None) -> list[Position]:
        self._require_configured()
        r = self._get_client().get(
            f"{self.gateway_url}/users/current/accounts/{self.account_id}/positions",
            headers=self._headers(),
        )
        if r.status_code != 200:
            raise BrokerConnectionError(f"Cloud MT5 positions fetch failed ({r.status_code}).")
        filter_sym = symbol.upper().replace("/", "") if symbol else None
        out: list[Position] = []
        for p in r.json():
            sym = str(p.get("symbol", "EURUSD")).upper().replace("/", "")
            if filter_sym and sym != filter_sym:
                continue
            side = OrderSide.BUY if "BUY" in str(p.get("type", "BUY")).upper() else OrderSide.SELL
            out.append(
                Position(
                    position_id=str(p["id"]),
                    client_order_id=str(p.get("clientId") or p["id"]),
                    symbol=sym,
                    side=side,
                    volume_lots=float(p.get("volume", 0.01)),
                    entry_price=float(p.get("openPrice", 1.0)),
                    current_price=float(p.get("currentPrice", p.get("openPrice", 1.0))),
                    stop_loss=float(p["stopLoss"]) if p.get("stopLoss") else None,
                    take_profit=float(p["takeProfit"]) if p.get("takeProfit") else None,
                    unrealized_pnl_usd=float(p.get("profit", 0.0)),
                    opened_at=utc_now(),
                )
            )
        return out

    def submit_order(self, order: OrderRequest, approved_lots: float) -> ExecutionReport:
        if self.demo_only_enforced and order.environment != TradingEnvironment.DEMO:
            raise LiveTradingBlockedError()
        self._require_configured()
        if self.demo_only_enforced and not self._verified_demo_account:
            if not self.health_check():
                raise BrokerConnectionError(
                    "Cloud MT5 DEMO-only verification failed before order submission."
                )
        if approved_lots <= 0:
            raise BrokerConnectionError("Cannot submit order with non-positive approved lots.")
        action_type = "ORDER_TYPE_BUY" if order.side == OrderSide.BUY else "ORDER_TYPE_SELL"
        payload: dict[str, Any] = {
            "actionType": action_type,
            "symbol": order.symbol,
            "volume": approved_lots,
            "stopLoss": order.stop_loss,
            "takeProfit": order.take_profit,
            "clientId": order.client_order_id[:32],
        }
        r = self._get_client().post(
            f"{self.gateway_url}/users/current/accounts/{self.account_id}/trade",
            headers=self._headers(),
            json=payload,
        )
        if r.status_code not in (200, 201):
            raise BrokerConnectionError(f"Cloud MT5 trade failed ({r.status_code}): {r.text}")
        res = r.json()
        numeric_code = res.get("numericCode")
        string_code = str(res.get("stringCode") or "")
        if numeric_code not in (None, 0, 10008, 10009) or (
            string_code and string_code not in ("ERR_NO_ERROR", "TRADE_RETCODE_PLACED", "TRADE_RETCODE_DONE")
        ):
            raise BrokerConnectionError(
                f"Cloud MT5 broker rejected trade ({string_code or numeric_code}): "
                f"{res.get('message', 'unknown retcode')}"
            )
        spec = get_instrument_spec(order.symbol)
        fill_px = float(res.get("openPrice") or res.get("price") or order.requested_price)
        if order.side == OrderSide.BUY:
            slip_pips = round((fill_px - order.requested_price) / spec.pip_size, 3)
        else:
            slip_pips = round((order.requested_price - fill_px) / spec.pip_size, 3)
        pos_id = str(res.get("positionId") or res.get("orderId") or "")
        return ExecutionReport(
            client_order_id=order.client_order_id,
            broker_order_id=str(res.get("orderId") or pos_id),
            position_id=pos_id or None,
            symbol=order.symbol,
            side=order.side,
            requested_lots=approved_lots,
            filled_lots=float(res.get("volume") or approved_lots),
            requested_price=order.requested_price,
            fill_price=fill_px,
            slippage_pips=slip_pips,
            commission_usd=float(res.get("commission") or 0.0),
            stop_loss=order.stop_loss,
            take_profit=order.take_profit,
            status=OrderStatus.FILLED,
        )

    def find_order_by_client_id(self, client_order_id: str) -> ExecutionReport | None:
        if not self.account_id or not self.auth_token:
            return None
        for pos in self.get_open_positions():
            if pos.client_order_id == client_order_id:
                return ExecutionReport(
                    client_order_id=client_order_id,
                    broker_order_id=pos.position_id,
                    symbol=pos.symbol,
                    side=pos.side,
                    requested_lots=pos.volume_lots,
                    filled_lots=pos.volume_lots,
                    requested_price=pos.entry_price,
                    fill_price=pos.entry_price,
                    status=OrderStatus.FILLED,
                )
        return None

    def cancel_pending_orders(self) -> int:
        if not self.account_id or not self.auth_token:
            return 0
        with httpx.Client(timeout=self.timeout_seconds) as client:
            r = client.get(
                f"{self.gateway_url}/users/current/accounts/{self.account_id}/orders",
                headers=self._headers(),
            )
            if r.status_code != 200:
                return 0
            cancelled = 0
            for ord_item in r.json():
                oid = ord_item.get("id")
                if not oid:
                    continue
                c = client.post(
                    f"{self.gateway_url}/users/current/accounts/{self.account_id}/trade",
                    headers=self._headers(),
                    json={"actionType": "ORDER_CANCEL", "orderId": oid},
                )
                if c.status_code in (200, 201):
                    cancelled += 1
            return cancelled

    def close_position(self, position_id: str, reason: str = "manual") -> ExecutionReport:
        self._require_configured()
        prior_pos = None
        try:
            for pos in self.get_open_positions():
                if pos.position_id == position_id:
                    prior_pos = pos
                    break
        except Exception:
            prior_pos = None

        r = self._get_client().post(
            f"{self.gateway_url}/users/current/accounts/{self.account_id}/trade",
            headers=self._headers(),
            json={"actionType": "POSITION_CLOSE_ID", "positionId": position_id},
        )
        if r.status_code not in (200, 201):
            raise BrokerConnectionError(f"Cloud MT5 close failed ({r.status_code}): {r.text}")
        res = r.json() if r.content else {}
        sym = prior_pos.symbol if prior_pos else str(res.get("symbol") or "UNKNOWN")
        side = prior_pos.side if prior_pos else OrderSide.SELL
        lots = prior_pos.volume_lots if prior_pos else float(res.get("volume") or 0.0)
        req_px = prior_pos.current_price if prior_pos else 1.0
        fill_px = float(res.get("closePrice") or res.get("price") or req_px)
        return ExecutionReport(
            client_order_id=prior_pos.client_order_id if prior_pos else f"close-{position_id}",
            broker_order_id=str(res.get("orderId") or position_id),
            position_id=position_id,
            symbol=sym,
            side=side,
            requested_lots=lots,
            filled_lots=lots,
            requested_price=req_px,
            fill_price=fill_px,
            status=OrderStatus.CLOSED,
        )

    def list_symbols(self) -> list[str]:
        return list(ALL_GLOBAL_INSTRUMENTS)
