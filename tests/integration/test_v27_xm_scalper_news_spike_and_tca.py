"""Integration & unit verification for v1.2.8:
- $100 realistic XM scalping end-to-end & Realistic Scalper vs Normal Trading presets
- Real MT5 execution worker hardening (XM FOK/IOC filling mode, GOLD/micro alias, pending orders)
- Page-load latency fix (cached 112-pair seed + MT5BridgeClient offline circuit-breaker)
- News First-Spike Reaction & Buy/Sell Predictor
- VPIN Order-Flow Toxicity Slicer & Post-Trade TCA (Implementation Shortfall)
"""

from __future__ import annotations

import time
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.config import Settings
from shared.constants.markets import OrderSide, Timeframe
from shared.models.trading import OHLCVBar, Position
from shared.utilities.time_utils import utc_now
from trading.brokers.mt5 import windows_mt5_worker as mt5_worker
from trading.brokers.mt5.bridge_client import MT5BridgeClient
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.execution.position_manager import LivePositionManager, PositionManagementConfig
from trading.news_intelligence.spike_predictor import NewsFirstSpikePredictor


def _make_test_client(tmp_path: Any) -> TestClient:
    db_file = tmp_path / "v27_test.db"
    settings = Settings(
        environment="test",
        database_url=f"sqlite:///{db_file}",
        jwt_secret="test-jwt-secret-key-at-least-32-chars-long-v27",
        encryption_key=Fernet.generate_key().decode("utf-8"),
        allow_live_trading=False,
        rate_limit_requests=500,
    )
    app = create_app(settings)
    return TestClient(app)


def _register_and_get_workspace(client: TestClient) -> tuple[dict[str, str], str]:
    r = client.post(
        "/api/v1/auth/register",
        json={
            "email": "scalper100@cyrvanta.io",
            "password": "StrongPassword!2026",
            "full_name": "XM Scalper Trader",
            "workspace_name": "XM $100 Scalping Desk",
            "age": 30,
            "country_code": "KE",
            "accept_required_policies": True,
        },
    )
    assert r.status_code in (200, 201), r.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "scalper100@cyrvanta.io", "password": "StrongPassword!2026"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    ws_resp = client.get("/api/v1/workspaces", headers=headers)
    assert ws_resp.status_code == 200
    ws_body = ws_resp.json()
    ws_list = ws_body["workspaces"] if isinstance(ws_body, dict) else ws_body
    ws_id = ws_list[0]["id"]
    return headers, ws_id


