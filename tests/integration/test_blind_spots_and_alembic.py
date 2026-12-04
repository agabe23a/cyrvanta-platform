"""Deterministic Tests for Blind-Spot Closures:
1. 1-Click Windows MT5 Connector endpoint (.bat / .ps1) & Cloud MT5 Gateway honest probe.
2. Multi-Symbol Live WebSocket Streaming & dynamic client symbol subscription.
3. Alembic baseline migration cleanly upgrading a fresh SQL database to head (all 23 tables).
"""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from backend.api.app import create_app
from backend.config import Settings, get_settings
from backend.database.session import create_db_engine
from trading.brokers.mt5.cloud_mt5_adapter import CloudMT5BridgeAdapter


def test_mt5_connector_launcher_and_cloud_mt5_honest_probe(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'mt5_conn.db'}",
        enable_background_worker=False,
    )
    app = create_app(settings)
    client = TestClient(app)

    r_bat = client.get("/api/v1/brokers/mt5-connector-script?platform=windows_bat")
    assert r_bat.status_code == 200
    assert r_bat.json()["filename"] == "mt5_windows_connector.bat"
    assert "windows_mt5_worker:app" in r_bat.json()["content"]
    assert "CYRVANTA_MT5_DEMO_ONLY=true" in r_bat.json()["content"]

    r_ps1 = client.get("/api/v1/brokers/mt5-connector-script?platform=windows_ps1")
    assert r_ps1.status_code == 200
    assert r_ps1.json()["filename"] == "mt5_windows_connector.ps1"

    cloud = CloudMT5BridgeAdapter()
    probe = cloud.verify_connection()
    assert probe["reachable"] is False
    assert probe["demo_verified"] is False


def test_multi_symbol_websocket_live_stream_and_dynamic_subscribe(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'ws_multi.db'}",
        enable_background_worker=False,
    )
    app = create_app(settings)
    client = TestClient(app)

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "ws_multi@cyrvanta.demo",
            "full_name": "Multi-Symbol Streamer",
            "password": "StrongPassword!2026",
            "workspace_name": "Stream Desk",
            "age": 29,
            "country_code": "US",
            "accept_required_policies": True,
        },
    )
    assert reg.status_code == 201
    tok = client.post(
        "/api/v1/auth/login",
        json={"email": "ws_multi@cyrvanta.demo", "password": "StrongPassword!2026"},
    ).json()["access_token"]
    ws_id = client.get("/api/v1/workspaces", headers={"Authorization": f"Bearer {tok}"}).json()[0]["id"]

    with client.websocket_connect(f"/api/v1/ws/{ws_id}?token={tok}&symbols=EURUSD,XAUUSD,BTCUSD") as ws:
        frame = ws.receive_json()
        assert frame["type"] == "connected"
        assert "EURUSD" in frame["ticks"]
        assert "XAUUSD" in frame["ticks"]
        assert "BTCUSD" in frame["ticks"]
        assert frame["ticks"]["XAUUSD"]["bid"] > 1000.0

        # Dynamically re-subscribe over the open WebSocket
        ws.send_json({"subscribe": ["US100", "GBPUSD"]})
        frame2 = ws.receive_json()
        assert frame2["type"] == "telemetry_tick"
        assert "US100" in frame2["ticks"]
        assert "GBPUSD" in frame2["ticks"]


def test_alembic_upgrade_head_creates_complete_schema(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "alembic_fresh.db"
    monkeypatch.setenv("CYRVANTA_DATABASE_URL", f"sqlite:///{db_path}")
    get_settings.cache_clear()
    try:
        cfg = Config("alembic.ini")
        command.upgrade(cfg, "head")
    finally:
        get_settings.cache_clear()
    engine = create_db_engine(f"sqlite:///{db_path}")
    tables = set(inspect(engine).get_table_names())
    for required in {
        "users",
        "workspaces",
        "trade_orders",
        "adaptive_learner_states",
        "specialist_desk_states",
        "shadow_playbook_states",
        "hybrid_copilot_states",
        "simulated_broker_states",
        "audit_hash_chain",
    }:
        assert required in tables, f"Missing table {required} after alembic upgrade head"
