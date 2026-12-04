"""Deterministic Production-Hardening Verification Suite.

Verifies every fix identified in the final platform audit:
1. Idempotent additive column upgrades on pre-existing SQLite/SQL databases.
2. Multi-asset public position calculator using true InstrumentSpec reference_price (XAUUSD, US100, BTCUSD).
3. Liveness probe (/health/live), security headers (Permissions-Policy, HSTS), and rate-limiter Retry-After.
4. Revoked server session enforcement on authenticated WebSocket streams.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from starlette.websockets import WebSocketDisconnect

from backend.api.app import create_app
from backend.config import Settings
from backend.database.session import create_db_engine, init_database


def test_init_database_auto_adds_missing_additive_columns_on_legacy_db(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy_cyrvanta.db"
    engine = create_db_engine(f"sqlite:///{db_file}")

    # Simulate a pre-v1.1.0 trade_orders table missing `desk_id` and `environment`
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE trade_orders (
                    id VARCHAR(36) PRIMARY KEY,
                    workspace_id VARCHAR(36) NOT NULL,
                    client_order_id VARCHAR(64) NOT NULL,
                    symbol VARCHAR(16) NOT NULL,
                    side VARCHAR(8) NOT NULL
                )
                """
            )
        )
        conn.execute(
            text(
                "INSERT INTO trade_orders (id, workspace_id, client_order_id, symbol, side) "
                "VALUES ('ord-1', 'ws-1', 'cli-1', 'EURUSD', 'buy')"
            )
        )

    # init_database must upgrade cleanly in-place without dropping legacy rows
    init_database(engine)
    cols = {c["name"] for c in inspect(engine).get_columns("trade_orders")}
    assert "desk_id" in cols
    assert "environment" in cols

    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT id, environment, desk_id FROM trade_orders WHERE id='ord-1'")
        ).fetchone()
        assert row is not None
        assert row[0] == "ord-1"
        assert row[1] == "demo"
        assert row[2] is None


def test_public_position_calculator_uses_true_reference_price_for_gold_indices_crypto(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'calc.db'}",
        enable_background_worker=False,
    )
    app = create_app(settings)
    client = TestClient(app)

    for sym, min_ref in [("XAUUSD", 1500.0), ("US100", 10000.0), ("BTCUSD", 20000.0), ("EURUSD", 0.9)]:
        r = client.post(
            "/api/v1/calculator/position-size",
            json={
                "symbol": sym,
                "equity_usd": 10_000.0,
                "risk_pct": 1.0,
                "stop_loss_pips": 25.0,
                "take_profit_pips": 50.0,
            },
        )
        assert r.status_code == 200, f"{sym} failed: {r.text}"
        data = r.json()
        assert data["reference_price"] >= min_ref
        assert data["recommended_lots"] > 0
        assert data["estimated_risk_pct"] <= 1.01
        assert data["required_margin_usd"] > 0


def test_health_live_security_headers_and_rate_limiter_retry_after(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'sec.db'}",
        enable_background_worker=False,
        rate_limit_requests=10,
        rate_limit_window_seconds=60,
    )
    app = create_app(settings)
    client = TestClient(app)

    # /health/live must work and include defensive security headers (plus HSTS behind HTTPS proxy)
    r_live = client.get("/health/live", headers={"X-Forwarded-Proto": "https"})
    assert r_live.status_code == 200
    assert r_live.json()["status"] == "ok"
    assert r_live.headers.get("permissions-policy") == "camera=(), microphone=(), geolocation=()"
    assert "max-age=" in (r_live.headers.get("strict-transport-security") or "")

    # Trigger rate limit cleanly on a non-health route and verify Retry-After header
    got_429 = None
    for _ in range(15):
        resp = client.get("/api/v1/policies", headers={"X-Forwarded-For": "203.0.113.55"})
        if resp.status_code == 429:
            got_429 = resp
            break
    assert got_429 is not None
    assert int(got_429.headers["retry-after"]) >= 1

    # /health/live must remain exempt even when client IP is rate-limited
    r_still_ok = client.get("/health/live", headers={"X-Forwarded-For": "203.0.113.55"})
    assert r_still_ok.status_code == 200


def test_websocket_rejects_revoked_session_token(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'ws_revoked.db'}",
        enable_background_worker=False,
    )
    app = create_app(settings)
    client = TestClient(app)

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "ws_hardening@cyrvanta.demo",
            "full_name": "WS Security Tester",
            "password": "StrongPassword!2026",
            "workspace_name": "WS Desk",
            "age": 28,
            "country_code": "US",
            "accept_required_policies": True,
        },
    )
    assert reg.status_code == 201

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "ws_hardening@cyrvanta.demo", "password": "StrongPassword!2026"},
    )
    assert login.status_code == 200
    access_token = login.json()["access_token"]

    ws_resp = client.get("/api/v1/workspaces", headers={"Authorization": f"Bearer {access_token}"})
    assert ws_resp.status_code == 200
    ws_id = ws_resp.json()[0]["id"]

    # Active session connects cleanly
    with client.websocket_connect(f"/api/v1/ws/{ws_id}?token={access_token}") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "connected"

    # Logout revokes the server-tracked UserSessionModel
    out = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {access_token}"})
    assert out.status_code == 200

    # Re-connecting with the revoked JWT must be rejected immediately (code 4401)
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(f"/api/v1/ws/{ws_id}?token={access_token}"):
            pass
    assert exc_info.value.code == 4401
