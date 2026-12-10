"""CYRVANTA News Intelligence module — strict separation of verified releases vs unverified headlines."""

from __future__ import annotations

import html
import re
import time
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

import httpx
from pydantic import BaseModel, Field

from shared.utilities.logging import get_logger
from shared.utilities.time_utils import utc_now
from trading.economic_calendar.service import find_exposed_instruments

logger = get_logger(__name__)

_TAG_RE = re.compile(r"<[^>]+>")
_LIST_BREAK_RE = re.compile(r"</(?:li|p|div|tr)>|<br\s*/?>", re.IGNORECASE)
_SPACE_RE = re.compile(r"\s+")


def _clean_news_text(raw: str, *, max_len: int = 440) -> str:
    """Strip HTML tags/entities from upstream wire feeds before truncating."""
    text = html.unescape(raw or "")
    text = _LIST_BREAK_RE.sub(" · ", text)
    text = _TAG_RE.sub(" ", text)
    text = _SPACE_RE.sub(" ", text).strip(" ·\t\r\n")
    if len(text) > max_len:
        trimmed = text[:max_len].rsplit(" ", 1)[0].rstrip(" ·,;:")
        return f"{trimmed}..." if trimmed else f"{text[:max_len]}..."
    return text


class NewsVerificationStatus(StrEnum):
    VERIFIED_OFFICIAL = "verified_official"
    EDITORIAL_REPORT = "editorial_report"
    UNVERIFIED_HEADLINE = "unverified_headline"


class NewsItem(BaseModel):
    news_id: str
    headline: str
    summary: str
    source: str
    url: str | None = None
    verification_status: NewsVerificationStatus
    published_utc: datetime
    currencies: list[str] = Field(default_factory=list)
    exposed_instruments: list[str] = Field(default_factory=list)
    impact_level: str = "medium"
    is_demo_reference: bool = True
    disclaimer: str = (
        "News items are informational only. Unverified headlines are NEVER treated as "
        "confirmed economic facts or autonomous trading triggers."
    )


