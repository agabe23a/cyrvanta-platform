"""Isolated MetaTrader 5 Execution Worker Service (Windows Native OR Ubuntu Docker/mt5linux).

Supports TWO execution modes so both Windows AND Ubuntu Linux traders get real MT5 execution:
1. Windows Native Host (with MetaTrader 5 terminal installed):
       uvicorn trading.brokers.mt5.windows_mt5_worker:app --host 127.0.0.1 --port 8700
2. Ubuntu / Linux Host (with Docker Wine MT5 + mt5linux RPyC bridge on port 18812):
       CYRVANTA_MT5LINUX_HOST=127.0.0.1 CYRVANTA_MT5LINUX_PORT=18812 \
       uvicorn trading.brokers.mt5.windows_mt5_worker:app --host 127.0.0.1 --port 8700

On Linux hosts without CYRVANTA_MT5LINUX_HOST configured, importing this module does NOT
import `MetaTrader5`; runtime endpoints fail safely with HTTP 503.
"""

from __future__ import annotations

import hmac
import os
import sys
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, status

from shared.constants.markets import get_instrument_spec
from trading.market_data.symbol_mapper import canonicalize_broker_symbol

app = FastAPI(title="CYRVANTA MT5 Execution Bridge (Windows & Ubuntu Docker)", version="1.2.8")

_BRIDGE_API_KEY = os.getenv("CYRVANTA_MT5_BRIDGE_API_KEY", "")
_DEMO_ONLY_ENFORCED = os.getenv("CYRVANTA_MT5_DEMO_ONLY_ENFORCED", "true").lower() == "true"

# In-memory session override when user calls POST /connect (never logged or written to disk)
_RUNTIME_MT5_SESSION: dict[str, Any] = {}

# Common XM / IC Markets / Pepperstone / HFM symbol alias map & suffix candidates
_BROKER_SYMBOL_ALIASES: dict[str, tuple[str, ...]] = {
    "XAUUSD": ("GOLD", "XAUUSD", "XAUUSDm", "XAUUSDmicro", "XAUUSD#", "XAUUSD.raw"),
    "XAGUSD": ("SILVER", "XAGUSD", "XAGUSDm", "XAGUSDmicro", "XAGUSD#"),
    "US100": ("US100Cash", "USTEC", "NAS100", "US100", "NQ100"),
    "US30": ("US30Cash", "US30", "DJ30", "WS30"),
    "US500": ("US500Cash", "US500", "SPX500"),
    "GER40": ("GER40Cash", "DE40", "GER40", "GER30"),
    "BTCUSD": ("BTCUSD", "BTCUSDm", "BTCUSD#", "BTCUSD.raw"),
    "ETHUSD": ("ETHUSD", "ETHUSDm", "ETHUSD#", "ETHUSD.raw"),
}
_BROKER_SUFFIX_CANDIDATES: tuple[str, ...] = ("", "micro", "m", "#", ".raw", ".pro", ".r", ".a", "c")


def _verify_bridge_auth(x_cyrvanta_bridge_key: str = Header(default="")) -> None:
    if not _BRIDGE_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="MT5 bridge API key is not configured.",
        )
    if not hmac.compare_digest(x_cyrvanta_bridge_key, _BRIDGE_API_KEY):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid MT5 bridge API key.",
        )


def _resolve_mt5_symbol(mt5: Any, raw_symbol: str) -> str:
    """Resolve canonical symbol (e.g. EURUSD, XAUUSD) to broker's exact MT5 MarketWatch symbol."""
    clean = raw_symbol.upper().replace("/", "").strip()
    candidates: list[str] = []
    if clean in _BROKER_SYMBOL_ALIASES:
        candidates.extend(_BROKER_SYMBOL_ALIASES[clean])
    for suffix in _BROKER_SUFFIX_CANDIDATES:
        cand = f"{clean}{suffix}"
        if cand not in candidates:
            candidates.append(cand)

    for cand in candidates:
        info = mt5.symbol_info(cand)
        if info is not None:
            if not getattr(info, "visible", True) and hasattr(mt5, "symbol_select"):
                mt5.symbol_select(cand, True)
            return cand
    # Best effort ensure selected on raw symbol
    if hasattr(mt5, "symbol_select"):
        mt5.symbol_select(clean, True)
    return clean


