"""Integration & Security tests for Phase 6A FastAPI SaaS API, Auth, RBAC, Tenants & E2E Demo Trading."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.api.app import create_app
from backend.config import Settings
from backend.database.models import BrokerConnectionModel, UserModel


def _create_test_client(*, rate_limit_requests: int = 200) -> tuple[TestClient, object]:
    settings = Settings(
        app_env="test",
        database_url="sqlite:///:memory:",
        rate_limit_requests=rate_limit_requests,
        rate_limit_window_seconds=60,
        risk_max_exposure_pct=50.0,
        risk_max_single_instrument_exposure_pct=40.0,
        risk_duplicate_cooldown_seconds=0,
    )
    app = create_app(settings=settings)
    return TestClient(app), app


def _register_and_login(
    client: TestClient, email: str, password: str = "CyrvantaSecure!2026"
) -> tuple[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Test Trader",
            "password": password,
            "workspace_name": f"{email} Demo Desk",
        },
    )
    assert reg.status_code == 201, reg.text
    workspace_id = reg.json()["workspace"]["id"]

    login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    return token, workspace_id


@pytest.mark.integration
def test_health_readiness_and_security_headers() -> None:
    client, _ = _create_test_client()
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["trading_environment"] == "demo"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["Cache-Control"] == "no-store"

    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] == "connected"
    assert ready.json()["live_trading_allowed"] is False


@pytest.mark.security
def test_tenant_isolation_rbac_and_encrypted_broker_credentials() -> None:
    client, app = _create_test_client()
    token_a, ws_a = _register_and_login(client, "alice@cyrvanta.io")
    token_b, ws_b = _register_and_login(client, "bob@cyrvanta.io")

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Cross-tenant access MUST return 403 Forbidden
    cross = client.get(f"/api/v1/workspaces/{ws_a}/trading/status", headers=headers_b)
    assert cross.status_code == 403

    # Unauthenticated access MUST return 401
    unauth = client.get(f"/api/v1/workspaces/{ws_a}/trading/status")
    assert unauth.status_code == 401

    # Add demo broker connection -> credentials encrypted in DB and NEVER leaked in API response
    secret_pw = "MT5-Demo-Only-Password-98765"
    broker_resp = client.post(
        f"/api/v1/workspaces/{ws_a}/brokers",
        headers=headers_a,
        json={
            "broker_type": "mt5_bridge",
            "account_label": "ICMarkets Demo MT5",
            "server_name": "ICMarketsSC-Demo",
            "environment": "demo",
            "credentials": {"login": "51009988", "password": secret_pw},
        },
    )
    assert broker_resp.status_code == 201, broker_resp.text
    assert secret_pw not in broker_resp.text
    assert "encrypted_credentials" not in broker_resp.json()

    # Inspect raw DB record to confirm ciphertext does not contain plaintext password
    with app.state.session_factory() as db:
        row = db.scalar(select(BrokerConnectionModel).where(BrokerConnectionModel.workspace_id == ws_a))
        assert row is not None
        assert secret_pw not in row.encrypted_credentials

    # Attempting to register a LIVE broker connection MUST be rejected with 403
    live_resp = client.post(
        f"/api/v1/workspaces/{ws_a}/brokers",
        headers=headers_a,
        json={
            "broker_type": "mt5_bridge",
            "account_label": "Forbidden Live Account",
            "server_name": "Live-01",
            "environment": "live",
            "credentials": {"login": "111", "password": "secret"},
        },
    )
    assert live_resp.status_code == 403

    # RBAC check: downgrade Bob to read-only 'user' role -> cannot trigger emergency stop or submit orders
    with app.state.session_factory() as db:
        bob = db.scalar(select(UserModel).where(UserModel.email == "bob@cyrvanta.io"))
        assert bob is not None
        bob.role = "user"
        db.commit()

    rbac_denied = client.post(
        f"/api/v1/workspaces/{ws_b}/risk/emergency-stop",
        headers=headers_b,
        json={"reason": "Unauthorized attempt", "flatten_positions": True},
    )
    assert rbac_denied.status_code == 403


@pytest.mark.integration
def test_end_to_end_demo_trading_lifecycle_via_api() -> None:
    client, _ = _create_test_client()
    token, ws_id = _register_and_login(client, "desk@cyrvanta.io")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Check status and live demo EURUSD quote
    status_resp = client.get(f"/api/v1/workspaces/{ws_id}/trading/status", headers=headers)
    assert status_resp.status_code == 200
    status_data = status_resp.json()
    assert status_data["trading_environment"] == "demo"
    assert status_data["risk_status"] == "safe"
    ask = status_data["latest_eurusd_tick"]["ask"]

    # 2. Fetch Market Intelligence advisory insight
    intel_resp = client.get(f"/api/v1/workspaces/{ws_id}/trading/intelligence", headers=headers)
    assert intel_resp.status_code == 200
    assert intel_resp.json()["advisory_insight"]["advisory_only"] is True

    # 3. Submit risk-validated demo BUY order
    order_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/orders",
        headers=headers,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "order_type": "market",
            "stop_loss": round(ask - 0.0025, 5),
            "take_profit": round(ask + 0.0055, 5),
        },
    )
    assert order_resp.status_code == 200, order_resp.text
    order_body = order_resp.json()
    assert order_body["risk_approval"]["approved"] is True
    assert order_body["execution"]["status"] == "filled"
    pos_id = order_body["execution"]["position_id"]

    # 4. Reconcile positions (must be clean)
    rec = client.post(f"/api/v1/workspaces/{ws_id}/trading/reconcile", headers=headers)
    assert rec.status_code == 200
    assert rec.json()["is_clean"] is True

    # 5. Close position & check analytics journal + 7-point audit trail
    close = client.post(f"/api/v1/workspaces/{ws_id}/trading/positions/{pos_id}/close", headers=headers)
    assert close.status_code == 200
    assert close.json()["execution"]["status"] == "closed"

    journal = client.get(f"/api/v1/workspaces/{ws_id}/analytics/journal", headers=headers)
    assert journal.status_code == 200
    assert journal.json()["count"] == 1

    audit = client.get(f"/api/v1/workspaces/{ws_id}/audit/decisions", headers=headers)
    assert audit.status_code == 200
    assert audit.json()["count"] == 1
    assert audit.json()["records"][0]["close_outcome"] is not None

    # 6. Engage Emergency Stop -> subsequent order MUST be risk-rejected
    halt = client.post(
        f"/api/v1/workspaces/{ws_id}/risk/emergency-stop",
        headers=headers,
        json={"reason": "E2E safety verification", "flatten_positions": True},
    )
    assert halt.status_code == 200
    assert halt.json()["emergency_stop_active"] is True

    blocked = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/orders",
        headers=headers,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "order_type": "market",
            "stop_loss": round(ask - 0.0025, 5),
            "take_profit": round(ask + 0.0055, 5),
        },
    )
    assert blocked.status_code == 200
    assert blocked.json()["risk_approval"]["approved"] is False
    assert blocked.json()["execution"]["status"] == "risk_rejected"

    # 7. Run backtest via API
    bt = client.post(
        f"/api/v1/workspaces/{ws_id}/backtests/run",
        headers=headers,
        json={"strategy_id": "eurusd_trend_following", "symbol": "EURUSD", "num_bars": 1600},
    )
    assert bt.status_code == 200, bt.text
    assert bt.json()["config_hash"]
    assert "out_of_sample_summary" in bt.json()


@pytest.mark.security
def test_api_rate_limiter_enforces_429_while_exempting_health() -> None:
    client, _ = _create_test_client(rate_limit_requests=10)
    statuses = [
        client.post("/api/v1/auth/login", json={"email": "x@y.com", "password": "bad"}).status_code
        for _ in range(12)
    ]
    assert 429 in statuses
    # Health probe remains exempt
    assert client.get("/health").status_code == 200