class NewsIntelligenceService:
    """Delivers live Finnhub FX news (when configured) with graceful fallback & provenance tags."""

    def __init__(
        self,
        *,
        provider_name: str = "demo_reference",
        finnhub_api_key: str = "",
        finnhub_base_url: str = "https://finnhub.io/api/v1",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._finnhub_key = finnhub_api_key.strip()
        self._finnhub_base_url = finnhub_base_url.rstrip("/")
        self._client = httpx.Client(
            timeout=httpx.Timeout(3.5, connect=2.0),
            transport=transport,
        )
        self._cache_exp: float = 0.0
        self._err_cooldown_until: float = 0.0
        self._cached_live: list[NewsItem] = []
        self._last_error: str | None = None
        self.provider_name = "finnhub_news" if self._finnhub_key else provider_name
        self.is_live_provider = bool(self._finnhub_key)

    def _infer_currencies(self, text: str) -> list[str]:
        up = text.upper()
        found = [c for c in ("USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD") if c in up]
        if "FED" in up or "FOMC" in up or "DOLLAR" in up:
            if "USD" not in found:
                found.append("USD")
        if "ECB" in up or "EUROZONE" in up:
            if "EUR" not in found:
                found.append("EUR")
        if "BOJ" in up or "YEN" in up:
            if "JPY" not in found:
                found.append("JPY")
        if "BOE" in up or "POUND" in up or "STERLING" in up:
            if "GBP" not in found:
                found.append("GBP")
        return found or ["USD", "EUR"]

    def _fetch_finnhub_news(self) -> list[NewsItem]:
        now_m = time.monotonic()
        if self._cached_live and now_m < self._cache_exp:
            return self._cached_live
        if now_m < self._err_cooldown_until:
            return self._cached_live
        try:
            resp = self._client.get(
                f"{self._finnhub_base_url}/news",
                params={"category": "forex", "token": self._finnhub_key},
            )
            resp.raise_for_status()
        except Exception:
            self._err_cooldown_until = time.monotonic() + 90.0
            raise
        rows = resp.json() or []
        items: list[NewsItem] = []
        official_sources = {"reuters", "bloomberg", "federal reserve", "ecb", "imf", "wsj"}
        for row in rows[:20]:
            headline = _clean_news_text(str(row.get("headline", "")), max_len=240)
            if not headline:
                continue
            summary = _clean_news_text(str(row.get("summary", "")), max_len=440) or headline
            raw_url = str(row.get("url") or "").strip()
            safe_url = raw_url if raw_url.startswith(("https://", "http://")) else None
            source = str(row.get("source", "Finnhub Wire")).strip() or "Finnhub Wire"
            ccys = self._infer_currencies(f"{headline} {summary}")
            ver = (
                NewsVerificationStatus.EDITORIAL_REPORT
                if any(s in source.lower() for s in official_sources)
                else NewsVerificationStatus.UNVERIFIED_HEADLINE
            )
            pub_ts = int(row.get("datetime") or time.time())
            items.append(
                NewsItem(
                    news_id=f"fh-news-{row.get('id', pub_ts)}",
                    headline=headline,
                    summary=summary,
                    source=source,
                    url=safe_url,
                    verification_status=ver,
                    published_utc=datetime.fromtimestamp(pub_ts, tz=UTC),
                    currencies=ccys,
                    exposed_instruments=find_exposed_instruments(ccys[0])[:6],
                    impact_level="high"
                    if any(k in headline.lower() for k in ("cpi", "fed", "ecb", "rate", "nfp"))
                    else "medium",
                    is_demo_reference=False,
                )
            )
        if items:
            self._cached_live = items
            self._cache_exp = now_m + 180.0
            self._last_error = None
        return items

    def list_news(
        self,
        *,
        currency: str | None = None,
        verification_status: NewsVerificationStatus | None = None,
    ) -> dict[str, Any]:
        active_provider = "demo_reference"
        is_live = False
        failover_note: str | None = None
        items: list[NewsItem] = []

        if self._finnhub_key:
            try:
                items = self._fetch_finnhub_news()
                if items:
                    active_provider = "finnhub_news"
                    is_live = True
            except Exception as exc:
                self._last_error = str(exc)
                failover_note = f"Finnhub news fallback engaged: {exc}"
                logger.warning(failover_note)

        if not items:
            now = utc_now()
            items = [
                NewsItem(
                    news_id="news-demo-1",
                    headline="Federal Reserve minutes highlight data-dependent policy trajectory",
                    summary=(
                        "Officials emphasized monitoring core inflation persistence and labor "
                        "market cooling before additional rate adjustments."
                    ),
                    source="Federal Reserve Press Release (Demo Ref)",
                    verification_status=NewsVerificationStatus.VERIFIED_OFFICIAL,
                    published_utc=now - timedelta(hours=1, minutes=20),
                    currencies=["USD"],
                    exposed_instruments=find_exposed_instruments("USD")[:8],
                    impact_level="high",
                    is_demo_reference=True,
                ),
                NewsItem(
                    news_id="news-demo-2",
                    headline="ECB policymakers weigh services inflation against Eurozone growth",
                    summary=(
                        "Governing Council commentary noted balanced risks across Eurozone "
                        "industrial output and wage disinflation."
                    ),
                    source="European Central Bank Bulletin (Demo Ref)",
                    verification_status=NewsVerificationStatus.VERIFIED_OFFICIAL,
                    published_utc=now - timedelta(hours=3, minutes=5),
                    currencies=["EUR"],
                    exposed_instruments=find_exposed_instruments("EUR")[:8],
                    impact_level="high",
                    is_demo_reference=True,
                ),
                NewsItem(
                    news_id="news-demo-3",
                    headline="Bank of Japan yen volatility commentary monitored across Tokyo session",
                    summary=(
                        "Market desks observed heightened intraday sensitivity in JPY crosses "
                        "ahead of Tokyo CPI figures."
                    ),
                    source="Macro Desk Wire (Demo Ref)",
                    verification_status=NewsVerificationStatus.EDITORIAL_REPORT,
                    published_utc=now - timedelta(hours=4, minutes=45),
                    currencies=["JPY"],
                    exposed_instruments=find_exposed_instruments("JPY")[:8],
                    impact_level="medium",
                    is_demo_reference=True,
                ),
                NewsItem(
                    news_id="news-demo-4",
                    headline="Unconfirmed market rumor regarding sovereign FX reserve rebalancing",
                    summary=(
                        "Circulating wire chatter without official central bank confirmation. "
                        "Flagged as unverified and excluded from deterministic rules."
                    ),
                    source="Unverified Wire Feed (Demo Ref)",
                    verification_status=NewsVerificationStatus.UNVERIFIED_HEADLINE,
                    published_utc=now - timedelta(minutes=35),
                    currencies=["EUR", "USD"],
                    exposed_instruments=["EURUSD", "EURGBP", "USDCHF"],
                    impact_level="low",
                    is_demo_reference=True,
                ),
            ]

        if currency:
            ccy = currency.upper()
            items = [i for i in items if ccy in i.currencies]
        if verification_status:
            items = [i for i in items if i.verification_status == verification_status]

        return {
            "provider": active_provider,
            "is_live_provider": is_live,
            "failover_note": failover_note,
            "count": len(items),
            "items": [i.model_dump(mode="json") for i in items],
        }