def _resolve_filling_mode(mt5: Any, sym_info: Any) -> int:
    """Read broker symbol filling_mode bitmask so XM/ECN orders avoid retcode 10030."""
    fok = int(getattr(mt5, "ORDER_FILLING_FOK", 0))
    ioc = int(getattr(mt5, "ORDER_FILLING_IOC", 1))
    ret = int(getattr(mt5, "ORDER_FILLING_RETURN", 2))
    mask = int(getattr(sym_info, "filling_mode", 0) or 0) if sym_info is not None else 0
    if mask & 2:
        return ioc
    if mask & 1:
        return fok
    if mask == 0:
        return ioc
    return ret


def _maybe_login_mt5(mt5: Any) -> None:
    """Optionally sign in using runtime /connect session or CYRVANTA_MT5_* env vars."""
    login_raw = _RUNTIME_MT5_SESSION.get("login") or os.getenv("CYRVANTA_MT5_LOGIN", "").strip()
    password = _RUNTIME_MT5_SESSION.get("password") or os.getenv("CYRVANTA_MT5_PASSWORD", "").strip()
    server = _RUNTIME_MT5_SESSION.get("server") or os.getenv("CYRVANTA_MT5_SERVER", "").strip()
    if not (login_raw and password and server):
        return
    try:
        login_int = int(str(login_raw).strip())
    except ValueError:
        return
    current = mt5.account_info()
    if current is not None and int(getattr(current, "login", 0) or 0) == login_int:
        return
    if hasattr(mt5, "login"):
        ok = mt5.login(login=login_int, password=password, server=server)
        if not ok:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"MT5 login failed for {login_int} on {server}: {mt5.last_error()}",
            )


def _load_mt5() -> Any:
    mt5linux_host = os.getenv("CYRVANTA_MT5LINUX_HOST", "").strip()
    mt5linux_port = int(os.getenv("CYRVANTA_MT5LINUX_PORT", "18812") or "18812")

    if sys.platform == "win32":
        try:
            import MetaTrader5 as mt5  # type: ignore[import-not-found]
        except ImportError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="MetaTrader5 package is not installed in this Windows environment.",
            ) from exc
    elif mt5linux_host:
        try:
            from mt5linux import MetaTrader5  # type: ignore[import-not-found]

            mt5 = MetaTrader5(host=mt5linux_host, port=mt5linux_port)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    f"Ubuntu mt5linux Docker bridge unreachable at {mt5linux_host}:{mt5linux_port}: {exc}"
                ),
            ) from exc
    else:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "MetaTrader5 Python library requires Windows OR Ubuntu Docker mt5linux "
                "(set CYRVANTA_MT5LINUX_HOST=127.0.0.1 and run ./scripts/ubuntu_mt5_docker.sh)."
            ),
        )

    if not mt5.initialize():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"MT5 terminal initialization failed: {mt5.last_error()}",
        )

    _maybe_login_mt5(mt5)

    info = mt5.account_info()
    if info is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="MT5 account info unavailable; ensure terminal is logged into an MT5 account.",
        )
    if _DEMO_ONLY_ENFORCED and info.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
        mt5.shutdown()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Live MT5 account detected while DEMO-ONLY enforcement is active. Blocked.",
        )
    return mt5


@app.post("/connect", dependencies=[Depends(_verify_bridge_auth)])
def mt5_connect_account(body: dict[str, Any]) -> dict[str, Any]:
    """Authenticate the running MT5 terminal (Windows or Ubuntu Docker) into a specific account."""
    login = int(body.get("login") or 0)
    password = str(body.get("password") or "")
    server = str(body.get("server") or "").strip()
    if login <= 0 or not password or not server:
        raise HTTPException(status_code=400, detail="Valid login, password, and server are required.")
    _RUNTIME_MT5_SESSION.update({"login": login, "password": password, "server": server})
    mt5 = _load_mt5()
    info = mt5.account_info()
    return {
        "connected": True,
        "login": int(getattr(info, "login", login)),
        "server": str(getattr(info, "server", server)),
        "is_demo_account": bool(info.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO),
        "balance_usd": float(getattr(info, "balance", 0.0)),
    }


