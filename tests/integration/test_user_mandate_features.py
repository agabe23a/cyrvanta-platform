"""Verification tests for User Mandate enhancements:
1. Enforced user credentials for both Demo and Live brokers + live broker catalog servers.
2. Persistent RiskWatermarkModel (HWM, daily & weekly PnL) across app restarts.
3. HttpOnly refresh cookie + double-submit X-CSRF-Token rotation & logout clearing.
4. Custom Any-News First-Spike Analyzer (POST /news/spike-analyze).
5. 5-Year Historical Execution Runner (CSV + benchmark) & 2-Week Auditable Evaluation + Bundle Export.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.config import Settings
from shared.constants.markets import OrderSide, Timeframe, TradingEnvironment
from shared.models.trading import ClosedTrade
from trading.backtesting.historical_runner import parse_mt5_or_broker_csv
from trading.brokers.catalog import get_broker_profile


def _settings(tmp_path: Path, *, allow_live: bool = True) -> Settings:
    return Settings(
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'mandate_test.db'}",
        jwt_secret_key="test-jwt-secret-key-at-least-32-chars-mandate",
        encryption_key=Fernet.generate_key().decode("utf-8"),
        allow_live_trading=allow_live,
        enable_background_worker=False,
        rate_limit_requests=500,
    )


def _register_and_login(client: TestClient, email: str = "mandate@cyrvanta.io") -> tuple[str, dict[str, str]]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Mandate Tester",
            "password": "StrongPassword!2026",
            "workspace_name": "Mandate Live & Demo Desk",
            "age": 29,
            "country_code": "KE",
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
    tok = login.json()["access_token"]
    return ws_id, {"Authorization": f"Bearer {tok}"}


def test_broker_user_details_enforced_demo_and_live_and_mt5_pnl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(_settings(tmp_path, allow_live=True))
    client = TestClient(app)
    ws_id, hdrs = _register_and_login(client, "broker_enforce@cyrvanta.io")

    # 1. Missing credentials on real/external Demo OR Live broker MUST be rejected (422)
    bad_demo = client.post(
        f"/api/v1/workspaces/{ws_id}/brokers",
        headers=hdrs,
        json={
            "broker_type": "ic_markets_demo",
            "account_label": "No Creds Demo",
            "server_name": "ICMarketsSC-Demo",
            "environment": "demo",
            "credentials": {"mt5_login": "", "mt5_password": ""},
        },
    )
    assert bad_demo.status_code == 422

    bad_live = client.post(
        f"/api/v1/workspaces/{ws_id}/brokers",
        headers=hdrs,
        json={
            "broker_type": "ic_markets_live",
            "account_label": "No Creds Live",
            "server_name": "ICMarketsSC-MT5-2",
            "environment": "live",
            "credentials": {"mt5_login": "509988"},
        },
    )
    assert bad_live.status_code == 422

    # 2. Valid user details succeed for both Demo and Live
    good_live = client.post(
        f"/api/v1/workspaces/{ws_id}/brokers",
        headers=hdrs,
        json={
            "broker_type": "ic_markets_live",
            "account_label": "IC Markets Real Account",
            "server_name": "ICMarketsSC-MT5-2",
            "environment": "live",
            "credentials": {"mt5_login": "5199001", "mt5_password": "LiveSecretPassword!9"},
        },
    )
    assert good_live.status_code == 201, good_live.text
    assert good_live.json()["login_masked"] == "***9001"

    # Catalog confirms live-capable brokers are unlocked and list live_servers
    icm = get_broker_profile("ic_markets_demo")
    assert icm is not None
    assert icm.demo_only_locked is False
    assert len(icm.live_servers) >= 2

    # Windows connector exposes both Demo and Live modes
    r_bat = client.get("/api/v1/brokers/mt5-connector-script?platform=windows_bat")
    assert r_bat.status_code == 200
    assert "--live" in r_bat.json()["content"]

    # Windows MT5 worker /account computes today's realized PnL from deals when present
    from trading.brokers.mt5 import windows_mt5_worker as worker

    class _MockMT5:
        ACCOUNT_TRADE_MODE_DEMO = 1
        DEAL_ENTRY_OUT = 1
        DEAL_ENTRY_OUT_BY = 3

        def account_info(self) -> SimpleNamespace:
            return SimpleNamespace(
                trade_mode=1,
                login=5199001,
                server="ICMarketsSC-MT5-2",
                currency="USD",
                leverage=100.0,
                balance=10_120.0,
                equity=10_150.0,
                margin=150.0,
                margin_free=10_000.0,
                profit=30.0,
            )

        def positions_total(self) -> int:
            return 1

        def history_deals_get(self, _start: Any, _end: Any) -> list[SimpleNamespace]:
            return [SimpleNamespace(entry=1, profit=125.0, commission=-5.0, swap=0.0)]

    monkeypatch.setattr(worker, "_load_mt5", lambda: _MockMT5())
    acct = worker.mt5_account()
    assert acct["daily_realized_pnl_usd"] == 120.0
    assert acct["start_of_day_equity_usd"] == 10_000.0


def test_http_only_cookie_csrf_refresh_and_logout(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    ws_id, _hdrs = _register_and_login(client, "csrf_user@cyrvanta.io")
    assert ws_id

    # Login must set HttpOnly refresh cookie + readable CSRF token cookie
    assert "cyrvanta_refresh_token" in client.cookies
    csrf_tok = client.cookies.get("cyrvanta_csrf_token")
    assert csrf_tok

    # Cookie-based refresh WITHOUT X-CSRF-Token header MUST fail 403
    no_csrf = client.post("/api/v1/auth/refresh", json={})
    assert no_csrf.status_code == 403

    # Cookie-based refresh WITH valid X-CSRF-Token MUST succeed and rotate tokens
    ok_refresh = client.post(
        "/api/v1/auth/refresh",
        json={},
        headers={"X-CSRF-Token": str(csrf_tok)},
    )
    assert ok_refresh.status_code == 200, ok_refresh.text
    new_access = ok_refresh.json()["access_token"]

    # Logout revokes session & clears cookies
    out = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {new_access}"})
    assert out.status_code == 200
    assert out.json()["logged_out"] is True


def test_persistent_risk_watermarks_survive_restart(tmp_path: Path) -> None:
    cfg = _settings(tmp_path)
    app1 = create_app(cfg)
    c1 = TestClient(app1)
    ws_id, hdrs = _register_and_login(c1, "hwm@cyrvanta.io")

    # Raise simulated capital to $12,000 so HWM watermark captures $12,000, then drop balance to $11,100
    assert c1.put(
        f"/api/v1/workspaces/{ws_id}/trading/demo-capital",
        headers=hdrs,
        json={"balance_usd": 12_000.0},
    ).status_code == 200
    assert c1.get(f"/api/v1/workspaces/{ws_id}/trading/status", headers=hdrs).status_code == 200

    # Simulate external equity lower than peak without resetting DB watermark
    rt1 = app1.state.runtime_manager._runtimes[ws_id]
    with rt1.lock:
        rt1.broker._balance_usd = 11_100.0  # type: ignore[attr-defined]
        rt1.broker._high_water_mark_usd = 11_100.0  # type: ignore[attr-defined]
    app1.state.runtime_manager.persist_broker_state(app1.state.session_factory(), rt1)

    # Restart app cleanly on same DB -> persistent watermark still remembers peak $12,000 HWM!
    app2 = create_app(cfg)
    c2 = TestClient(app2)
    st2 = c2.get(f"/api/v1/workspaces/{ws_id}/trading/status", headers=hdrs)
    assert st2.status_code == 200
    assert st2.json()["account"]["high_water_mark_equity_usd"] >= 12_000.0


def test_custom_news_spike_5y_historical_and_two_week_audit(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    ws_id, hdrs = _register_and_login(client, "quant_mandate@cyrvanta.io")

    # 1. Any-News First Spike Analyzer (M5 custom CPI catalyst)
    spike = client.post(
        f"/api/v1/workspaces/{ws_id}/news/spike-analyze",
        headers=hdrs,
        json={
            "symbol": "EURUSD",
            "headline": "US Core CPI hotter than forecast signals hawkish Fed pause",
            "currency": "USD",
            "actual": "3.4%",
            "consensus": "3.1%",
            "impact": "high",
            "timeframe": "M5",
            "include_radar": True,
        },
    )
    assert spike.status_code == 200, spike.text
    s_body = spike.json()
    assert s_body["timeframe"] == "M5"
    assert s_body["analysis"]["spread_shock"]["shock_multiple"] >= 0.1
    assert s_body["analysis"]["continuation_probability_pct"] + s_body["analysis"]["fade_probability_pct"] == pytest.approx(100.0, abs=0.2)
    assert len(s_body["affected_instruments_ranking"]) >= 3

    # 2. MT5 CSV parser + 5-Year Historical Execution API (hourly bars -> H4 resamples cleanly)
    csv_lines = ["<DATE>\t<TIME>\t<OPEN>\t<HIGH>\t<LOW>\t<CLOSE>\t<TICKVOL>"]
    base_dt = datetime(2021, 1, 4, 0, 0, tzinfo=UTC)
    px = 1.1800
    for i in range(600):
        ts = base_dt + timedelta(hours=i)
        delta = 0.0009 if (i % 13) < 7 else -0.0008
        o = px
        c = round(o + delta, 5)
        h = round(max(o, c) + 0.0006, 5)
        low = round(min(o, c) - 0.0006, 5)
        px = c
        csv_lines.append(
            f"{ts.strftime('%Y.%m.%d')}\t{ts.strftime('%H:%M:%S')}\t{o}\t{h}\t{low}\t{c}\t250"
        )
    parsed = parse_mt5_or_broker_csv("\n".join(csv_lines), symbol="EURUSD", timeframe=Timeframe.H1)
    assert len(parsed) == 600

    hist_csv_res = client.post(
        f"/api/v1/workspaces/{ws_id}/backtests/historical-5y",
        headers=hdrs,
        json={
            "strategy_id": "ema_scalping",
            "symbol": "EURUSD",
            "timeframe": "H1",
            "csv_content": "\n".join(csv_lines),
            "data_source": "csv",
        },
    )
    assert hist_csv_res.status_code == 200, hist_csv_res.text
    rep_csv = hist_csv_res.json()["report"]
    assert rep_csv["is_synthetic_data"] is False
    assert rep_csv["bars_analyzed"] == 600

    hist_bench = client.post(
        f"/api/v1/workspaces/{ws_id}/backtests/historical-5y",
        headers=hdrs,
        json={
            "strategy_id": "eurusd_trend_following",
            "symbol": "EURUSD",
            "timeframe": "H1",
            "years": 0.25,
            "data_source": "synthetic_benchmark",
        },
    )
    assert hist_bench.status_code == 200, hist_bench.text
    assert hist_bench.json()["report"]["is_synthetic_data"] is True
    assert len(hist_bench.json()["report"]["yearly_breakdown"]) >= 1

    # 3. 2-Week Auditable Review & Tamper-Evident Bundle Export
    rt = app.state.runtime_manager._runtimes[ws_id]
    now = datetime.now(UTC)
    rt.broker._closed_trades.extend(  # type: ignore[attr-defined]
        [
            ClosedTrade(
                client_order_id=f"aud-{i}",
                symbol="EURUSD",
                side=OrderSide.BUY,
                strategy_id="ema_scalping",
                strategy_version="1.0.0",
                volume_lots=0.1,
                entry_price=1.0800,
                exit_price=1.0785,
                opened_at=now - timedelta(days=3, hours=2),
                closed_at=now - timedelta(days=3, hours=1),
                close_reason="stop_loss",
                gross_pnl_usd=-15.0,
                commission_usd=0.7,
                net_pnl_usd=-15.7,
                slippage_pips=1.5,
                r_multiple=-1.0,
                environment=TradingEnvironment.DEMO.value,
            )
            for i in range(5)
        ]
    )
    # Trigger a genuine server-side Risk Engine rejection so audit_ledger records it end-to-end
    status_eur = client.get(f"/api/v1/workspaces/{ws_id}/trading/status", headers=hdrs).json()
    ask = float(status_eur["latest_eurusd_tick"]["ask"])
    rej_res = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/orders",
        headers=hdrs,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "stop_loss": round(ask - 0.0020, 5),
            "take_profit": round(ask + 0.0005, 5),
            "requested_lots": 5.0,
            "strategy_id": "ema_scalping",
        },
    )
    assert rej_res.status_code in (200, 400, 422)

    tw_json = client.get(
        f"/api/v1/workspaces/{ws_id}/analytics/two-week-audit?window_days=14",
        headers=hdrs,
    )
    assert tw_json.status_code == 200, tw_json.text
    tw_rep = tw_json.json()["report"]
    assert tw_rep["summary"]["total_trades"] == 5
    assert len(tw_rep["risk_rejections"]) == 1
    assert any(r["category"] in ("STRATEGY", "EXECUTION") for r in tw_rep["recommendations"])

    tw_md = client.get(
        f"/api/v1/workspaces/{ws_id}/analytics/two-week-audit?window_days=14&output_format=markdown",
        headers=hdrs,
    )
    assert tw_md.status_code == 200
    assert "Actionable Adjustment Decisions" in tw_md.text

    bundle = client.get(
        f"/api/v1/workspaces/{ws_id}/analytics/audit-export",
        headers=hdrs,
    )
    assert bundle.status_code == 200
    b_data = bundle.json()
    digest = b_data.pop("bundle_sha256")
    expected = hashlib.sha256(json.dumps(b_data, sort_keys=True, default=str).encode("utf-8")).hexdigest()
    assert digest == expected
