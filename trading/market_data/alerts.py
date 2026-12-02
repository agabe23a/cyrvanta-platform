"""Live Price & Spread Condition Alert Engine."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import uuid4

from pydantic import BaseModel, Field

from shared.models.trading import Tick
from shared.utilities.time_utils import utc_now


class AlertCondition(StrEnum):
    PRICE_ABOVE = "price_above"
    PRICE_BELOW = "price_below"
    SPREAD_ABOVE = "spread_above"


class PriceAlert(BaseModel):
    alert_id: str = Field(default_factory=lambda: f"alt-{uuid4().hex[:10]}")
    workspace_id: str
    symbol: str
    condition: AlertCondition
    threshold: float = Field(gt=0)
    note: str = ""
    active: bool = True
    triggered: bool = False
    triggered_at: datetime | None = None
    triggered_value: float | None = None
    created_at: datetime = Field(default_factory=utc_now)


class PriceAlertEngine:
    """Evaluates trader-configured price & spread alerts against real broker ticks."""

    def __init__(self) -> None:
        self._alerts: dict[str, PriceAlert] = {}

    def create(
        self,
        *,
        workspace_id: str,
        symbol: str,
        condition: AlertCondition,
        threshold: float,
        note: str = "",
    ) -> PriceAlert:
        alert = PriceAlert(
            workspace_id=workspace_id,
            symbol=symbol.upper().replace("/", ""),
            condition=condition,
            threshold=threshold,
            note=note,
        )
        self._alerts[alert.alert_id] = alert
        return alert

    def delete(self, alert_id: str) -> bool:
        return self._alerts.pop(alert_id, None) is not None

    def list_alerts(self, workspace_id: str) -> list[PriceAlert]:
        return [a for a in reversed(list(self._alerts.values())) if a.workspace_id == workspace_id]

    def evaluate_tick(self, tick: Tick) -> list[PriceAlert]:
        newly_triggered: list[PriceAlert] = []
        for alert in self._alerts.values():
            if not alert.active or alert.triggered or alert.symbol != tick.symbol:
                continue
            hit = False
            observed = tick.mid
            if alert.condition == AlertCondition.PRICE_ABOVE and tick.mid >= alert.threshold:
                hit = True
            elif alert.condition == AlertCondition.PRICE_BELOW and tick.mid <= alert.threshold:
                hit = True
            elif alert.condition == AlertCondition.SPREAD_ABOVE and tick.spread_pips >= alert.threshold:
                hit = True
                observed = round(tick.spread_pips, 2)
            if hit:
                alert.triggered = True
                alert.active = False
                alert.triggered_at = utc_now()
                alert.triggered_value = observed
                newly_triggered.append(alert)
        return newly_triggered