@app.get("/health", dependencies=[Depends(_verify_bridge_auth)])
def mt5_health() -> dict[str, Any]:
    mt5 = _load_mt5()
    info = mt5.account_info()
    mode = "windows_native" if sys.platform == "win32" else "ubuntu_mt5linux_docker"
    return {
        "terminal_connected": True,
        "is_demo_account": bool(info.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO),
        "platform": sys.platform,
        "bridge_mode": mode,
        "account_login": int(getattr(info, "login", 0) or 0),
        "account_server": str(getattr(info, "server", "") or ""),
    }


@app.get("/account", dependencies=[Depends(_verify_bridge_auth)])
def mt5_account() -> dict[str, Any]:
    mt5 = _load_mt5()
    info = mt5.account_info()
    balance = float(info.balance)
    equity = float(info.equity)
    floating = float(info.profit)
    realized_today = 0.0
    if hasattr(mt5, "history_deals_get"):
        try:
            now_utc = datetime.now(UTC)
            day_start = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
            entry_out_codes = {
                getattr(mt5, "DEAL_ENTRY_OUT", 1),
                getattr(mt5, "DEAL_ENTRY_OUT_BY", 3),
            }
            for deal in mt5.history_deals_get(day_start, now_utc) or []:
                if getattr(deal, "entry", -1) in entry_out_codes:
                    realized_today += (
                        float(getattr(deal, "profit", 0.0) or 0.0)
                        + float(getattr(deal, "commission", 0.0) or 0.0)
                        + float(getattr(deal, "swap", 0.0) or 0.0)
                    )
        except Exception:
            realized_today = 0.0
    start_of_day = round(max(0.01, balance - realized_today), 2)
    return {
        "environment": "demo" if info.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO else "live",
        "account_login": int(getattr(info, "login", 0) or 0),
        "account_server": str(getattr(info, "server", "") or ""),
        "account_currency": str(getattr(info, "currency", "USD") or "USD"),
        "leverage": float(getattr(info, "leverage", 30) or 30),
        "balance_usd": balance,
        "equity_usd": equity,
        "margin_used_usd": float(info.margin),
        "free_margin_usd": float(info.margin_free),
        "start_of_day_equity_usd": start_of_day,
        "high_water_mark_equity_usd": max(balance, equity, start_of_day),
        "daily_realized_pnl_usd": round(realized_today, 2),
        "daily_unrealized_pnl_usd": floating,
        "open_positions_count": int(mt5.positions_total() or 0),
    }


@app.get("/ticks/{symbol}", dependencies=[Depends(_verify_bridge_auth)])
def mt5_tick(symbol: str) -> dict[str, Any]:
    mt5 = _load_mt5()
    sym_raw = _resolve_mt5_symbol(mt5, symbol)
    tick = mt5.symbol_info_tick(sym_raw)
    if tick is None:
        raise HTTPException(status_code=404, detail=f"Tick unavailable for {symbol}")
    from datetime import UTC, datetime

    canon, _, _ = canonicalize_broker_symbol(sym_raw)
    try:
        if not canon:
            raise KeyError(sym_raw)
        pip_size = get_instrument_spec(canon).pip_size
    except KeyError:
        s_info = mt5.symbol_info(sym_raw)
        point = float(getattr(s_info, "point", 0.00001) or 0.00001) if s_info else 0.00001
        digits = int(getattr(s_info, "digits", 5) or 5) if s_info else 5
        pip_size = point * 10.0 if digits in (3, 5) else point

    return {
        "symbol": canon or sym_raw,
        "broker_symbol": sym_raw,
        "timestamp": datetime.fromtimestamp(tick.time, tz=UTC).isoformat(),
        "bid": float(tick.bid),
        "ask": float(tick.ask),
        "pip_size": pip_size,
    }


