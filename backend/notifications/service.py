"""Structured workspace notification dispatcher (extensible to email/webhook in Phase 7)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from shared.utilities.logging import get_logger
from shared.utilities.time_utils import utc_now

logger = get_logger(__name__)


class NotificationEvent(BaseModel):
    notification_id: str = Field(default_factory=lambda: str(uuid4()))
    workspace_id: str
    severity: str  # "info" | "warning" | "critical"
    category: str  # "risk" | "execution" | "reconciliation" | "security"
    title: str
    message: str
    created_at: datetime = Field(default_factory=utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)


class NotificationService:
    """In-memory notification queue with structured logging."""

    def __init__(self) -> None:
        self._events: list[NotificationEvent] = []

    def emit(
        self,
        *,
        workspace_id: str,
        severity: str,
        category: str,
        title: str,
        message: str,
        metadata: dict[str, Any] | None = None,
    ) -> NotificationEvent:
        event = NotificationEvent(
            workspace_id=workspace_id,
            severity=severity,
            category=category,
            title=title,
            message=message,
            metadata=metadata or {},
        )
        self._events.append(event)
        logger.info(
            "Workspace notification emitted",
            extra={
                "workspace_id": workspace_id,
                "severity": severity,
                "category": category,
                "title": title,
            },
        )
        return event

    def list_for_workspace(self, workspace_id: str, limit: int = 50) -> list[NotificationEvent]:
        filtered = [e for e in self._events if e.workspace_id == workspace_id]
        return list(reversed(filtered[-limit:]))