def test_100_usd_realistic_scalper_and_tca_end_to_end(tmp_path: Any) -> None:
    """Verify $100 account can switch to Realistic Scalper Mode, scalp safely, and produce Post-Trade TCA."""
    client = _make_test_client(tmp_path)
    headers, ws_id = _register_and_get_workspace(client)

    # 1. Set realistic $100 demo balance
    cap = client.put(
        f"/api/v1/workspaces/{ws_id}/trading/demo-capital",
        headers=headers,
        json={"balance_usd": 100.0},
    )
    assert cap.status_code == 200, cap.text
    assert cap.json()["account"]["balance_usd"] == pytest.approx(100.0)

    # 2. Switch to Realistic Scalper Mode
    style_res = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/style",
        headers=headers,
        json={"style": "realistic_scalper", "account_balance_hint_usd": 100.0},
    )
    assert style_res.status_code == 200, style_res.text
    body = style_res.json()
    assert body["style"] == "realistic_scalper"
    assert body["bot_config"]["trading_style"] == "realistic_scalper"
    assert body["bot_config"]["scalping_mode_enabled"] is True
    assert body["bot_config"]["position_management"]["max_hold_minutes"] == 45
    assert body["risk_limits"]["max_spread_pips"] == pytest.approx(1.6)
    assert body["risk_limits"]["account_lot_mode"] == "micro"

    # 3. Preview and execute a realistic $100 scalp on EURUSD (10p SL -> ~$1.50 risk, 18p TP -> 1.8R)
    st = client.get(f"/api/v1/workspaces/{ws_id}/trading/status", headers=headers)
    assert st.status_code == 200
    st_json = st.json()
    tick_obj = st_json.get("latest_eurusd_tick") or st_json.get("latest_tick")
    ask = float(tick_obj["ask"])
    sl = round(ask - 0.0010, 5)
    tp = round(ask + 0.0018, 5)

    order_res = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/orders",
        headers=headers,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "order_type": "market",
            "stop_loss": sl,
            "take_profit": tp,
            "trailing_stop": True,
            "strategy_id": "realistic_scalper_m5",
        },
    )
    assert order_res.status_code == 200, order_res.text
    ord_json = order_res.json()
    assert ord_json["risk_approval"]["approved"] is True, ord_json["risk_approval"]
    approved_lots = float(ord_json["risk_approval"]["approved_lots"])
    assert 0.001 <= approved_lots <= 0.05  # Safe micro/0.01 sizing for $100 equity
    exec_obj = ord_json.get("execution") or ord_json.get("execution_report")
    pos_id = exec_obj["position_id"]
    assert pos_id

    # 4. Close the scalp position and verify Post-Trade TCA
    close_res = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/positions/{pos_id}/close",
        headers=headers,
    )
    assert close_res.status_code == 200, close_res.text

    tca_res = client.get(f"/api/v1/workspaces/{ws_id}/analytics/tca", headers=headers)
    assert tca_res.status_code == 200, tca_res.text
    tca = tca_res.json()
    assert tca["trade_count"] >= 1
    assert tca["execution_grade"] in {"A", "B", "C", "D"}
    assert tca["total_cost_drag_usd"] >= 0.0
    assert len(tca["by_symbol"]) >= 1

    # 5. Verify VPIN Order-Flow Toxicity & Execution Slicer API
    micro_res = client.get(
        f"/api/v1/workspaces/{ws_id}/execution/microstructure",
        headers=headers,
        params={"symbol": "EURUSD", "lots": 0.05, "side": "buy"},
    )
    assert micro_res.status_code == 200, micro_res.text
    micro = micro_res.json()
    assert 0.0 <= micro["vpin_score"] <= 100.0
    assert micro["recommended_style"] in {
        "INSTANT_MARKET",
        "PASSIVE_LIMIT",
        "TWAP_3_SLICE",
        "HOLD_TOXIC_FLOW",
    }
    assert len(micro["slices"]) >= 1

    # 6. Verify News First-Spike Reaction API
    spike_res = client.get(
        f"/api/v1/workspaces/{ws_id}/news/spike-analysis",
        headers=headers,
        params={"symbol": "EURUSD", "include_radar": "true"},
    )
    assert spike_res.status_code == 200, spike_res.text
    spike_json = spike_res.json()
    assert spike_json["analysis"]["verdict"] in {"BUY", "SELL", "WAIT_FADE_RISK", "NEUTRAL"}
    assert len(spike_json["multi_pair_radar"]) >= 4

    # 7. Switch back to Normal Trading Mode cleanly
    norm_res = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/style",
        headers=headers,
        json={"style": "normal_trading", "account_balance_hint_usd": 100.0},
    )
    assert norm_res.status_code == 200
    assert norm_res.json()["bot_config"]["trading_style"] == "normal_trading"
    assert norm_res.json()["bot_config"]["scalping_mode_enabled"] is False
    assert norm_res.json()["bot_config"]["position_management"]["max_hold_minutes"] is None


def test_scalper_time_stop_expiration() -> None:
    """Verify LivePositionManager flags expired scalp positions past max_hold_minutes."""
    pm = LivePositionManager(PositionManagementConfig(max_hold_minutes=30))
    now = utc_now()
    old_pos = Position(
        position_id="pos-1",
        client_order_id="cid-1",
        symbol="EURUSD",
        side=OrderSide.BUY,
        volume_lots=0.01,
        entry_price=1.0850,
        current_price=1.0852,
        stop_loss=1.0840,
        take_profit=1.0868,
        opened_at=now - timedelta(minutes=35),
        strategy_id="scalp",
    )
    fresh_pos = old_pos.model_copy(update={"position_id": "pos-2", "opened_at": now - timedelta(minutes=10)})
    assert pm.is_time_expired(old_pos, now=now) is True
    assert pm.is_time_expired(fresh_pos, now=now) is False