@app.get("/symbols", dependencies=[Depends(_verify_bridge_auth)])
def mt5_discover_symbols() -> dict[str, Any]:
    """Discover broker-available symbols and contract specifications from Windows MT5."""
    mt5 = _load_mt5()
    symbols = mt5.symbols_get() or []
    discovered = []
    for sym in symbols:
        if not getattr(sym, "visible", True):
            continue
        discovered.append(
            {
                "symbol": sym.name,
                "contract_size": float(getattr(sym, "trade_contract_size", 100_000.0)),
                "min_lot": float(getattr(sym, "volume_min", 0.01)),
                "max_lot": float(getattr(sym, "volume_max", 50.0)),
                "lot_step": float(getattr(sym, "volume_step", 0.01)),
                "digits": int(getattr(sym, "digits", 5)),
                "swap_long": float(getattr(sym, "swap_long", 0.0)),
                "swap_short": float(getattr(sym, "swap_short", 0.0)),
            }
        )
    return {"count": len(discovered), "symbols": discovered}


def _symbol_pip_size(mt5: Any, sym_raw: str) -> tuple[str, float]:
    canon, _, _ = canonicalize_broker_symbol(sym_raw)
    try:
        if canon:
            spec = get_instrument_spec(canon)
            return canon, spec.pip_size
    except KeyError:
        pass
    s_info = mt5.symbol_info(sym_raw)
    point = float(getattr(s_info, "point", 0.00001) or 0.00001) if s_info else 0.00001
    digits = int(getattr(s_info, "digits", 5) or 5) if s_info else 5
    return sym_raw, (point * 10.0 if digits in (3, 5) else point)


@app.get("/bars/{symbol}", dependencies=[Depends(_verify_bridge_auth)])
def mt5_bars(
    symbol: str,
    timeframe: str = "M15",
    limit: int = 200,
    end_time: str | None = None,
) -> dict[str, Any]:
    mt5 = _load_mt5()
    sym_raw = _resolve_mt5_symbol(mt5, symbol)
    tf_map = {
        "M1": getattr(mt5, "TIMEFRAME_M1", 1),
        "M5": getattr(mt5, "TIMEFRAME_M5", 5),
        "M15": getattr(mt5, "TIMEFRAME_M15", 15),
        "M30": getattr(mt5, "TIMEFRAME_M30", 30),
        "H1": getattr(mt5, "TIMEFRAME_H1", 16385),
        "H4": getattr(mt5, "TIMEFRAME_H4", 16388),
        "D1": getattr(mt5, "TIMEFRAME_D1", 16408),
    }
    mt5_tf = tf_map.get(timeframe.upper(), getattr(mt5, "TIMEFRAME_M15", 15))
    count = max(1, min(1000, int(limit)))
    if end_time:
        ref_dt = datetime.fromisoformat(end_time.replace("Z", "+00:00"))
        rates = mt5.copy_rates_from(sym_raw, mt5_tf, ref_dt, count)
    else:
        rates = mt5.copy_rates_from_pos(sym_raw, mt5_tf, 0, count)
    if rates is None:
        return {"bars": []}

    canon, _ = _symbol_pip_size(mt5, sym_raw)
    bars: list[dict[str, Any]] = []
    for r in rates:
        ts_val = int(r["time"] if isinstance(r, dict) else getattr(r, "time", r[0]))
        o_v = float(r["open"] if isinstance(r, dict) else getattr(r, "open", r[1]))
        h_v = float(r["high"] if isinstance(r, dict) else getattr(r, "high", r[2]))
        l_v = float(r["low"] if isinstance(r, dict) else getattr(r, "low", r[3]))
        c_v = float(r["close"] if isinstance(r, dict) else getattr(r, "close", r[4]))
        vol_v = float(r["tick_volume"] if isinstance(r, dict) else getattr(r, "tick_volume", 0.0))
        sp_pts = float(r["spread"] if isinstance(r, dict) else getattr(r, "spread", 10.0))
        bars.append(
            {
                "symbol": canon,
                "timeframe": timeframe.upper(),
                "timestamp": datetime.fromtimestamp(ts_val, tz=UTC).isoformat(),
                "open": o_v,
                "high": h_v,
                "low": l_v,
                "close": c_v,
                "volume": vol_v,
                "spread_pips": round(sp_pts / 10.0, 2),
            }
        )
    return {"bars": bars}


