"""Domain exception hierarchy for the CYRVANTA platform."""

from __future__ import annotations

from typing import Any


class CyrvantaError(Exception):
    """Base exception for all CYRVANTA platform errors."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "CYRVANTA_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details or {}


class ConfigurationError(CyrvantaError):
    """Raised when environment or runtime configuration is invalid or unsafe."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="CONFIGURATION_ERROR", details=details)


class DataValidationError(CyrvantaError):
    """Raised when market data fails structural or sanity validation."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="DATA_VALIDATION_ERROR", details=details)


class StaleDataError(DataValidationError):
    """Raised when market data exceeds the maximum permissible staleness age."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        CyrvantaError.__init__(self, message, code="STALE_MARKET_DATA", details=details)


class RiskViolationError(CyrvantaError):
    """Raised when an order violates a deterministic risk control."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "RISK_VIOLATION",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, code=code, details=details)


class EmergencyStopActiveError(RiskViolationError):
    """Raised when execution is attempted while Emergency Stop is engaged."""

    def __init__(self, message: str = "Emergency Stop is active; trading is halted.") -> None:
        super().__init__(message, code="EMERGENCY_STOP_ACTIVE")


class LiveTradingBlockedError(RiskViolationError):
    """Raised when live execution is attempted without explicit production authorization."""

    def __init__(
        self,
        message: str = "Live real-money trading is blocked. Demo environment only.",
    ) -> None:
        super().__init__(message, code="LIVE_TRADING_BLOCKED")


class DuplicateOrderError(RiskViolationError):
    """Raised when an idempotency key or cooldown window rejects a duplicate order."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="DUPLICATE_ORDER", details=details)


class BrokerConnectionError(CyrvantaError):
    """Raised on transient or terminal broker adapter communication errors."""

    def __init__(
        self,
        message: str,
        *,
        retryable: bool = True,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, code="BROKER_CONNECTION_ERROR", details=details)
        self.retryable = retryable


class ExecutionError(CyrvantaError):
    """Raised when order submission or lifecycle transition fails."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "EXECUTION_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, code=code, details=details)


class ReconciliationError(CyrvantaError):
    """Raised when internal position state diverges from broker state."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="RECONCILIATION_MISMATCH", details=details)


class AuthenticationError(CyrvantaError):
    """Raised on invalid credentials or expired/malformed tokens."""

    def __init__(self, message: str = "Authentication failed.") -> None:
        super().__init__(message, code="AUTHENTICATION_ERROR")


class AuthorizationError(CyrvantaError):
    """Raised when an authenticated actor lacks role or workspace permission."""

    def __init__(self, message: str = "Access denied.") -> None:
        super().__init__(message, code="AUTHORIZATION_ERROR")
