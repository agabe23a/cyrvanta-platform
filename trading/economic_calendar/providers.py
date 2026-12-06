"""Economic calendar provider adapters (Trading Economics, FMP, and transparent Demo Reference)."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from typing import Any

import httpx

from shared.utilities.logging import redact_secret_params
from shared.utilities.time_utils import ensure_utc, utc_now
from trading.economic_calendar.models import EconomicEvent, EconomicImpact, ReleaseStatus


class EconomicCalendarProvider(ABC):
    """Replaceable external economic calendar provider contract with caching & health state."""

    provider_name: str
    is_live_provider: bool = False

    def __init__(self, *, cache_ttl_seconds: int = 180) -> None:
        self._cache_ttl = cache_ttl_seconds
        self._cache_expires_at: float = 0.0
        self._cooldown_until: float = 0.0
        self._cached_events: list[EconomicEvent] = []
        self._request_count = 0
        self._last_error: str | None = None
        self._last_success_utc: datetime | None = None

    @abstractmethod
    def _fetch_raw(self, start_utc: datetime, end_utc: datetime) -> list[EconomicEvent]:
        """Retrieve events directly from the upstream provider."""

    def fetch_events(
        self,
        start_utc: datetime,
        end_utc: datetime,
        *,
        force_refresh: bool = False,
    ) -> list[EconomicEvent]:
        now_mono = time.monotonic()
        if not force_refresh and now_mono < self._cooldown_until:
            raise RuntimeError(self._last_error or f"{self.provider_name} in error backoff cooldown")
        if not force_refresh and self._cached_events and now_mono < self._cache_expires_at:
            return [
                e
                for e in self._cached_events
                if ensure_utc(start_utc) <= ensure_utc(e.scheduled_utc) <= ensure_utc(end_utc)
            ]
        try:
            self._request_count += 1
            events = self._fetch_raw(ensure_utc(start_utc), ensure_utc(end_utc))
            self._cached_events = events
            self._cache_expires_at = now_mono + self._cache_ttl
            self._cooldown_until = 0.0
            self._last_error = None
            self._last_success_utc = utc_now()
            return events
        except httpx.HTTPStatusError as exc:
            self._last_error = redact_secret_params(str(exc))
            if exc.response.status_code in (401, 402, 403, 429):
                self._cooldown_until = now_mono + 600.0
            raise
        except Exception as exc:
            self._last_error = redact_secret_params(str(exc))
            raise

    def health_status(self) -> dict[str, Any]:
        return {
            "provider": self.provider_name,
            "is_live_provider": self.is_live_provider,
            "healthy": self._last_error is None,
            "request_count": self._request_count,
            "last_success_utc": self._last_success_utc.isoformat() if self._last_success_utc else None,
            "last_error": self._last_error,
        }


class TradingEconomicsAdapter(EconomicCalendarProvider):
    """Trading Economics REST API adapter (requires paid commercial license for SaaS redistribution)."""

    provider_name = "trading_economics"
    is_live_provider = True

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://api.tradingeconomics.com",
        timeout_seconds: float = 10.0,
        cache_ttl_seconds: int = 300,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(cache_ttl_seconds=cache_ttl_seconds)
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout_seconds, transport=transport)

    def _fetch_raw(self, start_utc: datetime, end_utc: datetime) -> list[EconomicEvent]:
        d1 = start_utc.strftime("%Y-%m-%d")
        d2 = end_utc.strftime("%Y-%m-%d")
        url = f"{self._base_url}/calendar/country/All/{d1}/{d2}"
        resp = self._client.get(url, params={"c": self._api_key, "f": "json"})
        resp.raise_for_status()
        items = resp.json()
        events: list[EconomicEvent] = []
        for row in items:
            imp_num = int(row.get("Importance", 1) or 1)
            impact = (
                EconomicImpact.HIGH
                if imp_num >= 3
                else (EconomicImpact.MEDIUM if imp_num == 2 else EconomicImpact.LOW)
            )
            dt = ensure_utc(datetime.fromisoformat(str(row["Date"]).replace("Z", "+00:00")))
            actual = row.get("Actual") or None
            revised = row.get("Revised") or None
            status = (
                ReleaseStatus.REVISED
                if revised
                else (ReleaseStatus.RELEASED if actual else ReleaseStatus.SCHEDULED)
            )
            events.append(
                EconomicEvent(
                    event_id=f"te-{row.get('CalendarId', dt.timestamp())}",
                    title=str(row.get("Event", "Economic Release")),
                    country=str(row.get("Country", "Unknown")),
                    currency=str(row.get("Currency", "USD")).upper()[:3],
                    impact=impact,
                    impact_color=impact.ui_color,
                    scheduled_utc=dt,
                    actual=str(actual) if actual is not None else None,
                    previous=str(row.get("Previous")) if row.get("Previous") else None,
                    revised_previous=str(revised) if revised else None,
                    consensus=str(row.get("Forecast")) if row.get("Forecast") else None,
                    source=str(row.get("Source", "Trading Economics")),
                    release_status=status,
                    data_source=self.provider_name,
                    is_demo_reference=False,
                )
            )
        return events


class FMPCalendarAdapter(EconomicCalendarProvider):
    """Financial Modeling Prep Economic Calendar API adapter (commercial agreement required for SaaS)."""

    provider_name = "financial_modeling_prep"
    is_live_provider = True

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://financialmodelingprep.com/api/v3",
        timeout_seconds: float = 10.0,
        cache_ttl_seconds: int = 300,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(cache_ttl_seconds=cache_ttl_seconds)
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout_seconds, transport=transport)

    def _fetch_raw(self, start_utc: datetime, end_utc: datetime) -> list[EconomicEvent]:
        resp = self._client.get(
            f"{self._base_url}/economic_calendar",
            params={
                "from": start_utc.strftime("%Y-%m-%d"),
                "to": end_utc.strftime("%Y-%m-%d"),
                "apikey": self._api_key,
            },
        )
        resp.raise_for_status()
        items = resp.json()
        events: list[EconomicEvent] = []
        for idx, row in enumerate(items):
            raw_imp = str(row.get("impact", "Low")).lower()
            impact = (
                EconomicImpact.HIGH
                if "high" in raw_imp
                else (EconomicImpact.MEDIUM if "medium" in raw_imp else EconomicImpact.LOW)
            )
            dt = ensure_utc(datetime.fromisoformat(str(row["date"]).replace(" ", "T")))
            actual = row.get("actual")
            events.append(
                EconomicEvent(
                    event_id=f"fmp-{idx}-{int(dt.timestamp())}",
                    title=str(row.get("event", "Macro Event")),
                    country=str(row.get("country", "US")),
                    currency=str(row.get("currency", "USD")).upper()[:3],
                    impact=impact,
                    impact_color=impact.ui_color,
                    scheduled_utc=dt,
                    actual=str(actual) if actual is not None else None,
                    previous=str(row.get("previous")) if row.get("previous") is not None else None,
                    consensus=str(row.get("estimate")) if row.get("estimate") is not None else None,
                    source="Financial Modeling Prep",
                    release_status=ReleaseStatus.RELEASED if actual is not None else ReleaseStatus.SCHEDULED,
                    data_source=self.provider_name,
                    is_demo_reference=False,
                )
            )
        return events


class DemoReferenceCalendarProvider(EconomicCalendarProvider):
    """Transparent offline demonstration calendar used when no paid commercial API key is set."""

    provider_name = "demo_reference"
    is_live_provider = False

    def _fetch_raw(self, start_utc: datetime, end_utc: datetime) -> list[EconomicEvent]:
        anchor = utc_now().replace(minute=0, second=0, microsecond=0)
        templates = [
            (
                -2,
                "Eurozone Core CPI Flash (YoY)",
                "Euro Area",
                "EUR",
                EconomicImpact.HIGH,
                "2.7%",
                "2.8%",
                "2.7%",
                "2.7%",
                "Eurostat (Demo Ref)",
                ReleaseStatus.REVISED,
            ),
            (
                3,
                "US Consumer Price Index (CPI YoY)",
                "United States",
                "USD",
                EconomicImpact.HIGH,
                None,
                "2.6%",
                None,
                "2.5%",
                "US Bureau of Labor Statistics (Demo Ref)",
                ReleaseStatus.SCHEDULED,
            ),
            (
                6,
                "Federal Reserve Interest Rate Decision (FOMC)",
                "United States",
                "USD",
                EconomicImpact.HIGH,
                None,
                "4.50%",
                None,
                "4.25%",
                "Federal Reserve (Demo Ref)",
                ReleaseStatus.SCHEDULED,
            ),
            (
                22,
                "ECB Monetary Policy Rate Decision",
                "Euro Area",
                "EUR",
                EconomicImpact.HIGH,
                None,
                "3.15%",
                None,
                "3.00%",
                "European Central Bank (Demo Ref)",
                ReleaseStatus.SCHEDULED,
            ),
            (
                28,
                "UK Retail Sales (MoM)",
                "United Kingdom",
                "GBP",
                EconomicImpact.MEDIUM,
                None,
                "0.3%",
                None,
                "0.4%",
                "ONS (Demo Ref)",
                ReleaseStatus.SCHEDULED,
            ),
            (
                44,
                "Japan National Core CPI (YoY)",
                "Japan",
                "JPY",
                EconomicImpact.MEDIUM,
                None,
                "2.3%",
                None,
                "2.4%",
                "Statistics Bureau of Japan (Demo Ref)",
                ReleaseStatus.SCHEDULED,
            ),
            (
                52,
                "US Non-Farm Payrolls (NFP)",
                "United States",
                "USD",
                EconomicImpact.HIGH,
                None,
                "212K",
                "205K",
                "190K",
                "US Bureau of Labor Statistics (Demo Ref)",
                ReleaseStatus.SCHEDULED,
            ),
            (
                76,
                "Australia Employment Change",
                "Australia",
                "AUD",
                EconomicImpact.MEDIUM,
                None,
                "34.2K",
                None,
                "25.0K",
                "ABS (Demo Ref)",
                ReleaseStatus.SCHEDULED,
            ),
            (
                120,
                "Switzerland ZEW Expectations Survey",
                "Switzerland",
                "CHF",
                EconomicImpact.LOW,
                None,
                "-4.2",
                None,
                "-2.0",
                "UBS / CFA (Demo Ref)",
                ReleaseStatus.SCHEDULED,
            ),
            (
                192,
                "Canada CPI Inflation (YoY)",
                "Canada",
                "CAD",
                EconomicImpact.HIGH,
                None,
                "2.0%",
                None,
                "2.1%",
                "Statistics Canada (Demo Ref)",
                ReleaseStatus.SCHEDULED,
            ),
        ]

        events: list[EconomicEvent] = []
        for idx, (
            offset_h,
            title,
            country,
            currency,
            impact,
            actual,
            prev,
            rev_prev,
            cons,
            src,
            st,
        ) in enumerate(templates):
            dt = anchor + timedelta(hours=offset_h)
            if start_utc <= dt <= end_utc:
                events.append(
                    EconomicEvent(
                        event_id=f"demo-econ-{idx + 1}",
                        title=title,
                        country=country,
                        currency=currency,
                        impact=impact,
                        impact_color=impact.ui_color,
                        scheduled_utc=dt,
                        actual=actual,
                        previous=prev,
                        revised_previous=rev_prev,
                        consensus=cons,
                        source=src,
                        release_status=st,
                        data_source="demo_reference",
                        is_demo_reference=True,
                    )
                )
        return events


class FinanceCalendarAdapter(EconomicCalendarProvider):
    """FinanceCalendar REST API adapter (configurable endpoint + API key)."""

    provider_name = "finance_calendar"
    is_live_provider = True

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://api.financecalendar.io/v1",
        timeout_seconds: float = 8.0,
        cache_ttl_seconds: int = 300,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(cache_ttl_seconds=cache_ttl_seconds)
        self._api_key = api_key.strip()
        self._base_url = base_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout_seconds, transport=transport)

    def _fetch_raw(self, start_utc: datetime, end_utc: datetime) -> list[EconomicEvent]:
        resp = self._client.get(
            f"{self._base_url}/events",
            params={
                "from": start_utc.strftime("%Y-%m-%d"),
                "to": end_utc.strftime("%Y-%m-%d"),
            },
            headers={"Authorization": f"Bearer {self._api_key}"},
        )
        resp.raise_for_status()
        payload = resp.json()
        items = payload.get("events", payload) if isinstance(payload, dict) else payload
        events: list[EconomicEvent] = []
        for idx, row in enumerate(items or []):
            raw_imp = str(row.get("impact", "medium")).lower()
            impact = (
                EconomicImpact.HIGH
                if "high" in raw_imp or raw_imp == "3"
                else (EconomicImpact.MEDIUM if "med" in raw_imp or raw_imp == "2" else EconomicImpact.LOW)
            )
            dt = ensure_utc(
                datetime.fromisoformat(str(row.get("datetime") or row.get("date")).replace("Z", "+00:00"))
            )
            actual = row.get("actual")
            events.append(
                EconomicEvent(
                    event_id=f"fc-{row.get('id', idx)}",
                    title=str(row.get("title") or row.get("event") or "Macro Event"),
                    country=str(row.get("country", "US")),
                    currency=str(row.get("currency", "USD")).upper()[:3],
                    impact=impact,
                    impact_color=impact.ui_color,
                    scheduled_utc=dt,
                    actual=str(actual) if actual is not None else None,
                    previous=str(row.get("previous")) if row.get("previous") is not None else None,
                    consensus=str(row.get("forecast") or row.get("consensus"))
                    if (row.get("forecast") or row.get("consensus")) is not None
                    else None,
                    source="FinanceCalendar",
                    release_status=ReleaseStatus.RELEASED if actual is not None else ReleaseStatus.SCHEDULED,
                    data_source=self.provider_name,
                    is_demo_reference=False,
                )
            )
        return events


class FinnhubEconomicCalendarAdapter(EconomicCalendarProvider):
    """Finnhub Economic Calendar adapter (/api/v1/calendar/economic)."""

    provider_name = "finnhub_calendar"
    is_live_provider = True

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://finnhub.io/api/v1",
        timeout_seconds: float = 8.0,
        cache_ttl_seconds: int = 300,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(cache_ttl_seconds=cache_ttl_seconds)
        self._api_key = api_key.strip()
        self._base_url = base_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout_seconds, transport=transport)

    def _fetch_raw(self, start_utc: datetime, end_utc: datetime) -> list[EconomicEvent]:
        resp = self._client.get(
            f"{self._base_url}/calendar/economic",
            params={
                "from": start_utc.strftime("%Y-%m-%d"),
                "to": end_utc.strftime("%Y-%m-%d"),
                "token": self._api_key,
            },
        )
        resp.raise_for_status()
        rows = (resp.json() or {}).get("economicCalendar") or []
        events: list[EconomicEvent] = []
        for idx, row in enumerate(rows):
            raw_imp = str(row.get("impact", "low")).lower()
            impact = (
                EconomicImpact.HIGH
                if "high" in raw_imp
                else (EconomicImpact.MEDIUM if "medium" in raw_imp else EconomicImpact.LOW)
            )
            dt_str = str(row.get("time", "")).replace(" ", "T")
            if not dt_str:
                continue
            dt = ensure_utc(datetime.fromisoformat(dt_str))
            actual = row.get("actual")
            events.append(
                EconomicEvent(
                    event_id=f"fhcal-{idx}-{int(dt.timestamp())}",
                    title=str(row.get("event", "Economic Release")),
                    country=str(row.get("country", "US")),
                    currency=str(row.get("country", "USD")).upper()[:3],
                    impact=impact,
                    impact_color=impact.ui_color,
                    scheduled_utc=dt,
                    actual=str(actual) if actual is not None else None,
                    previous=str(row.get("prev")) if row.get("prev") is not None else None,
                    consensus=str(row.get("estimate")) if row.get("estimate") is not None else None,
                    source="Finnhub Economic Calendar",
                    release_status=ReleaseStatus.RELEASED if actual is not None else ReleaseStatus.SCHEDULED,
                    data_source=self.provider_name,
                    is_demo_reference=False,
                )
            )
        return events


class FREDMacroAdapter:
    """Federal Reserve Economic Data (FRED) official US macroeconomic indicators."""

    provider_name = "fred"
    CORE_SERIES: dict[str, tuple[str, str]] = {
        "FEDFUNDS": ("Effective Federal Funds Rate", "%"),
        "CPIAUCSL": ("US Consumer Price Index (CPI)", "Index"),
        "UNRATE": ("US Unemployment Rate", "%"),
        "DGS10": ("10-Year US Treasury Yield", "%"),
        "DEXUSEU": ("USD / EUR Spot Reference (Fed H.10)", "USD per EUR"),
    }

    def __init__(
        self,
        api_key: str = "",
        *,
        base_url: str = "https://api.stlouisfed.org/fred",
        timeout_seconds: float = 8.0,
        cache_ttl_seconds: int = 900,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self._base_url = base_url.rstrip("/")
        self._cache_ttl = cache_ttl_seconds
        self._cache_exp: float = 0.0
        self._cached: list[dict[str, Any]] = []
        self._last_error: str | None = None
        self._client = httpx.Client(timeout=timeout_seconds, transport=transport)

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    def fetch_macro_indicators(self) -> dict[str, Any]:
        if not self.is_configured:
            return {
                "provider": self.provider_name,
                "is_live": False,
                "configured": False,
                "indicators": [],
                "notice": (
                    "Set CYRVANTA_FRED_API_KEY in .env (free at fred.stlouisfed.org) "
                    "to load live Federal Reserve macro series."
                ),
            }
        now_m = time.monotonic()
        if self._cached and now_m < self._cache_exp:
            return {
                "provider": self.provider_name,
                "is_live": True,
                "configured": True,
                "from_cache": True,
                "indicators": self._cached,
            }
        indicators: list[dict[str, Any]] = []
        for series_id, (label, unit) in self.CORE_SERIES.items():
            try:
                resp = self._client.get(
                    f"{self._base_url}/series/observations",
                    params={
                        "series_id": series_id,
                        "api_key": self._api_key,
                        "file_type": "json",
                        "sort_order": "desc",
                        "limit": 2,
                    },
                )
                resp.raise_for_status()
                obs = [
                    o for o in (resp.json().get("observations") or []) if o.get("value") not in (None, ".")
                ]
                if obs:
                    latest = obs[0]
                    prev = obs[1] if len(obs) > 1 else None
                    indicators.append(
                        {
                            "series_id": series_id,
                            "title": label,
                            "unit": unit,
                            "value": latest["value"],
                            "previous": prev["value"] if prev else None,
                            "date": latest["date"],
                            "source": "Federal Reserve Bank of St. Louis (FRED)",
                        }
                    )
            except Exception as exc:
                self._last_error = redact_secret_params(str(exc))
        if indicators:
            self._cached = indicators
            self._cache_exp = now_m + self._cache_ttl
            self._last_error = None
        return {
            "provider": self.provider_name,
            "is_live": len(indicators) > 0,
            "configured": True,
            "from_cache": False,
            "indicators": indicators,
            "last_error": self._last_error,
        }

    def status_snapshot(self) -> dict[str, Any]:
        return {
            "provider": self.provider_name,
            "configured": self.is_configured,
            "keyless": False,
            "status": "unconfigured"
            if not self.is_configured
            else ("degraded" if self._last_error else "ready"),
            "last_error": self._last_error,
        }


class FairEconomyCalendarAdapter(EconomicCalendarProvider):
    """Keyless public weekly macroeconomic calendar JSON feed (ForexFactory CDN mirror)."""

    provider_name = "forexfactory_public"
    is_live_provider = True

    def __init__(
        self,
        *,
        base_url: str = "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
        timeout_seconds: float = 6.0,
        cache_ttl_seconds: int = 600,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(cache_ttl_seconds=cache_ttl_seconds)
        self._url = base_url
        self._client = httpx.Client(timeout=timeout_seconds, transport=transport)

    def _fetch_raw(self, start_utc: datetime, end_utc: datetime) -> list[EconomicEvent]:
        resp = self._client.get(self._url)
        resp.raise_for_status()
        rows = resp.json() or []
        events: list[EconomicEvent] = []
        for idx, row in enumerate(rows):
            dt_raw = str(row.get("date") or "").strip()
            if not dt_raw:
                continue
            dt = ensure_utc(datetime.fromisoformat(dt_raw))
            if not (start_utc <= dt <= end_utc):
                continue
            raw_imp = str(row.get("impact") or "Low").lower()
            if "holiday" in raw_imp or "low" in raw_imp:
                impact = EconomicImpact.LOW
            elif "medium" in raw_imp:
                impact = EconomicImpact.MEDIUM
            elif "high" in raw_imp:
                impact = EconomicImpact.HIGH
            else:
                impact = EconomicImpact.LOW
            ccy = str(row.get("country") or "USD").upper()[:3]
            forecast = str(row.get("forecast") or "").strip() or None
            previous = str(row.get("previous") or "").strip() or None
            events.append(
                EconomicEvent(
                    event_id=f"ffcal-{idx}-{int(dt.timestamp())}",
                    title=str(row.get("title") or "Macro Release"),
                    country=ccy,
                    currency=ccy,
                    impact=impact,
                    impact_color=impact.ui_color,
                    scheduled_utc=dt,
                    actual=None,
                    previous=previous,
                    consensus=forecast,
                    source="ForexFactory Weekly Feed",
                    release_status=ReleaseStatus.SCHEDULED,
                    data_source=self.provider_name,
                    is_demo_reference=False,
                )
            )
        if not events:
            raise ValueError("FairEconomy public calendar returned 0 events in requested window.")
        return events


class FailoverEconomicCalendarProvider(EconomicCalendarProvider):
    """Chains multiple live calendar providers with automatic failover to DemoReferenceCalendarProvider."""

    provider_name = "multi_provider_calendar_failover"
    is_live_provider = False

    def __init__(
        self,
        live_providers: list[EconomicCalendarProvider],
        fallback: DemoReferenceCalendarProvider | None = None,
    ) -> None:
        super().__init__(cache_ttl_seconds=180)
        self._live_providers = live_providers
        self._fallback = fallback or DemoReferenceCalendarProvider()
        self.active_provider_name: str = self._fallback.provider_name
        self.last_failovers: list[dict[str, str]] = []

    def _fetch_raw(self, start_utc: datetime, end_utc: datetime) -> list[EconomicEvent]:
        self.last_failovers = []
        for prov in self._live_providers:
            try:
                events = prov.fetch_events(start_utc, end_utc)
                self.active_provider_name = prov.provider_name
                self.is_live_provider = True
                return events
            except Exception as exc:
                self.last_failovers.append({"provider": prov.provider_name, "reason": str(exc)})
        self.active_provider_name = self._fallback.provider_name
        self.is_live_provider = False
        return self._fallback.fetch_events(start_utc, end_utc)

    def health_status(self) -> dict[str, Any]:
        base = super().health_status()
        base["is_live_provider"] = self.is_live_provider
        base["active_provider"] = self.active_provider_name
        base["failover_events"] = self.last_failovers
        base["upstream_providers"] = [p.health_status() for p in self._live_providers]
        return base