@app.get("/positions", dependencies=[Depends(_verify_bridge_auth)])
def mt5_positions(symbol: str | None = None) -> dict[str, Any]:
    mt5 = _load_mt5()
    raw_positions = (mt5.positions_get(symbol=symbol.upper()) if symbol else mt5.positions_get()) or []
    buy_type = getattr(mt5, "POSITION_TYPE_BUY", 0)
    out: list[dict[str, Any]] = []
    for p in raw_positions:
        sym = str(getattr(p, "symbol", "EURUSD")).upper()
        canon, _ = _symbol_pip_size(mt5, sym)
        sl_v = float(getattr(p, "sl", 0.0) or 0.0)
        tp_v = float(getattr(p, "tp", 0.0) or 0.0)
        ticket = str(getattr(p, "ticket", ""))
        comment = str(getattr(p, "comment", "") or ticket)
        out.append(
            {
                "position_id": ticket,
                "client_order_id": comment,
                "symbol": canon,
                "side": "buy" if int(getattr(p, "type", 0)) == buy_type else "sell",
                "volume_lots": float(getattr(p, "volume", 0.0)),
                "entry_price": float(getattr(p, "price_open", 0.0)),
                "current_price": float(getattr(p, "price_current", 0.0)),
                "stop_loss": sl_v if sl_v > 0 else None,
                "take_profit": tp_v if tp_v > 0 else None,
                "unrealized_pnl_usd": float(getattr(p, "profit", 0.0)),
                "opened_at": datetime.fromtimestamp(int(getattr(p, "time", 0)), tz=UTC).isoformat(),
                "strategy_id": "mt5_bridge",
                "strategy_version": "1.0.0",
            }
        )
    return {"positions": out}


@app.post("/orders", dependencies=[Depends(_verify_bridge_auth)])
def mt5_submit_order(body: dict[str, Any]) -> dict[str, Any]:
    mt5 = _load_mt5()
    if _DEMO_ONLY_ENFORCED and str(body.get("environment", "demo")).lower() != "demo":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Live order blocked while CYRVANTA_MT5_DEMO_ONLY_ENFORCED=true.",
        )
    req_sym = str(body.get("symbol", "")).upper().replace("/", "")
    lots = float(body.get("approved_lots") or body.get("requested_lots") or 0.0)
    if not req_sym or lots <= 0:
        raise HTTPException(status_code=400, detail="Valid symbol and positive approved_lots required.")

    sym_raw = _resolve_mt5_symbol(mt5, req_sym)
    s_info = mt5.symbol_info(sym_raw)
    filling_mode = _resolve_filling_mode(mt5, s_info)

    side_str = str(body.get("side", "buy")).lower()
    is_buy = side_str == "buy"
    order_type_str = str(body.get("order_type", "market")).lower()
    tick = mt5.symbol_info_tick(sym_raw)
    if tick is None:
        raise HTTPException(status_code=404, detail=f"Live tick unavailable for {sym_raw}.")

    market_price = float(tick.ask if is_buy else tick.bid)
    req_price = float(body.get("requested_price") or market_price)
    client_id = str(body.get("client_order_id") or "")
    canon, pip_sz = _symbol_pip_size(mt5, sym_raw)

    is_pending = order_type_str in {"limit", "stop"} and body.get("requested_price") is not None
    if is_pending:
        action_code = getattr(mt5, "TRADE_ACTION_PENDING", 5)
        if order_type_str == "limit":
            mt5_type = (
                getattr(mt5, "ORDER_TYPE_BUY_LIMIT", 2)
                if is_buy
                else getattr(mt5, "ORDER_TYPE_SELL_LIMIT", 3)
            )
        else:
            mt5_type = (
                getattr(mt5, "ORDER_TYPE_BUY_STOP", 4)
                if is_buy
                else getattr(mt5, "ORDER_TYPE_SELL_STOP", 5)
            )
        exec_price = req_price
    else:
        action_code = getattr(mt5, "TRADE_ACTION_DEAL", 1)
        mt5_type = getattr(mt5, "ORDER_TYPE_BUY", 0) if is_buy else getattr(mt5, "ORDER_TYPE_SELL", 1)
        exec_price = market_price

    mt5_req: dict[str, Any] = {
        "action": action_code,
        "symbol": sym_raw,
        "volume": lots,
        "type": mt5_type,
        "price": exec_price,
        "deviation": 20,
        "magic": int((body.get("metadata") or {}).get("magic_number", 202601)),
        "comment": client_id[:31],
        "type_time": getattr(mt5, "ORDER_TIME_GTC", 0),
        "type_filling": filling_mode,
    }
    if body.get("stop_loss"):
        mt5_req["sl"] = float(body["stop_loss"])
    if body.get("take_profit"):
        mt5_req["tp"] = float(body["take_profit"])

    res = mt5.order_send(mt5_req)
    done_codes = {
        getattr(mt5, "TRADE_RETCODE_DONE", 10009),
        getattr(mt5, "TRADE_RETCODE_PLACED", 10008),
    }
    if res is None or getattr(res, "retcode", None) not in done_codes:
        retcode = getattr(res, "retcode", "none") if res is not None else "none"
        comment = getattr(res, "comment", "order_send failed") if res is not None else "order_send None"
        raise HTTPException(status_code=400, detail=f"MT5 order_send failed ({retcode}): {comment}")

    fill_px = float(getattr(res, "price", 0.0) or exec_price)
    slip_pips = (
        0.0
        if is_pending
        else round(((fill_px - req_price) / pip_sz) if is_buy else ((req_price - fill_px) / pip_sz), 3)
    )
    order_id = str(getattr(res, "order", "") or "")
    return {
        "client_order_id": client_id,
        "broker_order_id": order_id,
        "position_id": None if is_pending else (order_id or None),
        "symbol": canon or req_sym,
        "side": side_str,
        "status": "submitted" if is_pending else "filled",
        "requested_lots": lots,
        "filled_lots": 0.0 if is_pending else float(getattr(res, "volume", lots) or lots),
        "requested_price": req_price,
        "fill_price": None if is_pending else fill_px,
        "slippage_pips": slip_pips,
        "stop_loss": body.get("stop_loss"),
        "take_profit": body.get("take_profit"),
    }


