"""Economic calendar domain models and impact mappings."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class EconomicImpact(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @property
    def ui_color(self) -> str:
        return {
            EconomicImpact.LOW: "neutral",
            EconomicImpact.MEDIUM: "amber",
            EconomicImpact.HIGH: "red",
        }[self]


class ReleaseStatus(StrEnum):
    SCHEDULED = "scheduled"
    RELEASED = "released"
    REVISED = "revised"
    DELAYED = "delayed"


class EconomicEvent(BaseModel):
    """Normalized macroeconomic calendar event with timezone & instrument impact awareness."""

    event_id: str
    title: str
    country: str
    currency: str
    impact: EconomicImpact
    impact_color: str
    scheduled_utc: datetime
    local_time_iso: str = ""
    timezone_display: str = "UTC"
    countdown_seconds: int = 0
    actual: str | None = None
    previous: str | None = None
    revised_previous: str | None = None
    consensus: str | None = None
    source: str
    release_status: ReleaseStatus = ReleaseStatus.SCHEDULED
    exposed_instruments: list[str] = Field(default_factory=list)
    blackout_active: bool = False
    data_source: str = "demo_reference"
    is_demo_reference: bool = True
    caution_note: str = (
        "High-impact events increase volatility and spread widening; "
        "events do not guarantee predictable directional trades."
    )