def test_news_first_spike_predictor_continuation_vs_stop_hunt() -> None:
    """Verify NewsFirstSpikePredictor distinguishes clean continuation impulse vs stop-hunt wick."""
    predictor = NewsFirstSpikePredictor()
    base_time = utc_now() - timedelta(hours=8)

    def _make_bars(spike_open: float, spike_high: float, spike_low: float, spike_close: float) -> list[OHLCVBar]:
        bars: list[OHLCVBar] = []
        px = 1.0800
        for i in range(28):
            bars.append(
                OHLCVBar(
                    symbol="EURUSD",
                    timeframe=Timeframe.M15,
                    timestamp=base_time + timedelta(minutes=15 * i),
                    open=px,
                    high=px + 0.0005,
                    low=px - 0.0005,
                    close=px + 0.0001,
                    volume=120.0,
                    spread_pips=1.0,
                )
            )
            px += 0.00005
        # Insert news spike bar + 2 follow-through bars
        bars.append(
            OHLCVBar(
                symbol="EURUSD",
                timeframe=Timeframe.M15,
                timestamp=base_time + timedelta(minutes=15 * 28),
                open=spike_open,
                high=spike_high,
                low=spike_low,
                close=spike_close,
                volume=680.0,
                spread_pips=1.8,
            )
        )
        for j in (29, 30):
            bars.append(
                OHLCVBar(
                    symbol="EURUSD",
                    timeframe=Timeframe.M15,
                    timestamp=base_time + timedelta(minutes=15 * j),
                    open=spike_close,
                    high=spike_close + 0.0004,
                    low=spike_close - 0.0003,
                    close=spike_close + 0.0002,
                    volume=260.0,
                    spread_pips=1.1,
                )
            )
        return bars

    # 1. Clean bullish news impulse (strong 35p body, tiny 3p upper wick + dovish USD miss -> BUY EURUSD)
    bull_bars = _make_bars(1.0815, 1.0853, 1.0813, 1.0850)
    cal_events = [
        {"currency": "USD", "title": "US Non-Farm Payrolls (NFP)", "impact": "high", "actual": "110K", "consensus": "190K"}
    ]
    res_buy = predictor.analyze_symbol(
        symbol="EURUSD",
        bars=bull_bars,
        calendar_events=cal_events,
        news_items=[],
    )
    assert res_buy["verdict"] == "BUY"
    assert res_buy["pattern"] == "CONTINUATION_IMPULSE"
    assert res_buy["confidence_pct"] >= 70.0
    assert res_buy["trade_plan"] is not None
    assert res_buy["trade_plan"]["side"] == "buy"

    # 2. Violent stop-hunt rejection wick (35p upper spike closing near open -> WAIT_FADE_RISK)
    hunt_bars = _make_bars(1.0815, 1.0855, 1.0812, 1.0820)
    res_hunt = predictor.analyze_symbol(
        symbol="EURUSD",
        bars=hunt_bars,
        calendar_events=[],
        news_items=[],
    )
    assert res_hunt["verdict"] == "WAIT_FADE_RISK"
    assert res_hunt["pattern"] == "STOP_HUNT_REVERSAL"