@app.get("/orders/{client_order_id}", dependencies=[Depends(_verify_bridge_auth)])
def mt5_find_order(client_order_id: str) -> dict[str, Any]:
    mt5 = _load_mt5()
    target = client_order_id[:31]
    buy_type = getattr(mt5, "POSITION_TYPE_BUY", 0)
    for p in mt5.positions_get() or []:
        if str(getattr(p, "comment", ""))[:31] == target:
            ticket = str(getattr(p, "ticket", ""))
            return {
                "found": True,
                "report": {
                    "client_order_id": client_order_id,
                    "broker_order_id": ticket,
                    "position_id": ticket,
                    "symbol": str(getattr(p, "symbol", "EURUSD")).upper(),
                    "side": "buy" if int(getattr(p, "type", 0)) == buy_type else "sell",
                    "status": "filled",
                    "requested_lots": float(getattr(p, "volume", 0.0)),
                    "filled_lots": float(getattr(p, "volume", 0.0)),
                    "requested_price": float(getattr(p, "price_open", 0.0)),
                    "fill_price": float(getattr(p, "price_open", 0.0)),
                },
            }
    return {"found": False}


@app.post("/positions/{position_id}/close", dependencies=[Depends(_verify_bridge_auth)])
def mt5_close_position(position_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    mt5 = _load_mt5()
    try:
        ticket = int(position_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid numeric MT5 position ticket.") from exc
    matches = mt5.positions_get(ticket=ticket) or []
    if not matches:
        raise HTTPException(status_code=404, detail=f"Open MT5 position {position_id} not found.")
    pos = matches[0]
    sym = str(getattr(pos, "symbol", "EURUSD")).upper()
    vol = float(getattr(pos, "volume", 0.0))
    buy_type = getattr(mt5, "POSITION_TYPE_BUY", 0)
    is_long = int(getattr(pos, "type", 0)) == buy_type
    tick = mt5.symbol_info_tick(sym)
    if tick is None:
        raise HTTPException(status_code=404, detail=f"Close tick unavailable for {sym}.")
    close_px = float(tick.bid if is_long else tick.ask)
    s_info = mt5.symbol_info(sym)
    close_req: dict[str, Any] = {
        "action": getattr(mt5, "TRADE_ACTION_DEAL", 1),
        "symbol": sym,
        "volume": vol,
        "type": getattr(mt5, "ORDER_TYPE_SELL", 1) if is_long else getattr(mt5, "ORDER_TYPE_BUY", 0),
        "position": ticket,
        "price": close_px,
        "deviation": 20,
        "type_time": getattr(mt5, "ORDER_TIME_GTC", 0),
        "type_filling": _resolve_filling_mode(mt5, s_info),
        "comment": str((body or {}).get("reason", "close"))[:31],
    }
    res = mt5.order_send(close_req)
    done_codes = {
        getattr(mt5, "TRADE_RETCODE_DONE", 10009),
        getattr(mt5, "TRADE_RETCODE_PLACED", 10008),
    }
    if res is None or getattr(res, "retcode", None) not in done_codes:
        raise HTTPException(status_code=400, detail="MT5 close position rejected by terminal.")
    return {
        "client_order_id": str(getattr(pos, "comment", "") or f"close-{position_id}"),
        "broker_order_id": str(getattr(res, "order", position_id) or position_id),
        "position_id": position_id,
        "symbol": sym,
        "side": "sell" if is_long else "buy",
        "status": "closed",
        "requested_lots": vol,
        "filled_lots": vol,
        "requested_price": close_px,
        "fill_price": float(getattr(res, "price", close_px) or close_px),
    }


@app.post("/orders/cancel-all", dependencies=[Depends(_verify_bridge_auth)])
def mt5_cancel_all() -> dict[str, Any]:
    mt5 = _load_mt5()
    cancelled = 0
    done_codes = {
        getattr(mt5, "TRADE_RETCODE_DONE", 10009),
        getattr(mt5, "TRADE_RETCODE_PLACED", 10008),
    }
    for ord_item in mt5.orders_get() or []:
        res = mt5.order_send(
            {
                "action": getattr(mt5, "TRADE_ACTION_REMOVE", 8),
                "order": int(getattr(ord_item, "ticket", 0)),
            }
        )
        if res is not None and getattr(res, "retcode", None) in done_codes:
            cancelled += 1
    return {"cancelled_count": cancelled}


# Keep datetime/timedelta referenced cleanly for history_deals lookups
_HISTORY_LOOKBACK_DEFAULT = timedelta(days=1)


@app.get("/symbol-terms/{symbol}", dependencies=[Depends(_verify_bridge_auth)])
def mt5_symbol_terms(symbol: str) -> dict[str, Any]:
    """Return dynamic MT5 contract size, leverage, margin rate, and swap specifications."""
    mt5 = _load_mt5()
    sym_raw = _resolve_mt5_symbol(mt5, symbol)
    canon, _, _ = canonicalize_broker_symbol(sym_raw)
    s_info = mt5.symbol_info(sym_raw)
    if s_info is None and canon:
        s_info = mt5.symbol_info(canon)
    if s_info is None:
        raise HTTPException(status_code=404, detail=f"Symbol info unavailable for {symbol}")
    acct = mt5.account_info()
    acct_lev = float(getattr(acct, "leverage", 30) or 30) if acct is not None else 30.0
    contract_sz = float(getattr(s_info, "trade_contract_size", 100_000.0) or 100_000.0)
    margin_init = float(getattr(s_info, "margin_initial", 0.0) or 0.0)
    tick_sz = float(getattr(s_info, "trade_tick_size", 0.00001) or 0.00001)
    # Approximate effective leverage if symbol sets margin_initial, otherwise account leverage
    eff_lev = acct_lev
    if margin_init > 0 and contract_sz > 0:
        eff_lev = max(1.0, min(acct_lev, round(contract_sz / margin_init, 2)))
    return {
        "symbol": canon or sym_raw,
        "broker_symbol": sym_raw,
        "contract_size": contract_sz,
        "effective_leverage": eff_lev,
        "margin_rate": round(1.0 / max(1.0, eff_lev), 6),
        "swap_long": float(getattr(s_info, "swap_long", 0.0) or 0.0),
        "swap_short": float(getattr(s_info, "swap_short", 0.0) or 0.0),
        "triple_swap_day": int(getattr(s_info, "swap_rollover3days", 3) or 3),
        "tick_size": tick_sz,
        "source": "mt5_terminal_live",
    }


@app.get("/history/deals", dependencies=[Depends(_verify_bridge_auth)])
def mt5_history_deals(since: str | None = None, limit: int = 50) -> dict[str, Any]:
    """Return recently closed MT5 deals paired by position_id (detects manual phone/terminal closes)."""
    mt5 = _load_mt5()
    now_utc = datetime.now(UTC)
    if since:
        try:
            since_dt = datetime.fromisoformat(since.replace("Z", "+00:00"))
        except ValueError:
            since_dt = now_utc - _HISTORY_LOOKBACK_DEFAULT
    else:
        since_dt = now_utc - timedelta(days=7)

    deals = list(mt5.history_deals_get(since_dt, now_utc) or [])
    entry_in_code = getattr(mt5, "DEAL_ENTRY_IN", 0)
    entry_out_codes = {
        getattr(mt5, "DEAL_ENTRY_OUT", 1),
        getattr(mt5, "DEAL_ENTRY_OUT_BY", 3),
    }
    buy_code = getattr(mt5, "DEAL_TYPE_BUY", 0)

    entries_by_pos: dict[int, Any] = {}
    for d in deals:
        pos_id = int(getattr(d, "position_id", 0) or 0)
        if pos_id > 0 and getattr(d, "entry", -1) == entry_in_code:
            entries_by_pos[pos_id] = d

    closed_items: list[dict[str, Any]] = []
    for d in deals:
        if getattr(d, "entry", -1) not in entry_out_codes:
            continue
        pos_id = int(getattr(d, "position_id", 0) or 0)
        in_deal = entries_by_pos.get(pos_id)
        sym_raw = str(getattr(d, "symbol", "EURUSD")).upper()
        canon, _, _ = canonicalize_broker_symbol(sym_raw)
        sym = canon or sym_raw
        deal_type = int(getattr(d, "type", 1))
        # An OUT deal of BUY closes a SELL trade; an OUT deal of SELL closes a BUY trade
        if in_deal is not None:
            orig_side = "buy" if int(getattr(in_deal, "type", 0)) == buy_code else "sell"
            entry_px = float(getattr(in_deal, "price", getattr(d, "price", 1.0)) or 1.0)
            opened_ts = datetime.fromtimestamp(int(getattr(in_deal, "time", 0)), tz=UTC)
            cid = str(getattr(in_deal, "comment", "") or f"mt5-pos-{pos_id}")
        else:
            orig_side = "sell" if deal_type == buy_code else "buy"
            entry_px = float(getattr(d, "price", 1.0) or 1.0)
            opened_ts = datetime.fromtimestamp(int(getattr(d, "time", 0)), tz=UTC)
            cid = str(getattr(d, "comment", "") or f"mt5-deal-{getattr(d, 'ticket', pos_id)}")

        exit_px = float(getattr(d, "price", entry_px) or entry_px)
        closed_ts = datetime.fromtimestamp(int(getattr(d, "time", 0)), tz=UTC)
        profit = float(getattr(d, "profit", 0.0) or 0.0)
        comm = abs(float(getattr(d, "commission", 0.0) or 0.0)) + abs(
            float(getattr(in_deal, "commission", 0.0) or 0.0) if in_deal else 0.0
        )
        swap = float(getattr(d, "swap", 0.0) or 0.0)
        net_pnl = round(profit - comm + swap, 2)
        closed_items.append(
            {
                "client_order_id": cid[:64],
                "symbol": sym,
                "side": orig_side,
                "strategy_id": "mt5_external",
                "strategy_version": "1.0.0",
                "volume_lots": max(0.00001, float(getattr(d, "volume", 0.01) or 0.01)),
                "entry_price": entry_px,
                "exit_price": exit_px,
                "opened_at": opened_ts.isoformat(),
                "closed_at": closed_ts.isoformat(),
                "close_reason": "broker_closed",
                "gross_pnl_usd": round(profit, 2),
                "commission_usd": round(comm, 2),
                "net_pnl_usd": net_pnl,
            }
        )
    return {"count": len(closed_items), "closed_trades": closed_items[-max(1, limit) :]}
