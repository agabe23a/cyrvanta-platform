"""Production Readiness & Institutional V3 Test Suite:
112 Global Instruments (ZERO insufficient_data), Multi-Strategy A+/A/B Confluence & One-Click
Confirmed Order, Top Brokers (XM/HFM/Pepperstone/IC Markets/FP Markets/Tickmill) + Symbol Import,
Broker X-Ray, Cross-Asset Correlation Shield, Trade Autopsy, One-Click Prop-Firm Shield,
Google OAuth Flow, TradingView Webhooks, Tick-Level Variable-Spread Replay, Demo DB Restart
Persistence & Live Production Go-Live Readiness Gate.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.config import Settings
from shared.constants.markets import (
    ALL_GLOBAL_INSTRUMENTS,
    COMMODITY_INSTRUMENTS,
    DIGITAL_ASSET_INSTRUMENTS,
    INDEX_INSTRUMENTS,
)
from trading.brokers.catalog import TOP_BROKER_DIRECTORY


def _make_settings(tmp_path: Path, **overrides) -> Settings:
    defaults = {
        "app_env": "test",
        "database_url": f"sqlite:///{tmp_path / 'v23_prod.db'}",
        "enable_background_worker": False,
        "google_oauth_client_id": "test-google-client-id.apps.googleusercontent.com",
        "google_oauth_client_secret": "test-google-client-secret-value",
        "tradingview_webhook_secret": "tv-super-secret-2026",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _register_and_auth(client: TestClient, email: str = "inst@cyrvanta.io") -> tuple[dict[str, str], str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword!2026",
            "full_name": "Institutional Trader",
            "workspace_name": "Institutional Desk",
            "country_code": "US",
            "age": 30,
            "accept_required_policies": True,
        },
    )
    assert reg.status_code == 201, reg.text
    ws_id = reg.json()["workspace"]["id"]
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword!2026"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, ws_id


def test_112_global_instruments_and_zero_insufficient_data_in_radar(tmp_path: Path) -> None:
    assert len(ALL_GLOBAL_INSTRUMENTS) == 112
    assert len(COMMODITY_INSTRUMENTS) == 14
    assert len(INDEX_INSTRUMENTS) == 16
    assert len(DIGITAL_ASSET_INSTRUMENTS) == 20

    app = create_app(_make_settings(tmp_path))
    client = TestClient(app)
    headers, ws_id = _register_and_auth(client, "radar112@cyrvanta.io")

    # Configure Radar to scan ALL 112 global instruments (FX + Metals + Indices + Crypto)
    cfg = client.put(
        f"/api/v1/workspaces/{ws_id}/radar/config",
        headers=headers,
        json={"instrument_group": "all_global", "min_confluence_pct": 70.0, "strict_grade_filter": "all"},
    )
    assert cfg.status_code == 200, cfg.text

    res = client.get(f"/api/v1/workspaces/{ws_id}/radar/scan", headers=headers)
    assert res.status_code == 200, res.text
    scan = res.json()["scan"]
    assert scan["instruments_requested"] == 112
    assert scan["instruments_scanned"] == 112
    assert len(scan["data_quality_issues"]) == 0
    # Verify ZERO instruments fell into insufficient_data (the bug from the screenshot!)
    insuff = [r for r in scan["scanned_instruments"] if r["market_regime"] == "insufficient_data"]
    assert len(insuff) == 0, f"Unexpected insufficient_data instruments: {[r['symbol'] for r in insuff[:5]]}"
    # Verify multi-strategy weighted confluence & grading populated
    graded = [r for r in scan["scanned_instruments"] if r["setup_grade"] in ("A+", "A", "B")]
    assert len(graded) > 0
    for row in graded[:5]:
        assert row["confluence_pct"] >= 52.0
        assert row["recommended_side"] in ("buy", "sell")
        assert len(row["one_click_rationale"]) > 20

    # Test Strict A+ enforcement on One-Click Confirmed Order
    top_a_plus = next((r for r in scan["scanned_instruments"] if r["setup_grade"] == "A+"), None)
    if top_a_plus is not None:
        oc = client.post(
            f"/api/v1/workspaces/{ws_id}/radar/one-click-order",
            headers=headers,
            json={
                "symbol": top_a_plus["symbol"],
                "side": top_a_plus["recommended_side"],
                "stop_loss": top_a_plus["stop_loss"],
                "take_profit": top_a_plus["take_profit"],
                "setup_grade": "A+",
                "confluence_pct": top_a_plus["confluence_pct"],
                "strict_a_plus_only": True,
            },
        )
        assert oc.status_code == 200, oc.text
        assert oc.json()["risk_approval"]["approved"] is True

    # Strict A+ mode MUST reject a Grade B order
    rejected_b = client.post(
        f"/api/v1/workspaces/{ws_id}/radar/one-click-order",
        headers=headers,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "stop_loss": 1.0700,
            "take_profit": 1.1100,
            "setup_grade": "B",
            "confluence_pct": 58.0,
            "strict_a_plus_only": True,
        },
    )
    assert rejected_b.status_code == 400


def test_top_brokers_directory_import_xray_correlation_autopsy_prop_and_webhooks(tmp_path: Path) -> None:
    # Verify all 6 requested top global brokers exist in institutional catalog
    broker_types = {b.broker_type for b in TOP_BROKER_DIRECTORY}
    for req in (
        "xm_mt5_demo",
        "hfm_mt5_demo",
        "pepperstone_demo",
        "ic_markets_demo",
        "fp_markets_demo",
        "tickmill_demo",
    ):
        assert req in broker_types

    app = create_app(_make_settings(tmp_path))
    client = TestClient(app)
    headers, ws_id = _register_and_auth(client, "rivals@cyrvanta.io")

    # 1. Directory + Add IC Markets & XM + Import All 112 Broker Symbols
    directory = client.get("/api/v1/brokers/directory")
    assert directory.status_code == 200
    assert directory.json()["count"] >= 11

    added = client.post(
        f"/api/v1/workspaces/{ws_id}/brokers",
        headers=headers,
        json={
            "broker_type": "ic_markets_demo",
            "account_label": "IC Markets Raw MT5 Demo",
            "server_name": "ICMarketsSC-Demo",
            "environment": "demo",
            "credentials": {"mt5_login": "50123456", "mt5_password": "demo-only-password"},
        },
    )
    assert added.status_code == 201, added.text
    conn_id = added.json()["id"]

    imp = client.post(
        f"/api/v1/workspaces/{ws_id}/brokers/{conn_id}/import-symbols",
        headers=headers,
        json={"enable_all": True},
    )
    assert imp.status_code == 200, imp.text
    assert imp.json()["imported_count"] == 112

    # 2. Rival Innovation #1: Broker X-Ray Cost & Slippage Audit
    xray = client.get(f"/api/v1/workspaces/{ws_id}/brokers/xray?symbol=XAUUSD", headers=headers)
    assert xray.status_code == 200, xray.text
    assert len(xray.json()["venues"]) >= 11
    assert xray.json()["max_savings_usd_per_lot"] >= 0.0

    # 3. Rival Innovation #3B: One-Click Prop-Firm Shield (FTMO)
    prop = client.post(
        f"/api/v1/workspaces/{ws_id}/risk/prop-shield",
        headers=headers,
        json={"profile_id": "ftmo_challenge"},
    )
    assert prop.status_code == 200, prop.text
    assert prop.json()["limits"]["max_daily_loss_pct"] == 4.0
    assert prop.json()["radar_config"]["strict_grade_filter"] == "A+"

    # 4. TradingView Pine Script Webhook Receiver (Risk-Gated Demo Execution)
    tv_cfg = client.get(f"/api/v1/workspaces/{ws_id}/webhooks/tradingview/config", headers=headers)
    assert tv_cfg.status_code == 200
    secret = tv_cfg.json()["secret_token"]

    bad_tv = client.post(
        f"/api/v1/workspaces/{ws_id}/webhooks/tradingview",
        json={"secret": "wrong-secret-token", "symbol": "EURUSD", "action": "buy"},
    )
    assert bad_tv.status_code == 401

    good_tv = client.post(
        f"/api/v1/workspaces/{ws_id}/webhooks/tradingview",
        json={
            "secret": secret,
            "symbol": "EURUSD",
            "action": "buy",
            "stop_loss_pips": 20.0,
            "risk_reward": 2.0,
            "strategy_name": "Pine Institutional Trend",
        },
    )
    assert good_tv.status_code == 200, good_tv.text
    assert good_tv.json()["accepted"] is True

    # 5. Rival Innovation #2: Cross-Asset Correlation Shield (now sees open EURUSD BUY + proposed GBPUSD BUY)
    corr = client.post(
        f"/api/v1/workspaces/{ws_id}/risk/correlation-shield",
        headers=headers,
        json={"proposed_symbol": "GBPUSD", "proposed_side": "buy", "proposed_risk_pct": 1.0},
    )
    assert corr.status_code == 200, corr.text
    assert corr.json()["open_positions_count"] == 1
    assert any(f["factor"] == "USD" for f in corr.json()["factor_exposures"])

    # 6. Close trade & verify Rival Innovation #3A: Trade Autopsy Forensics
    pos_list = client.get(f"/api/v1/workspaces/{ws_id}/trading/positions", headers=headers).json()["positions"]
    assert len(pos_list) == 1
    cls = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/positions/{pos_list[0]['position_id']}/close",
        headers=headers,
    )
    assert cls.status_code == 200
    autopsy = client.get(f"/api/v1/workspaces/{ws_id}/analytics/autopsy", headers=headers)
    assert autopsy.status_code == 200
    assert autopsy.json()["total_trades_analyzed"] == 1


def test_google_oauth_tick_replay_demo_db_persistence_and_readiness_gate(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path)
    app1 = create_app(cfg)
    c1 = TestClient(app1)
    headers, ws_id = _register_and_auth(c1, "persist@cyrvanta.io")

    # 1. Google OAuth 2.0 status & CSRF-signed start URL
    g_stat = c1.get("/api/v1/auth/oauth/google/status")
    assert g_stat.status_code == 200
    assert g_stat.json()["configured"] is True
    g_start = c1.get("/api/v1/auth/oauth/google/start")
    assert g_start.status_code == 200
    assert "accounts.google.com/o/oauth2/v2/auth" in g_start.json()["authorization_url"]

    # 2. Tick-Level Variable-Spread CSV Replay
    t0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    csv_lines = ["timestamp,bid,ask"]
    for i in range(40):
        px = 1.0860 + i * 0.00005
        sp = 0.00045 if i == 15 else 0.00010
        csv_lines.append(f"{(t0 + timedelta(seconds=30 * i)).isoformat()},{px:.5f},{px + sp:.5f}")
    tick_res = c1.post(
        f"/api/v1/workspaces/{ws_id}/backtests/tick-replay",
        headers=headers,
        json={"symbol": "EURUSD", "timeframe": "M15", "csv_content": "\n".join(csv_lines)},
    )
    assert tick_res.status_code == 200, tick_res.text
    assert tick_res.json()["report"]["ticks_parsed"] == 40
    assert tick_res.json()["report"]["spread_spike_count"] == 1

    # 3. Open a Demo position & adjust balance, then simulate a FULL SERVER RESTART (fresh create_app!)
    bal = c1.put(
        f"/api/v1/workspaces/{ws_id}/trading/demo-capital",
        headers=headers,
        json={"balance_usd": 2500.0, "adaptive_micro_sizing": True},
    )
    assert bal.status_code == 200

    tick = c1.get(f"/api/v1/workspaces/{ws_id}/trading/status", headers=headers).json()["latest_eurusd_tick"]
    ref = float(tick["ask"])
    ord_res = c1.post(
        f"/api/v1/workspaces/{ws_id}/trading/orders",
        headers=headers,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "stop_loss": round(ref - 0.0020, 5),
            "take_profit": round(ref + 0.0040, 5),
        },
    )
    assert ord_res.status_code == 200, ord_res.text
    assert ord_res.json()["risk_approval"]["approved"] is True
    pos_id = ord_res.json()["execution"]["position_id"]

    # Simulate fresh process restart against the exact same SQLite DB!
    app2 = create_app(cfg)
    c2 = TestClient(app2)
    restored_positions = c2.get(
        f"/api/v1/workspaces/{ws_id}/trading/positions",
        headers=headers,
    )
    assert restored_positions.status_code == 200, restored_positions.text
    assert any(p["position_id"] == pos_id for p in restored_positions.json()["positions"])

    # 4. Live Production Go-Live Readiness Gate
    ready = c2.get("/api/v1/system/readiness")
    assert ready.status_code == 200
    assert ready.json()["demo_beta_ready"] is True
    assert ready.json()["total_checks"] >= 10
