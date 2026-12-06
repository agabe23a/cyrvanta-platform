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

    # Revoked refresh_token must also be rejected with 401
    refresh_token = login.json()["refresh_token"]
    r_ref = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert r_ref.status_code == 401


def test_risk_guardrails_persist_across_restart_and_cloud_mt5_preview(tmp_path: Path) -> None:
    db_file = tmp_path / "hardening_persist.db"
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file}",
        enable_background_worker=False,
    )
    app = create_app(settings)
    client = TestClient(app)

    client.post(
        "/api/v1/auth/register",
        json={
            "email": "guardrail_persist@cyrvanta.demo",
            "full_name": "Guardrail Tester",
            "password": "StrongPassword!2026",
            "workspace_name": "Persist Desk",
            "age": 30,
            "country_code": "US",
            "accept_required_policies": True,
        },
    )
    tok = client.post(
        "/api/v1/auth/login",
        json={"email": "guardrail_persist@cyrvanta.demo", "password": "StrongPassword!2026"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    ws_id = client.get("/api/v1/workspaces", headers=headers).json()[0]["id"]

    # Update extended guardrail limits
    upd = client.put(
        f"/api/v1/workspaces/{ws_id}/risk/limits",
        headers=headers,
        json={
            "account_currency": "EUR",
            "drawdown_throttle_enabled": True,
            "drawdown_throttle_trigger_pct": 1.5,
            "drawdown_throttle_min_scale_pct": 35.0,
            "max_total_open_risk_pct": 4.0,
            "max_consecutive_losses": 2,
            "loss_streak_pause_minutes": 45,
        },
    )
    assert upd.status_code == 200, upd.text

    # Add & probe Cloud MT5 Demo connector + one-click symbol import
    b_res = client.post(
        f"/api/v1/workspaces/{ws_id}/brokers",
        headers=headers,
        json={
            "broker_type": "cloud_mt5_demo",
            "account_label": "Cloud MT5 Zero-Install",
            "server_name": "CloudMT5-Demo",
            "environment": "demo",
            "credentials": {
                "mt5_login": "cloud-acct-001",
                "mt5_password": "cloud-token-xyz",
                "bridge_url": "https://cloud-mt5.invalid/bridge",
            },
        },
    )
    assert b_res.status_code == 201, b_res.text
    broker_id = b_res.json()["id"]
    probe = client.post(f"/api/v1/workspaces/{ws_id}/brokers/{broker_id}/test", headers=headers)
    assert probe.status_code == 200
    assert probe.json()["reachable"] is False
    imp = client.post(
        f"/api/v1/workspaces/{ws_id}/brokers/{broker_id}/import-symbols",
        headers=headers,
        json={"enable_all": True},
    )
    assert imp.status_code == 200
    assert imp.json()["imported_count"] >= 100

    # Verify preview_order applies drawdown throttle + non-USD account currency
    rt = app.state.runtime_manager._runtimes[ws_id]
    acct = rt.broker.get_account_snapshot(workspace_id=ws_id)
    prev_normal = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/orders/preview",
        headers=headers,
        json={"symbol": "EURUSD", "side": "buy", "stop_loss": 1.0830, "take_profit": 1.0900},
    )
    assert prev_normal.status_code == 200
    assert prev_normal.json()["account_currency"] == "EUR"
    assert prev_normal.json()["drawdown_throttle_scale_pct"] == 100.0

    # Restart app cleanly on same DB and confirm RiskConfigModel guardrails persisted
    app2 = create_app(settings)
    client2 = TestClient(app2)
    r_stat = client2.get(f"/api/v1/workspaces/{ws_id}/risk/status", headers=headers)
    assert r_stat.status_code == 200
    limits2 = r_stat.json()["limits"]
    assert limits2["account_currency"] == "EUR"
    assert limits2["drawdown_throttle_trigger_pct"] == 1.5
    assert limits2["drawdown_throttle_min_scale_pct"] == 35.0
    assert limits2["max_total_open_risk_pct"] == 4.0
    assert limits2["max_consecutive_losses"] == 2
    assert limits2["loss_streak_pause_minutes"] == 45
    assert acct.equity_usd > 0


def test_micro_10_usd_nano_scalp_auto_tp_and_bot_controls(tmp_path: Path) -> None:
    db_file = tmp_path / "nano_scalp.db"
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file}",
        enable_background_worker=False,
    )
    app = create_app(settings)
    client = TestClient(app)

    client.post(
        "/api/v1/auth/register",
        json={
            "email": "nano_scalp@cyrvanta.demo",
            "full_name": "Micro Scalper",
            "password": "StrongPassword!2026",
            "workspace_name": "Nano Desk",
            "age": 30,
            "country_code": "US",
            "accept_required_policies": True,
        },
    )
    tok = client.post(
        "/api/v1/auth/login",
        json={"email": "nano_scalp@cyrvanta.demo", "password": "StrongPassword!2026"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    ws_id = client.get("/api/v1/workspaces", headers=headers).json()[0]["id"]

    # Configure $10 capital, Nano 1-unit lot mode & Bot Scalping guardrails
    assert (
        client.put(
            f"/api/v1/workspaces/{ws_id}/trading/demo-capital",
            headers=headers,
            json={"balance_usd": 10.0, "adaptive_micro_sizing": True},
        ).status_code
        == 200
    )
    upd = client.put(
        f"/api/v1/workspaces/{ws_id}/risk/limits",
        headers=headers,
        json={
            "account_lot_mode": "nano",
            "adaptive_micro_sizing": True,
            "max_per_trade_pct": 1.5,
            "max_daily_loss_pct": 3.5,
            "max_drawdown_pct": 10.0,
            "duplicate_cooldown_seconds": 60,
        },
    )
    assert upd.status_code == 200
    assert upd.json()["limits"]["account_lot_mode"] == "nano"

    bot_upd = client.put(
        f"/api/v1/workspaces/{ws_id}/trading/bot/config",
        headers=headers,
        json={"scalping_mode_enabled": True, "strict_a_plus_only": True, "max_trades_per_day": 10},
    )
    assert bot_upd.status_code == 200
    assert bot_upd.json()["config"]["scalping_mode_enabled"] is True
    assert bot_upd.json()["config"]["max_trades_per_day"] == 10

    # Place a $10 Nano BUY order on EURUSD (SL 15p, TP 30p) and verify TP trigger closes & feeds ledger cleanly
    rt = app.state.runtime_manager._runtimes[ws_id]
    t0 = rt.broker.get_latest_tick("EURUSD")
    order_res = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/orders",
        headers=headers,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "order_type": "market",
            "stop_loss": round(t0.ask - 0.0015, 5),
            "take_profit": round(t0.ask + 0.0030, 5),
        },
    )
    assert order_res.status_code == 200
    assert order_res.json()["risk_approval"]["approved"] is True
    assert 0 < order_res.json()["execution"]["filled_lots"] <= 0.001

    # Advance simulated price beyond TP and trigger bot cycle -> auto-closes position with positive micro PnL
    rt.broker.set_market_price("EURUSD", round(t0.ask + 0.0040, 5), spread_pips=0.8)
    cyc = client.post(f"/api/v1/workspaces/{ws_id}/trading/bot/cycle", headers=headers)
    assert cyc.status_code == 200
    pos_after = client.get(f"/api/v1/workspaces/{ws_id}/trading/positions", headers=headers).json()
    assert pos_after["count"] == 0
    snap_after = client.get(f"/api/v1/workspaces/{ws_id}/trading/status", headers=headers).json()["account"]
    assert snap_after["balance_usd"] > 10.0

    # Reboot app on same SQLite DB and verify account_lot_mode='nano' & micro balance persisted
    app2 = create_app(settings)
    client2 = TestClient(app2)
    lim2 = client2.get(f"/api/v1/workspaces/{ws_id}/risk/status", headers=headers).json()["limits"]
    assert lim2["account_lot_mode"] == "nano"
    assert lim2["duplicate_cooldown_seconds"] == 60
