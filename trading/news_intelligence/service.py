"""CYRVANTA News Intelligence module — strict separation of verified releases vs unverified headlines."""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from shared.utilities.time_utils import utc_now
from trading.economic_calendar.service import find_exposed_instruments


class NewsVerificationStatus(StrEnum):
    VERIFIED_OFFICIAL = "verified_official"
    EDITORIAL_REPORT = "editorial_report"
    UNVERIFIED_HEADLINE = "unverified_headline"


class NewsItem(BaseModel):
    news_id: str
    headline: str
    summary: str
    source: str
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
    """Delivers source-verified macro news items with transparent provider provenance."""

    def __init__(self, *, provider_name: str = "demo_reference") -> None:
        self.provider_name = provider_name
        self.is_live_provider = provider_name != "demo_reference"

    def list_news(
        self,
        *,
        currency: str | None = None,
        verification_status: NewsVerificationStatus | None = None,
    ) -> dict[str, Any]:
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
            "provider": self.provider_name,
            "is_live_provider": self.is_live_provider,
            "count": len(items),
            "items": [i.model_dump(mode="json") for i in items],
        }
