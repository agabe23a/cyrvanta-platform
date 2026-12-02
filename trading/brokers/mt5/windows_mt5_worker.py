"""Isolated Windows MetaTrader 5 Execution Worker Service.

Run ONLY on a Windows host with MetaTrader 5 terminal installed and logged into a DEMO account:
    uvicorn trading.brokers.mt5.windows_mt5_worker:app --host 127.0.0.1 --port 8700

On Linux hosts, importing this module does NOT import `MetaTrader5`; runtime endpoints fail
safely with HTTP 503 if invoked outside Windows.
"""

from __future__ import annotations

import os
import sys
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, status

app = FastAPI(title="CYRVANTA Windows MT5 Execution Bridge", version="0.1.0")

_BRIDGE_API_KEY = os.getenv("CYRVANTA_MT5_BRIDGE_API_KEY", "")
_DEMO_ONLY_ENFORCED = os.getenv("CYRVANTA_MT5_DEMO_ONLY_ENFORCED", "true").lower() == "true"


def _verify_bridge_auth(x_cyrvanta_bridge_key: str = Header(default="")) -> None:
    if not _BRIDGE_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="MT5 bridge API key is not configured.",
        )
    if x_cyrvanta_bridge_key != _BRIDGE_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid MT5 bridge API key.",
        )


def _load_mt5() -> Any:
    if sys.platform != "win32":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="MetaTrader5 Python library requires a Windows MT5 terminal host.",
        )
    try:
        import MetaTrader5 as mt5  # type: ignore[import-not-found]
    except ImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="MetaTrader5 package is not installed in this Windows environment.",
        ) from exc

    if not mt5.initialize():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"MT5 terminal initialization failed: {mt5.last_error()}",
        )

    info = mt5.account_info()
    if info is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="MT5 account info unavailable; ensure terminal is logged into a DEMO account.",
        )
    if _DEMO_ONLY_ENFORCED and info.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
        mt5.shutdown()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Live MT5 account detected while DEMO-ONLY enforcement is active. Blocked.",
        )
    return mt5


@app.get("/health", dependencies=[Depends(_verify_bridge_auth)])
def mt5_health() -> dict[str, Any]:
    mt5 = _load_mt5()
    info = mt5.account_info()
    return {
        "terminal_connected": True,
        "is_demo_account": bool(info.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO),
        "platform": sys.platform,
    }


@app.get("/account", dependencies=[Depends(_verify_bridge_auth)])
def mt5_account() -> dict[str, Any]:
    mt5 = _load_mt5()
    info = mt5.account_info()
    return {
        "environment": "demo" if info.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO else "live",
        "balance_usd": float(info.balance),
        "equity_usd": float(info.equity),
        "margin_used_usd": float(info.margin),
        "free_margin_usd": float(info.margin_free),
        "start_of_day_equity_usd": float(info.balance),
        "high_water_mark_equity_usd": max(float(info.balance), float(info.equity)),
        "daily_realized_pnl_usd": 0.0,
        "daily_unrealized_pnl_usd": float(info.profit),
        "open_positions_count": int(mt5.positions_total() or 0),
    }


@app.get("/ticks/{symbol}", dependencies=[Depends(_verify_bridge_auth)])
def mt5_tick(symbol: str) -> dict[str, Any]:
    mt5 = _load_mt5()
    tick = mt5.symbol_info_tick(symbol.upper())
    if tick is None:
        raise HTTPException(status_code=404, detail=f"Tick unavailable for {symbol}")
    from datetime import UTC, datetime

    return {
        "symbol": symbol.upper(),
        "timestamp": datetime.fromtimestamp(tick.time, tz=UTC).isoformat(),
        "bid": float(tick.bid),
        "ask": float(tick.ask),
        "pip_size": 0.0001 if "JPY" not in symbol.upper() else 0.01,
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
