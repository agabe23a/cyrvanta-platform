"""Unit tests for Phase 2 Core Foundation: config validation, crypto, logging, and DB health."""

from __future__ import annotations

import json
import logging

import pytest

from backend.config import Settings
from backend.database.session import check_database_health, create_db_engine, init_database
from shared.constants.markets import TradingEnvironment
from shared.utilities.crypto import CredentialCipher
from shared.utilities.exceptions import ConfigurationError
from shared.utilities.logging import JsonFormatter, scrub_sensitive_data


@pytest.mark.unit
def test_default_settings_enforce_demo_environment() -> None:
    cfg = Settings(_env_file=None, database_url="sqlite:///:memory:")
    assert cfg.trading_environment == TradingEnvironment.DEMO
    assert cfg.allow_live_trading is False


@pytest.mark.unit
def test_live_trading_without_explicit_authorization_fails_validation() -> None:
    with pytest.raises(ConfigurationError, match="CYRVANTA_ALLOW_LIVE_TRADING=true"):
        Settings(
            database_url="sqlite:///:memory:",
            trading_environment=TradingEnvironment.LIVE,
            allow_live_trading=False,
        )


@pytest.mark.unit
def test_weak_jwt_secret_and_bad_fernet_key_rejected() -> None:
    with pytest.raises(ConfigurationError, match="at least 32 characters"):
        Settings(database_url="sqlite:///:memory:", jwt_secret_key="too-short")

    with pytest.raises(ConfigurationError, match="valid Fernet key"):
        Settings(database_url="sqlite:///:memory:", encryption_key="not-a-valid-fernet-key")


@pytest.mark.unit
def test_exposure_hierarchy_validation() -> None:
    with pytest.raises(ConfigurationError, match="Single-instrument exposure cap"):
        Settings(
            database_url="sqlite:///:memory:",
            risk_max_exposure_pct=20.0,
            risk_max_single_instrument_exposure_pct=25.0,
        )


@pytest.mark.unit
def test_fernet_credential_encryption_roundtrip_and_tamper_detection() -> None:
    key = CredentialCipher.generate_key()
    cipher = CredentialCipher(key)
    secret_payload = {"login": "12345678", "password": "demo-only-password", "server": "Demo-MT5"}

    token = cipher.encrypt_dict(secret_payload)
    assert "demo-only-password" not in token
    assert cipher.decrypt_dict(token) == secret_payload

    wrong_cipher = CredentialCipher(CredentialCipher.generate_key())
    with pytest.raises(ConfigurationError, match="Failed to decrypt"):
        wrong_cipher.decrypt_dict(token)


@pytest.mark.unit
def test_structured_json_logger_scrubs_sensitive_fields() -> None:
    raw = {
        "user": "trader@cyrvanta.io",
        "password": "super-secret-password",
        "nested": {"api_key": "live-key-999", "symbol": "EURUSD"},
        "authorization": "Bearer abc.def.ghi",
    }
    scrubbed = scrub_sensitive_data(raw)
    assert scrubbed["password"] == "***REDACTED***"
    assert scrubbed["nested"]["api_key"] == "***REDACTED***"
    assert scrubbed["authorization"] == "***REDACTED***"
    assert scrubbed["nested"]["symbol"] == "EURUSD"

    formatter = JsonFormatter()
    record = logging.LogRecord(
        name="cyrvanta.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Broker login check",
        args=(),
        exc_info=None,
    )
    record.broker_password = "never-log-this"
    rendered = json.loads(formatter.format(record))
    assert "never-log-this" not in json.dumps(rendered)
    assert rendered["context"]["broker_password"] == "***REDACTED***"


@pytest.mark.unit
def test_database_engine_init_and_health_check() -> None:
    engine = create_db_engine("sqlite:///:memory:")
    init_database(engine)
    assert check_database_health(engine) is True
