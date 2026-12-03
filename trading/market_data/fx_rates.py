"""Real-time FX Rate & Currency Converter Router: Frankfurter (Keyless ECB) + ExchangeRate-API."""

from __future__ import annotations

from typing import Any

import httpx

from shared.utilities.logging import get_logger
from shared.utilities.time_utils import utc_now
from trading.market_data.providers import (
    ProviderBudget,
    ProviderQuotaExhaustedError,
    ProviderQuotaGuard,
)

logger = get_logger(__name__)

# Transparent offline fallback matrix ONLY used when external network is unreachable (clearly labeled!)
_OFFLINE_USD_RATES: dict[str, float] = {
    "USD": 1.0,
    "EUR": 0.9215,
    "GBP": 0.7895,
    "JPY": 150.25,
    "CHF": 0.8810,
    "CAD": 1.3620,
    "AUD": 1.5240,
    "NZD": 1.6510,
    "KES": 129.20,
    "ZAR": 18.15,
    "SGD": 1.3410,
    "MXN": 17.25,
}


class FrankfurterProvider:
    """Frankfurter API (ECB reference FX rates) — NO API KEY REQUIRED."""

    provider_name = "frankfurter"

    def __init__(
        self,
        *,
        base_url: str = "https://api.frankfurter.app",
        timeout_seconds: float = 6.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout_seconds, transport=transport)
        self.guard = ProviderQuotaGuard(
            self.provider_name,
            ProviderBudget(max_per_minute=25, max_per_day=3000, cooldown_seconds=60),
            cache_ttl_seconds=300,
        )

    def fetch_rates(self, base_currency: str) -> tuple[dict[str, float], bool]:
        base = base_currency.upper()
        key = f"rates:{base}"
        cached = self.guard.get_cached(key)
        if cached is not None:
            return cached, True

        ok, reason = self.guard.can_call()
        if not ok:
            raise ProviderQuotaExhaustedError(f"frankfurter: {reason}")
        self.guard.record_call()
        try:
            resp = self._client.get(f"{self._base_url}/latest", params={"from": base})
            if resp.status_code == 429:
                self.guard.trip_cooldown("HTTP 429 rate limit")
                raise ProviderQuotaExhaustedError("Frankfurter HTTP 429")
            resp.raise_for_status()
            data = resp.json()
            rates = {k.upper(): float(v) for k, v in (data.get("rates") or {}).items()}
            rates[base] = 1.0
            self.guard.set_cached(key, rates)
            self.guard.record_success()
            return rates, False
        except Exception as exc:
            self.guard.record_error(str(exc))
            raise

    def status_snapshot(self) -> dict[str, Any]:
        return self.guard.snapshot(configured=True, keyless=True)


class ExchangeRateAPIProvider:
    """ExchangeRate-API adapter: works KEYLESS on open.er-api.com OR keyed on v6.exchangerate-api.com."""

    provider_name = "exchangerate_api"

    def __init__(
        self,
        api_key: str = "",
        *,
        timeout_seconds: float = 6.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self._client = httpx.Client(timeout=timeout_seconds, transport=transport)
        self.guard = ProviderQuotaGuard(
            self.provider_name,
            ProviderBudget(max_per_minute=15, max_per_day=1200, cooldown_seconds=120),
            cache_ttl_seconds=600,
        )

    def fetch_rates(self, base_currency: str) -> tuple[dict[str, float], bool]:
        base = base_currency.upper()
        key = f"rates:{base}"
        cached = self.guard.get_cached(key)
        if cached is not None:
            return cached, True

        ok, reason = self.guard.can_call()
        if not ok:
            raise ProviderQuotaExhaustedError(f"exchangerate_api: {reason}")
        self.guard.record_call()
        url = (
            f"https://v6.exchangerate-api.com/v6/{self._api_key}/latest/{base}"
            if self._api_key
            else f"https://open.er-api.com/v6/latest/{base}"
        )
        try:
            resp = self._client.get(url)
            if resp.status_code == 429:
                self.guard.trip_cooldown("HTTP 429 rate limit")
                raise ProviderQuotaExhaustedError("ExchangeRate-API HTTP 429")
            resp.raise_for_status()
            data = resp.json()
            if data.get("result") == "error":
                err_type = str(data.get("error-type", "unknown"))
                if "quota" in err_type:
                    self.guard.trip_cooldown(err_type)
                    raise ProviderQuotaExhaustedError(err_type)
                raise ValueError(f"ExchangeRate-API error: {err_type}")
            raw_rates = data.get("conversion_rates") or data.get("rates") or {}
            rates = {k.upper(): float(v) for k, v in raw_rates.items()}
            rates[base] = 1.0
            self.guard.set_cached(key, rates)
            self.guard.record_success()
            return rates, False
        except Exception as exc:
            self.guard.record_error(str(exc))
            raise

    def status_snapshot(self) -> dict[str, Any]:
        return self.guard.snapshot(configured=True, keyless=not bool(self._api_key))


class FXConverterRouter:
    """Failover FX converter: Frankfurter (keyless) -> ExchangeRate-API (keyless/keyed) -> offline ref."""

    def __init__(
        self,
        *,
        frankfurter: FrankfurterProvider | None = None,
        exchangerate_api: ExchangeRateAPIProvider | None = None,
    ) -> None:
        self.frankfurter = frankfurter or FrankfurterProvider()
        self.exchangerate_api = exchangerate_api or ExchangeRateAPIProvider()

    def get_rates(self, base_currency: str = "USD") -> dict[str, Any]:
        base = base_currency.upper()
        failovers: list[dict[str, str]] = []
        for prov in (self.frankfurter, self.exchangerate_api):
            try:
                rates, cached = prov.fetch_rates(base)
                return {
                    "base": base,
                    "provider": prov.provider_name,
                    "is_live": True,
                    "from_cache": cached,
                    "rates": rates,
                    "failover_events": failovers,
                    "fetched_at": utc_now().isoformat(),
                }
            except Exception as exc:
                logger.debug("FX rates failover from %s: %s", prov.provider_name, exc)
                failovers.append({"provider": prov.provider_name, "reason": str(exc)})

        # Honest transparent offline reference cross-rates if offline/sandboxed
        base_usd = _OFFLINE_USD_RATES.get(base, 1.0)
        rates = {ccy: round(val / base_usd, 6) for ccy, val in _OFFLINE_USD_RATES.items()}
        return {
            "base": base,
            "provider": "offline_reference_fallback",
            "is_live": False,
            "from_cache": False,
            "rates": rates,
            "failover_events": failovers,
            "fetched_at": utc_now().isoformat(),
            "notice": "External FX rate APIs unreachable; showing transparent offline reference cross-rates.",
        }

    def convert(self, amount: float, from_currency: str, to_currency: str) -> dict[str, Any]:
        src = from_currency.upper()
        dst = to_currency.upper()
        bundle = self.get_rates(src)
        rate = bundle["rates"].get(dst)
        if rate is None:
            raise ValueError(f"Unsupported target currency '{dst}' for base '{src}'.")
        return {
            "amount": amount,
            "from_currency": src,
            "to_currency": dst,
            "rate": round(float(rate), 6),
            "converted_amount": round(amount * float(rate), 4),
            "provider": bundle["provider"],
            "is_live": bundle["is_live"],
            "from_cache": bundle["from_cache"],
            "failover_events": bundle["failover_events"],
            "fetched_at": bundle["fetched_at"],
        }

    def providers_status(self) -> list[dict[str, Any]]:
        return [self.frankfurter.status_snapshot(), self.exchangerate_api.status_snapshot()]
