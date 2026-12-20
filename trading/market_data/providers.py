"""Multi-provider live market data adapters with token/quota protection, TTL caching & automatic failover.

Supported providers (all API keys stay strictly server-side):
- Twelve Data   (Live FX quotes & OHLCV time series)
- Finnhub       (Live FX quotes & candles)
- iTick         (Live FX quotes & klines)
- Alpha Vantage (Currency exchange rates & FX intraday OHLCV)
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from shared.constants.markets import Timeframe, get_instrument_spec
from shared.models.trading import OHLCVBar, Tick
from shared.utilities.logging import get_logger, redact_secret_params
from shared.utilities.time_utils import ensure_utc, utc_now

logger = get_logger(__name__)


class ProviderQuotaExhaustedError(RuntimeError):
    """Raised when a provider hits local token budget or upstream HTTP 429 / quota message."""


@dataclass
class ProviderBudget:
    max_per_minute: int
    max_per_day: int
    cooldown_seconds: int = 120


class ProviderQuotaGuard:
    """Prevents exhausting free/paid API tokens via rolling rate limits, TTL cache & circuit breakers."""

    def __init__(self, provider_name: str, budget: ProviderBudget, *, cache_ttl_seconds: int = 30) -> None:
        self.provider_name = provider_name
        self.budget = budget
        self.cache_ttl_seconds = cache_ttl_seconds
        self._minute_calls: deque[float] = deque()
        self._day_calls: deque[float] = deque()
        self._cooldown_until: float = 0.0
        self._cache: dict[str, tuple[float, Any]] = {}
        self._last_error: str | None = None
        self._last_success_utc: datetime | None = None
        self._total_calls: int = 0
        self._cache_hits: int = 0

    def get_cached(self, key: str) -> Any | None:
        item = self._cache.get(key)
        if item is None:
            return None
        exp, val = item
        if time.monotonic() < exp:
            self._cache_hits += 1
            return val
        self._cache.pop(key, None)
        return None

    def set_cached(self, key: str, val: Any, ttl_override: int | None = None) -> None:
        now_m = time.monotonic()
        if len(self._cache) >= 512:
            # Evict expired entries first, then oldest keys to bound memory
            expired = [k for k, (exp, _) in self._cache.items() if exp <= now_m]
            for k in expired:
                self._cache.pop(k, None)
            if len(self._cache) >= 512:
                for k in list(self._cache.keys())[:128]:
                    self._cache.pop(k, None)
        ttl = ttl_override if ttl_override is not None else self.cache_ttl_seconds
        self._cache[key] = (now_m + ttl, val)

    def _prune(self, now_mono: float) -> None:
        min_cut = now_mono - 60.0
        while self._minute_calls and self._minute_calls[0] < min_cut:
            self._minute_calls.popleft()
        day_cut = now_mono - 86400.0
        while self._day_calls and self._day_calls[0] < day_cut:
            self._day_calls.popleft()

    def can_call(self) -> tuple[bool, str | None]:
        now_mono = time.monotonic()
        self._prune(now_mono)
        if now_mono < self._cooldown_until:
            rem = int(self._cooldown_until - now_mono)
            return False, f"Circuit-breaker cooldown active ({rem}s remaining)."
        if len(self._minute_calls) >= self.budget.max_per_minute:
            return False, f"Per-minute token budget reached ({self.budget.max_per_minute}/min)."
        if len(self._day_calls) >= self.budget.max_per_day:
            return False, f"Daily token budget reached ({self.budget.max_per_day}/day)."
        return True, None

    def record_call(self) -> None:
        now_mono = time.monotonic()
        self._prune(now_mono)
        self._minute_calls.append(now_mono)
        self._day_calls.append(now_mono)
        self._total_calls += 1

    def record_success(self) -> None:
        self._last_error = None
        self._last_success_utc = utc_now()

    def trip_cooldown(self, reason: str, seconds: int | None = None) -> None:
        dur = seconds if seconds is not None else self.budget.cooldown_seconds
        self._cooldown_until = time.monotonic() + dur
        self._last_error = redact_secret_params(reason)

    def record_error(self, reason: str) -> None:
        self._last_error = redact_secret_params(reason)

    def snapshot(self, *, configured: bool, keyless: bool = False) -> dict[str, Any]:
        now_mono = time.monotonic()
        self._prune(now_mono)
        in_cooldown = now_mono < self._cooldown_until
        return {
            "provider": self.provider_name,
            "configured": configured or keyless,
            "keyless": keyless,
            "status": (
                "unconfigured"
                if not (configured or keyless)
                else ("cooldown" if in_cooldown else ("degraded" if self._last_error else "ready"))
            ),
            "minute_used": len(self._minute_calls),
            "minute_limit": self.budget.max_per_minute,
            "day_used": len(self._day_calls),
            "day_limit": self.budget.max_per_day,
            "cache_hits": self._cache_hits,
            "total_calls": self._total_calls,
            "cooldown_remaining_s": max(0, int(self._cooldown_until - now_mono)),
            "last_success_utc": self._last_success_utc.isoformat() if self._last_success_utc else None,
            "last_error": self._last_error,
        }


def _split_fx_pair(symbol: str) -> tuple[str, str]:
    clean = symbol.upper().replace("/", "").replace("_", "")
    if len(clean) >= 6:
        return clean[:3], clean[3:6]
    return "EUR", "USD"


def _synthetic_spread_half(symbol: str) -> float:
    try:
        spec = get_instrument_spec(symbol)
        return (spec.default_max_spread_pips * 0.25) * spec.pip_size
    except KeyError:
        return 0.00008


def _spec_tick_meta(symbol: str) -> tuple[float, int]:
    try:
        spec = get_instrument_spec(symbol)
        return spec.pip_size, spec.digits
    except KeyError:
        return (0.01, 3) if "JPY" in symbol.upper() else (0.0001, 5)


_TWELVEDATA_SYMBOL_MAP: dict[str, str] = {
    "XAUUSD": "XAU/USD",
    "XAGUSD": "XAG/USD",
    "XPTUSD": "XPT/USD",
    "XPDUSD": "XPD/USD",
    "BTCUSD": "BTC/USD",
    "ETHUSD": "ETH/USD",
    "SOLUSD": "SOL/USD",
    "XRPUSD": "XRP/USD",
    "ADAUSD": "ADA/USD",
    "AVAXUSD": "AVAX/USD",
    "LINKUSD": "LINK/USD",
    "DOTUSD": "DOT/USD",
    "LTCUSD": "LTC/USD",
    "DOGEUSD": "DOGE/USD",
    "BNBUSD": "BNB/USD",
    "USOIL": "WTI/USD",
    "WTICO": "WTI/USD",
    "UKOIL": "BRENT",
    "BRENT": "BRENT",
    "NGAS": "NG/USD",
    "US100": "NDX",
    "US500": "SPX",
    "US30": "DJI",
}

_FINNHUB_SYMBOL_MAP: dict[str, str] = {
    "XAUUSD": "OANDA:XAU_USD",
    "XAGUSD": "OANDA:XAG_USD",
    "US100": "OANDA:NAS100_USD",
    "US500": "OANDA:SPX500_USD",
    "US30": "OANDA:US30_USD",
    "DE40": "OANDA:DE30_EUR",
    "UK100": "OANDA:UK100_GBP",
    "JP225": "OANDA:JP225_USD",
    "USOIL": "OANDA:WTICO_USD",
    "UKOIL": "OANDA:BCO_USD",
    "BTCUSD": "BINANCE:BTCUSDT",
    "ETHUSD": "BINANCE:ETHUSDT",
    "SOLUSD": "BINANCE:SOLUSDT",
    "XRPUSD": "BINANCE:XRPUSDT",
}


def _to_twelvedata_symbol(symbol: str) -> str:
    clean = symbol.upper().replace("/", "").replace("_", "")
    if clean in _TWELVEDATA_SYMBOL_MAP:
        return _TWELVEDATA_SYMBOL_MAP[clean]
    base, quote = _split_fx_pair(clean)
    return f"{base}/{quote}"


def _to_finnhub_symbol(symbol: str) -> str:
    clean = symbol.upper().replace("/", "").replace("_", "")
    if clean in _FINNHUB_SYMBOL_MAP:
        return _FINNHUB_SYMBOL_MAP[clean]
    base, quote = _split_fx_pair(clean)
    return f"OANDA:{base}_{quote}"


class BaseExternalMarketProvider(ABC):
    provider_name: str
    requires_api_key: bool = True

    def __init__(
        self,
        api_key: str,
        *,
        budget: ProviderBudget,
        cache_ttl_seconds: int = 30,
        timeout_seconds: float = 8.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self.guard = ProviderQuotaGuard(self.provider_name, budget, cache_ttl_seconds=cache_ttl_seconds)
        self._client = httpx.Client(timeout=timeout_seconds, transport=transport)

    @property
    def is_configured(self) -> bool:
        return (not self.requires_api_key) or bool(self._api_key)

    @abstractmethod
    def _fetch_quote_raw(self, symbol: str) -> Tick:
        """Fetch live FX tick from upstream API."""

    @abstractmethod
    def _fetch_candles_raw(self, symbol: str, timeframe: Timeframe, limit: int) -> list[OHLCVBar]:
        """Fetch live OHLCV candles from upstream API."""

    def get_quote(self, symbol: str) -> tuple[Tick, bool]:
        sym = symbol.upper().replace("/", "")
        cache_key = f"quote:{sym}"
        cached = self.guard.get_cached(cache_key)
        if cached is not None:
            return cached, True

        ok, reason = self.guard.can_call()
        if not ok:
            raise ProviderQuotaExhaustedError(f"{self.provider_name}: {reason}")

        self.guard.record_call()
        try:
            tick = self._fetch_quote_raw(sym)
            self.guard.set_cached(cache_key, tick)
            self.guard.record_success()
            return tick, False
        except ProviderQuotaExhaustedError as exc:
            self.guard.trip_cooldown(str(exc))
            raise
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (402, 429):
                msg = f"HTTP {exc.response.status_code} rate/quota limit"
                self.guard.trip_cooldown(msg)
                raise ProviderQuotaExhaustedError(f"{self.provider_name}: {msg}") from exc
            self.guard.record_error(f"HTTP {exc.response.status_code}")
            raise
        except Exception as exc:
            self.guard.record_error(str(exc))
            raise

    def get_candles(self, symbol: str, timeframe: Timeframe, limit: int = 80) -> tuple[list[OHLCVBar], bool]:
        sym = symbol.upper().replace("/", "")
        cache_key = f"candles:{sym}:{timeframe.value}:{limit}"
        cached = self.guard.get_cached(cache_key)
        if cached is not None:
            return cached, True

        ok, reason = self.guard.can_call()
        if not ok:
            raise ProviderQuotaExhaustedError(f"{self.provider_name}: {reason}")

        self.guard.record_call()
        try:
            bars = self._fetch_candles_raw(sym, timeframe, limit)
            self.guard.set_cached(cache_key, bars, ttl_override=max(60, self.guard.cache_ttl_seconds))
            self.guard.record_success()
            return bars, False
        except ProviderQuotaExhaustedError as exc:
            self.guard.trip_cooldown(str(exc))
            raise
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (402, 429):
                msg = f"HTTP {exc.response.status_code} rate/quota limit"
                self.guard.trip_cooldown(msg)
                raise ProviderQuotaExhaustedError(f"{self.provider_name}: {msg}") from exc
            self.guard.record_error(f"HTTP {exc.response.status_code}")
            raise
        except Exception as exc:
            self.guard.record_error(str(exc))
            raise

    def status_snapshot(self) -> dict[str, Any]:
        return self.guard.snapshot(configured=self.is_configured, keyless=not self.requires_api_key)


class TwelveDataProvider(BaseExternalMarketProvider):
    """Twelve Data live Forex quotes & OHLC candles (free tier: 8 calls/min, 800/day)."""

    provider_name = "twelve_data"
    _TF_MAP = {
        Timeframe.M1: "1min",
        Timeframe.M5: "5min",
        Timeframe.M15: "15min",
        Timeframe.M30: "30min",
        Timeframe.H1: "1h",
        Timeframe.H4: "4h",
        Timeframe.D1: "1day",
    }

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://api.twelvedata.com",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(
            api_key,
            budget=ProviderBudget(max_per_minute=7, max_per_day=750, cooldown_seconds=75),
            cache_ttl_seconds=35,
            transport=transport,
        )
        self._base_url = base_url.rstrip("/")

    def _fetch_quote_raw(self, symbol: str) -> Tick:
        td_sym = _to_twelvedata_symbol(symbol)
        resp = self._client.get(
            f"{self._base_url}/price",
            params={"symbol": td_sym, "apikey": self._api_key},
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("code") == 429 or "credit" in str(data.get("message", "")).lower():
            raise ProviderQuotaExhaustedError(str(data.get("message", "Twelve Data quota exceeded")))
        if "price" not in data:
            raise ValueError(f"Twelve Data missing price: {data.get('message', 'unknown error')}")
        mid = float(data["price"])
        half = _synthetic_spread_half(symbol)
        pip_sz, digits = _spec_tick_meta(symbol)
        return Tick(
            symbol=symbol,
            bid=round(mid - half, digits),
            ask=round(mid + half, digits),
            pip_size=pip_sz,
            timestamp=utc_now(),
        )

    def _fetch_candles_raw(self, symbol: str, timeframe: Timeframe, limit: int) -> list[OHLCVBar]:
        td_sym = _to_twelvedata_symbol(symbol)
        interval = self._TF_MAP.get(timeframe, "15min")
        resp = self._client.get(
            f"{self._base_url}/time_series",
            params={
                "symbol": td_sym,
                "interval": interval,
                "outputsize": min(200, max(10, limit)),
                "apikey": self._api_key,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("code") == 429 or "credit" in str(data.get("message", "")).lower():
            raise ProviderQuotaExhaustedError(str(data.get("message", "Twelve Data quota exceeded")))
        values = data.get("values") or []
        bars: list[OHLCVBar] = []
        for row in reversed(values):
            ts = ensure_utc(datetime.fromisoformat(str(row["datetime"]).replace(" ", "T")))
            bars.append(
                OHLCVBar(
                    symbol=symbol,
                    timeframe=timeframe,
                    timestamp=ts,
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    volume=float(row.get("volume", 0.0) or 0.0),
                )
            )
        if not bars:
            raise ValueError("Twelve Data returned zero candles.")
        return bars


class FinnhubMarketProvider(BaseExternalMarketProvider):
    """Finnhub live FX quotes & candles (free tier: 60 calls/min)."""

    provider_name = "finnhub"
    _RES_MAP = {
        Timeframe.M1: "1",
        Timeframe.M5: "5",
        Timeframe.M15: "15",
        Timeframe.M30: "30",
        Timeframe.H1: "60",
        Timeframe.H4: "240",
        Timeframe.D1: "D",
    }

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://finnhub.io/api/v1",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(
            api_key,
            budget=ProviderBudget(max_per_minute=50, max_per_day=5000, cooldown_seconds=70),
            cache_ttl_seconds=25,
            transport=transport,
        )
        self._base_url = base_url.rstrip("/")

    def _fetch_quote_raw(self, symbol: str) -> Tick:
        fh_sym = _to_finnhub_symbol(symbol)
        resp = self._client.get(
            f"{self._base_url}/quote",
            params={"symbol": fh_sym, "token": self._api_key},
        )
        resp.raise_for_status()
        data = resp.json()
        if "error" in data and "limit" in str(data["error"]).lower():
            raise ProviderQuotaExhaustedError(str(data["error"]))
        price = float(data.get("c") or 0.0)
        if price <= 0:
            raise ValueError("Finnhub returned empty quote.")
        half = _synthetic_spread_half(symbol)
        pip_sz, digits = _spec_tick_meta(symbol)
        ts = datetime.fromtimestamp(int(data["t"]), tz=UTC) if data.get("t") else utc_now()
        return Tick(
            symbol=symbol,
            bid=round(price - half, digits),
            ask=round(price + half, digits),
            pip_size=pip_sz,
            timestamp=ts,
        )

    def _fetch_candles_raw(self, symbol: str, timeframe: Timeframe, limit: int) -> list[OHLCVBar]:
        fh_sym = _to_finnhub_symbol(symbol)
        res = self._RES_MAP.get(timeframe, "15")
        now_s = int(time.time())
        step_s = timeframe.minutes * 60
        from_s = now_s - (step_s * max(limit, 30) * 2)
        candle_endpoint = "crypto/candle" if fh_sym.startswith("BINANCE:") else "forex/candle"
        resp = self._client.get(
            f"{self._base_url}/{candle_endpoint}",
            params={
                "symbol": fh_sym,
                "resolution": res,
                "from": from_s,
                "to": now_s,
                "token": self._api_key,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("s") != "ok":
            raise ValueError(f"Finnhub candle status: {data.get('s', 'error')}")
        bars: list[OHLCVBar] = []
        for ts_i, o, h, lo, c, v in zip(
            data["t"],
            data["o"],
            data["h"],
            data["l"],
            data["c"],
            data.get("v", [0] * len(data["t"])),
            strict=False,
        ):
            bars.append(
                OHLCVBar(
                    symbol=symbol,
                    timeframe=timeframe,
                    timestamp=datetime.fromtimestamp(int(ts_i), tz=UTC),
                    open=float(o),
                    high=float(h),
                    low=float(lo),
                    close=float(c),
                    volume=float(v),
                )
            )
        return bars[-limit:]


class ITickMarketProvider(BaseExternalMarketProvider):
    """iTick Forex real-time quote & kline API adapter."""

    provider_name = "itick"
    _KTYPE_MAP = {
        Timeframe.M1: "1",
        Timeframe.M5: "2",
        Timeframe.M15: "3",
        Timeframe.M30: "4",
        Timeframe.H1: "5",
        Timeframe.H4: "7",
        Timeframe.D1: "8",
    }

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://api.itick.org",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(
            api_key,
            budget=ProviderBudget(max_per_minute=20, max_per_day=1500, cooldown_seconds=90),
            cache_ttl_seconds=30,
            transport=transport,
        )
        self._base_url = base_url.rstrip("/")

    def _fetch_quote_raw(self, symbol: str) -> Tick:
        resp = self._client.get(
            f"{self._base_url}/forex/quote",
            params={"region": "gb", "code": symbol},
            headers={"token": self._api_key, "accept": "application/json"},
        )
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("code") in (429, 1003):
            raise ProviderQuotaExhaustedError(str(payload.get("msg", "iTick quota exceeded")))
        row = payload.get("data") or {}
        price = float(row.get("ld") or row.get("p") or 0.0)
        if price <= 0:
            raise ValueError("iTick quote missing price.")
        bid = float(row.get("b") or (price - _synthetic_spread_half(symbol)))
        ask = float(row.get("a") or (price + _synthetic_spread_half(symbol)))
        pip_sz, digits = _spec_tick_meta(symbol)
        return Tick(
            symbol=symbol,
            bid=round(bid, digits),
            ask=round(ask, digits),
            pip_size=pip_sz,
            timestamp=utc_now(),
        )

    def _fetch_candles_raw(self, symbol: str, timeframe: Timeframe, limit: int) -> list[OHLCVBar]:
        ktype = self._KTYPE_MAP.get(timeframe, "3")
        resp = self._client.get(
            f"{self._base_url}/forex/kline",
            params={"region": "gb", "code": symbol, "kType": ktype, "limit": min(200, limit)},
            headers={"token": self._api_key, "accept": "application/json"},
        )
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("code") in (429, 1003):
            raise ProviderQuotaExhaustedError(str(payload.get("msg", "iTick quota exceeded")))
        rows = payload.get("data") or []
        bars: list[OHLCVBar] = []
        for r in rows:
            t_raw = int(r.get("t", 0))
            ts = datetime.fromtimestamp(t_raw / 1000.0 if t_raw > 1e11 else t_raw, tz=UTC)
            bars.append(
                OHLCVBar(
                    symbol=symbol,
                    timeframe=timeframe,
                    timestamp=ts,
                    open=float(r["o"]),
                    high=float(r["h"]),
                    low=float(r["l"]),
                    close=float(r["c"]),
                    volume=float(r.get("v", 0.0) or 0.0),
                )
            )
        if not bars:
            raise ValueError("iTick returned zero klines.")
        return bars[-limit:]


class AlphaVantageProvider(BaseExternalMarketProvider):
    """Alpha Vantage FX rates & intraday candles (conservative 20/day guard to protect free quota)."""

    provider_name = "alpha_vantage"
    _INT_MAP = {
        Timeframe.M1: "1min",
        Timeframe.M5: "5min",
        Timeframe.M15: "15min",
        Timeframe.M30: "30min",
        Timeframe.H1: "60min",
    }

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://www.alphavantage.co",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(
            api_key,
            budget=ProviderBudget(max_per_minute=4, max_per_day=24, cooldown_seconds=300),
            cache_ttl_seconds=180,
            transport=transport,
        )
        self._base_url = base_url.rstrip("/")

    def _fetch_quote_raw(self, symbol: str) -> Tick:
        base, quote = _split_fx_pair(symbol)
        resp = self._client.get(
            f"{self._base_url}/query",
            params={
                "function": "CURRENCY_EXCHANGE_RATE",
                "from_currency": base,
                "to_currency": quote,
                "apikey": self._api_key,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        if "Note" in data or "Information" in data:
            raise ProviderQuotaExhaustedError(str(data.get("Note") or data.get("Information")))
        blk = data.get("Realtime Currency Exchange Rate") or {}
        mid = float(blk.get("5. Exchange Rate") or 0.0)
        if mid <= 0:
            raise ValueError("Alpha Vantage missing exchange rate.")
        bid = float(blk.get("8. Bid Price") or (mid - _synthetic_spread_half(symbol)))
        ask = float(blk.get("9. Ask Price") or (mid + _synthetic_spread_half(symbol)))
        pip_sz, digits = _spec_tick_meta(symbol)
        return Tick(
            symbol=symbol,
            bid=round(bid, digits),
            ask=round(ask, digits),
            pip_size=pip_sz,
            timestamp=utc_now(),
        )

    def _fetch_candles_raw(self, symbol: str, timeframe: Timeframe, limit: int) -> list[OHLCVBar]:
        base, quote = _split_fx_pair(symbol)
        if timeframe == Timeframe.D1:
            params = {
                "function": "FX_DAILY",
                "from_symbol": base,
                "to_symbol": quote,
                "apikey": self._api_key,
            }
            series_key = "Time Series FX (Daily)"
        else:
            interval = self._INT_MAP.get(timeframe, "15min")
            params = {
                "function": "FX_INTRADAY",
                "from_symbol": base,
                "to_symbol": quote,
                "interval": interval,
                "apikey": self._api_key,
            }
            series_key = f"Time Series FX ({interval})"
        resp = self._client.get(f"{self._base_url}/query", params=params)
        resp.raise_for_status()
        data = resp.json()
        if "Note" in data or "Information" in data:
            raise ProviderQuotaExhaustedError(str(data.get("Note") or data.get("Information")))
        series = data.get(series_key) or {}
        bars: list[OHLCVBar] = []
        for ts_str, row in sorted(series.items()):
            ts = ensure_utc(datetime.fromisoformat(ts_str.replace(" ", "T")))
            bars.append(
                OHLCVBar(
                    symbol=symbol,
                    timeframe=timeframe,
                    timestamp=ts,
                    open=float(row["1. open"]),
                    high=float(row["2. high"]),
                    low=float(row["3. low"]),
                    close=float(row["4. close"]),
                    volume=0.0,
                )
            )
        if not bars:
            raise ValueError("Alpha Vantage returned empty FX series.")
        return bars[-limit:]


class MarketDataFailoverRouter:
    """Routes quote & candle requests across Twelve Data -> Finnhub -> iTick -> Alpha Vantage.

    Automatically fails over when a provider hits rate limits, daily quota, timeout, or error,
    and falls back gracefully to the workspace broker adapter without ever throwing unhandled 500s.
    """

    def __init__(self, providers: list[BaseExternalMarketProvider]) -> None:
        self.providers = providers

    def get_quote_with_failover(self, symbol: str) -> dict[str, Any]:
        failovers: list[dict[str, str]] = []
        for prov in self.providers:
            if not prov.is_configured:
                continue
            try:
                tick, cached = prov.get_quote(symbol)
                return {
                    "tick": tick,
                    "provider": prov.provider_name,
                    "is_live": True,
                    "from_cache": cached,
                    "failover_events": failovers,
                }
            except Exception as exc:
                logger.warning("Market quote failover from %s: %s", prov.provider_name, exc)
                failovers.append({"provider": prov.provider_name, "reason": str(exc)})
        return {
            "tick": None,
            "provider": "broker_fallback",
            "is_live": False,
            "from_cache": False,
            "failover_events": failovers,
        }

    def get_candles_with_failover(self, symbol: str, timeframe: Timeframe, limit: int = 80) -> dict[str, Any]:
        from trading.market_data.validator import DataValidator

        validator = DataValidator(max_single_bar_move_pct=25.0)
        failovers: list[dict[str, str]] = []
        for prov in self.providers:
            if not prov.is_configured:
                continue
            try:
                bars, cached = prov.get_candles(symbol, timeframe, limit)
                if bars:
                    # Deduplicate by timestamp & sort chronologically, then validate integrity (Foundation 8)
                    dedup = {b.timestamp: b for b in bars}
                    clean_bars = [dedup[ts] for ts in sorted(dedup.keys())]
                    validator.validate_bars(clean_bars, expected_timeframe=timeframe)
                    bars = clean_bars
                return {
                    "bars": bars,
                    "provider": prov.provider_name,
                    "is_live": True,
                    "from_cache": cached,
                    "failover_events": failovers,
                }
            except Exception as exc:
                logger.warning("Market candles failover from %s: %s", prov.provider_name, exc)
                failovers.append({"provider": prov.provider_name, "reason": str(exc)})
        return {
            "bars": [],
            "provider": "broker_fallback",
            "is_live": False,
            "from_cache": False,
            "failover_events": failovers,
        }

    def providers_status(self) -> list[dict[str, Any]]:
        return [p.status_snapshot() for p in self.providers]
