"""Structured JSON logging with automatic sensitive-field redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

SENSITIVE_KEY_FRAGMENTS = (
    "password",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "credential",
    "private_key",
    "encrypted_credentials",
)


_URL_SECRET_RE = re.compile(
    r"([?&](?:apikey|api_key|token|auth_token|auth-token|key|secret|password|c)=)([^&\s'\"]+)",
    re.IGNORECASE,
)
_TELEGRAM_BOT_PATH_RE = re.compile(r"(/bot)([^/\s'\"]+)(/)", re.IGNORECASE)


def redact_secret_params(text: str) -> str:
    """Redact API keys, tokens, Telegram bot tokens, and secrets embedded in HTTP error/URL strings."""
    if not text:
        return text
    redacted = _URL_SECRET_RE.sub(r"\1***REDACTED***", str(text))
    return _TELEGRAM_BOT_PATH_RE.sub(r"\1***REDACTED***\3", redacted)


def scrub_sensitive_data(payload: Any) -> Any:
    """Recursively mask any sensitive key values before emitting logs."""
    if isinstance(payload, dict):
        sanitized: dict[str, Any] = {}
        for key, value in payload.items():
            lower_key = str(key).lower()
            if any(fragment in lower_key for fragment in SENSITIVE_KEY_FRAGMENTS):
                sanitized[str(key)] = "***REDACTED***"
            else:
                sanitized[str(key)] = scrub_sensitive_data(value)
        return sanitized
    if isinstance(payload, list):
        return [scrub_sensitive_data(item) for item in payload]
    return payload


class JsonFormatter(logging.Formatter):
    """Formats log records as single-line structured JSON with secret scrubbing."""

    STANDARD_ATTRS = frozenset(
        {
            "name",
            "msg",
            "args",
            "levelname",
            "levelno",
            "pathname",
            "filename",
            "module",
            "exc_info",
            "exc_text",
            "stack_info",
            "lineno",
            "funcName",
            "created",
            "msecs",
            "relativeCreated",
            "thread",
            "threadName",
            "processName",
            "process",
            "taskName",
        }
    )

    def format(self, record: logging.LogRecord) -> str:
        log_entry: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secret_params(record.getMessage()),
        }
        extras = {
            k: v for k, v in record.__dict__.items() if k not in self.STANDARD_ATTRS and not k.startswith("_")
        }
        if extras:
            log_entry["context"] = scrub_sensitive_data(extras)
        if record.exc_info:
            log_entry["exception"] = redact_secret_params(self.formatException(record.exc_info))
        return json.dumps(log_entry, default=str)


def configure_logging(level: str = "INFO", log_format: str = "json") -> None:
    """Configure root logger for CYRVANTA services."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.handlers.clear()

    handler = logging.StreamHandler(sys.stdout)
    if log_format.lower() == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"))
    root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
