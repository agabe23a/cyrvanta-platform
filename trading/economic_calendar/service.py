"""CYRVANTA Economic Intelligence Centre service: DST timezones, filters & event blackout windows."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from shared.constants.markets import ALL_CANONICAL_FOREX_PAIRS, get_instrument_spec
from shared.utilities.time_utils import ensure_utc, utc_now
from trading.economic_calendar.models import EconomicEvent, EconomicImpact
from trading.economic_calendar.providers import (
    DemoReferenceCalendarProvider,
    EconomicCalendarProvider,
)


def find_exposed_instruments(currency: str) -> list[str]:
    """Map an economic release currency to all canonical FX pairs exposed to that currency."""
    ccy = currency.upper()
    exposed = [sym for sym in ALL_CANONICAL_FOREX_PAIRS if ccy in (sym[:3], sym[3:])]
    if ccy == "USD":
        exposed.extend(["XAUUSD", "US500"])
    return exposed


class EconomicCalendarService:
    """High-level economic calendar manager with DST timezone conversion & Risk Engine blackouts."""

    def __init__(
        self,
        provider: EconomicCalendarProvider | None = None,
        *,
        pre_event_blackout_minutes: int = 15,
        post_event_blackout_minutes: int = 15,
    ) -> None:
        self.provider = provider or DemoReferenceCalendarProvider()
        self.pre_event_blackout_minutes = pre_event_blackout_minutes
        self.post_event_blackout_minutes = post_event_blackout_minutes

    def _resolve_tz(self, tz_name: str) -> tuple[ZoneInfo, str]:
        try:
            return ZoneInfo(tz_name), tz_name
        except (ZoneInfoNotFoundError, KeyError):
            return ZoneInfo("UTC"), "UTC"

    def get_calendar(
        self,
        *,
        horizon: str = "weekly",  # "daily" | "weekly" | "monthly"
        timezone_name: str = "UTC",
        country: str | None = None,
        currency: str | None = None,
        impact: EconomicImpact | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ref_now = ensure_utc(now) if now is not None else utc_now()
        days_map = {"daily": 1, "weekly": 7, "monthly": 30}
        span_days = days_map.get(horizon.lower(), 7)
        start_utc = ref_now - timedelta(hours=12)
        end_utc = ref_now + timedelta(days=span_days)

        tz, tz_label = self._resolve_tz(timezone_name)
        raw_events = self.provider.fetch_events(start_utc, end_utc)

        enriched: list[EconomicEvent] = []
        for ev in raw_events:
            if country and ev.country.lower() != country.lower():
                continue
            if currency and ev.currency.upper() != currency.upper():
                continue
            if impact and ev.impact != impact:
                continue

            sched = ensure_utc(ev.scheduled_utc)
            local_dt = sched.astimezone(tz)
            countdown = int((sched - ref_now).total_seconds())
            in_blackout = (
                ev.impact == EconomicImpact.HIGH
                and -self.post_event_blackout_minutes * 60
                <= countdown
                <= self.pre_event_blackout_minutes * 60
            )
            enriched.append(
                ev.model_copy(
                    update={
                        "local_time_iso": local_dt.isoformat(),
                        "timezone_display": tz_label,
                        "countdown_seconds": countdown,
                        "exposed_instruments": find_exposed_instruments(ev.currency),
                        "blackout_active": in_blackout,
                    }
                )
            )

        enriched.sort(key=lambda e: e.scheduled_utc)
        return {
            "horizon": horizon.lower(),
            "timezone": tz_label,
            "provider": self.provider.provider_name,
            "active_provider": getattr(self.provider, "active_provider_name", self.provider.provider_name),
            "is_live_provider": self.provider.is_live_provider,
            "failover_events": getattr(self.provider, "last_failovers", []),
            "blackout_window_minutes": {
                "pre_event": self.pre_event_blackout_minutes,
                "post_event": self.post_event_blackout_minutes,
            },
            "count": len(enriched),
            "events": [e.model_dump(mode="json") for e in enriched],
        }

    def get_active_blackout_events(
        self,
        symbol: str,
        *,
        now: datetime | None = None,
        pre_minutes: int | None = None,
        post_minutes: int | None = None,
    ) -> list[str]:
        """Return titles of HIGH-impact events currently inside the trading blackout window for `symbol`."""
        ref_now = ensure_utc(now) if now is not None else utc_now()
        pre = self.pre_event_blackout_minutes if pre_minutes is None else pre_minutes
        post = self.post_event_blackout_minutes if post_minutes is None else post_minutes

        spec = get_instrument_spec(symbol)
        relevant_ccys = {spec.base_currency, spec.quote_currency}
        events = self.provider.fetch_events(
            ref_now - timedelta(minutes=post + 5),
            ref_now + timedelta(minutes=pre + 5),
        )
        blocked: list[str] = []
        for ev in events:
            if ev.impact != EconomicImpact.HIGH or ev.currency.upper() not in relevant_ccys:
                continue
            delta_sec = (ensure_utc(ev.scheduled_utc) - ref_now).total_seconds()
            if -post * 60 <= delta_sec <= pre * 60:
                blocked.append(f"{ev.currency} {ev.title}")
        return blocked