def test_mt5_worker_xm_filling_mode_aliases_and_pending_orders(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify real MT5 worker resolves XM aliases (GOLD, EURUSDmicro), FOK/IOC bitmask & pending orders."""
    sent_requests: list[dict[str, Any]] = []

    class FakeMT5:
        ACCOUNT_TRADE_MODE_DEMO = 0
        ORDER_FILLING_FOK = 0
        ORDER_FILLING_IOC = 1
        ORDER_FILLING_RETURN = 2
        TRADE_ACTION_DEAL = 1
        TRADE_ACTION_PENDING = 5
        ORDER_TYPE_BUY = 0
        ORDER_TYPE_SELL = 1
        ORDER_TYPE_BUY_LIMIT = 2
        ORDER_TYPE_SELL_LIMIT = 3
        ORDER_TYPE_BUY_STOP = 4
        ORDER_TYPE_SELL_STOP = 5
        ORDER_TIME_GTC = 0
        TRADE_RETCODE_DONE = 10009
        TRADE_RETCODE_PLACED = 10008

        def symbol_info(self, name: str) -> Any:
            if name == "GOLD":
                return SimpleNamespace(name="GOLD", visible=False, filling_mode=1, point=0.01, digits=2)
            if name == "EURUSDmicro":
                return SimpleNamespace(name="EURUSDmicro", visible=True, filling_mode=2, point=0.00001, digits=5)
            return None

        def symbol_select(self, name: str, enable: bool) -> bool:
            return True

        def symbol_info_tick(self, name: str) -> Any:
            if name == "GOLD":
                return SimpleNamespace(bid=2650.0, ask=2650.3, time=1796800000)
            if name == "EURUSDmicro":
                return SimpleNamespace(bid=1.0850, ask=1.0851, time=1796800000)
            return None

        def order_send(self, req: dict[str, Any]) -> Any:
            sent_requests.append(req)
            return SimpleNamespace(retcode=10009, order=99001, price=req["price"], volume=req["volume"])

    fake = FakeMT5()
    assert mt5_worker._resolve_mt5_symbol(fake, "XAUUSD") == "GOLD"
    assert mt5_worker._resolve_mt5_symbol(fake, "EURUSD") == "EURUSDmicro"
    assert mt5_worker._resolve_filling_mode(fake, fake.symbol_info("GOLD")) == fake.ORDER_FILLING_FOK
    assert mt5_worker._resolve_filling_mode(fake, fake.symbol_info("EURUSDmicro")) == fake.ORDER_FILLING_IOC

    monkeypatch.setattr(mt5_worker, "_load_mt5", lambda: fake)
    monkeypatch.setattr(mt5_worker, "_DEMO_ONLY_ENFORCED", True)

    # Submit a pending BUY LIMIT on XAUUSD -> resolves to GOLD + FOK + TRADE_ACTION_PENDING
    res = mt5_worker.mt5_submit_order(
        {
            "environment": "demo",
            "symbol": "XAUUSD",
            "side": "buy",
            "order_type": "limit",
            "approved_lots": 0.01,
            "requested_price": 2645.0,
            "stop_loss": 2635.0,
            "take_profit": 2665.0,
            "client_order_id": "cid-gold-lim",
        }
    )
    assert res["status"] == "submitted"
    assert sent_requests[-1]["symbol"] == "GOLD"
    assert sent_requests[-1]["action"] == fake.TRADE_ACTION_PENDING
    assert sent_requests[-1]["type"] == fake.ORDER_TYPE_BUY_LIMIT
    assert sent_requests[-1]["type_filling"] == fake.ORDER_FILLING_FOK


def test_latency_fix_cached_demo_seed_and_bridge_fast_fail() -> None:
    """Verify cached 112-pair seed boots fast and offline MT5BridgeClient trips 10s circuit-breaker."""
    # Warm cache once
    _ = SimulatedDemoBrokerAdapter()
    t0 = time.perf_counter()
    _ = SimulatedDemoBrokerAdapter()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 250.0, f"Cached SimulatedDemoBrokerAdapter took {elapsed_ms:.1f}ms (expected <250ms)"

    calls = {"n": 0}

    def _failing_handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        raise httpx.ConnectError("Connection refused", request=request)

    bridge = MT5BridgeClient(
        base_url="http://127.0.0.1:18799",
        api_key="test-key",
        transport=httpx.MockTransport(_failing_handler),
    )
    assert bridge.health_check() is False
    assert calls["n"] == 1
    # Second call within cooldown must fast-fail WITHOUT hitting transport again
    assert bridge.health_check() is False
    assert calls["n"] == 1
    # Explicit force=True bypasses cooldown (e.g. Test Connection button)
    assert bridge.health_check(force=True) is False
    assert calls["n"] == 2
