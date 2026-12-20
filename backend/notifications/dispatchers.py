"""External Notification & Alert Dispatchers: Telegram Bot, Discord Webhook & SMTP Email."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlparse

import httpx

from backend.config import Settings
from shared.utilities.logging import get_logger, redact_secret_params
from shared.utilities.time_utils import utc_now

logger = get_logger(__name__)

_ALLOWED_DISCORD_HOSTS: frozenset[str] = frozenset(
    {"discord.com", "discordapp.com", "canary.discord.com", "ptb.discord.com"}
)


class NotificationDispatcher:
    """Dispatches alerts cleanly to Telegram, Discord, or SMTP Email without ever leaking tokens."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._client = httpx.Client(timeout=6.0, transport=transport)

    def send_telegram(self, *, bot_token: str, chat_id: str, text: str) -> dict[str, Any]:
        if not bot_token.strip() or not chat_id.strip():
            return {"delivered": False, "channel": "telegram", "reason": "Missing bot_token or chat_id."}
        try:
            resp = self._client.post(
                f"https://api.telegram.org/bot{bot_token.strip()}/sendMessage",
                json={"chat_id": chat_id.strip(), "text": f"[CYRVANTA DEMO]\n{text}"},
            )
            ok = resp.status_code == 200 and bool(resp.json().get("ok", True))
            return {
                "delivered": ok,
                "channel": "telegram",
                "status_code": resp.status_code,
                "sent_at": utc_now().isoformat(),
            }
        except Exception as exc:
            safe_err = redact_secret_params(str(exc))
            logger.warning("Telegram dispatch failed: %s", safe_err)
            return {"delivered": False, "channel": "telegram", "reason": safe_err}

    def send_discord(self, *, webhook_url: str, text: str) -> dict[str, Any]:
        url = webhook_url.strip()
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if (
            parsed.scheme != "https"
            or parsed.username is not None
            or parsed.password is not None
            or host not in _ALLOWED_DISCORD_HOSTS
            or not parsed.path.startswith("/api/webhooks/")
        ):
            return {
                "delivered": False,
                "channel": "discord",
                "reason": "Invalid Discord webhook URL (must be https://discord.com/api/webhooks/...).",
            }
        try:
            resp = self._client.post(url, json={"content": f"**[CYRVANTA DEMO]** {text}"})
            return {
                "delivered": resp.status_code in (200, 204),
                "channel": "discord",
                "status_code": resp.status_code,
                "sent_at": utc_now().isoformat(),
            }
        except Exception as exc:
            logger.warning("Discord dispatch failed: %s", exc)
            return {"delivered": False, "channel": "discord", "reason": str(exc)}

    def send_email_smtp(self, *, to_email: str, subject: str, body: str) -> dict[str, Any]:
        if not self._settings or not self._settings.smtp_host.strip():
            return {
                "delivered": False,
                "channel": "email_smtp",
                "mode": "dry_run_unconfigured",
                "reason": "CYRVANTA_SMTP_HOST not configured in .env; logged locally without sending.",
            }
        try:
            msg = EmailMessage()
            msg["From"] = self._settings.smtp_from_email
            msg["To"] = to_email
            msg["Subject"] = f"[CYRVANTA] {subject}"
            msg.set_content(body)
            with smtplib.SMTP(self._settings.smtp_host, self._settings.smtp_port, timeout=8) as smtp:
                smtp.starttls()
                if self._settings.smtp_user and self._settings.smtp_password:
                    smtp.login(self._settings.smtp_user, self._settings.smtp_password)
                smtp.send_message(msg)
            return {"delivered": True, "channel": "email_smtp", "sent_at": utc_now().isoformat()}
        except Exception as exc:
            logger.warning("SMTP dispatch failed: %s", exc)
            return {"delivered": False, "channel": "email_smtp", "reason": str(exc)}
