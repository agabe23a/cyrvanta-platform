"""Deterministic Unit & Integration Tests for Rival Innovations #1, #5 & Smart A+ 4-Leg Scalp Burst:
1. Shadow Playbook Counterfactual Twin + MAE/MFE Forensics + Strict Demo vs. Live Isolation.
2. Human-in-the-Loop Hybrid Copilot (BE/Multi-TP/Pre-News De-Risk/Weekend Guard) & Prop-Shield Copier.
3. Smart & Strict A+ 4-Leg Same-Pair Scalp Burst (Risk-Split Conservation + Immediate Cut Guard).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.config import Settings
from shared.constants.markets import OrderSide, TradingEnvironment
from shared.models.trading import Position, Tick
from trading.analytics.shadow_playbook import ShadowPlaybookEngine
from trading.execution.hybrid_copilot import HybridCopilotEngine, PropFollowerAccount
from trading.execution.scalp_burst import SmartScalpBurstEngine


def test_shadow_playbook_counterfactual_mae_mfe_and_demo_live_isolation() -> None:
    engine = ShadowPlaybookEngine()

    # Demo trade: BUY EURUSD @ 1.0850, SL 1.0830 (20p), TP 1.0890 (40p), 0.50 lots ($5/pip)
    engine.register_entry(
        trade_id="pos-demo-1",
        symbol="EURUSD",
        side=OrderSide.BUY,
        entry_price=1.0850,
        stop_loss=1.0830,
        take_profit=1.0890,
        lots=0.50,
        environment=TradingEnvironment.DEMO,
    )
    # Price dipped -6 pips (MAE) then rallied +40 pips to TP (MFE = 2.0R)
    engine.update_excursion(trade_id="pos-demo-1", current_price=1.0844, environment=TradingEnvironment.DEMO)
    engine.update_excursion(trade_id="pos-demo-1", current_price=1.0890, environment=TradingEnvironment.DEMO)
    # Trader panicked and exited early at +10 pips ($50) instead of letting Shadow Twin bank TP ($200)
    closed = engine.close_trade(
        trade_id="pos-demo-1",
        actual_exit_price=1.0860,
        realized_pnl_usd=50.0,
        environment=TradingEnvironment.DEMO,
    )
    assert closed is not None
    assert closed.mfe_pips == pytest.approx(40.0, abs=0.2)
    assert closed.mae_pips == pytest.approx(6.0, abs=0.2)
    assert closed.deviation_tag == "EARLY_EXIT"
    assert closed.shadow_pnl_usd == pytest.approx(200.0, abs=1.0)
    assert closed.emotional_delta_usd == pytest.approx(-150.0, abs=1.0)
    assert closed.exit_efficiency_pct == pytest.approx(25.0, abs=1.0)

    # Strict Demo vs. Live isolation: Live summary must remain completely zero
    demo_sum = engine.summary(environment=TradingEnvironment.DEMO)
    live_sum = engine.summary(environment=TradingEnvironment.LIVE)
    assert demo_sum["closed_shadow_twins"] == 1
    assert demo_sum["early_exit_count"] == 1
    assert live_sum["closed_shadow_twins"] == 0
    assert live_sum["realized_pnl_usd"] == 0.0


def test_hybrid_copilot_hygiene_and_prop_shield_multi_account_copier() -> None:
    copilot = HybridCopilotEngine()
    now = datetime(2026, 12, 3, 13, 25, tzinfo=UTC)

    pos = Position(
        position_id="p-1",
        client_order_id="cli-p1",
        symbol="EURUSD",
        side=OrderSide.BUY,
        volume_lots=0.50,
        entry_price=1.0850,
        current_price=1.0882,
        stop_loss=1.0830,
        take_profit=1.0910,
        unrealized_pnl_usd=160.0,
        opened_at=now,
    )
    tick = Tick(symbol="EURUSD", timestamp=now, bid=1.0882, ask=1.0883, pip_size=0.0001)

    # 1. Pre-News De-Risk takes priority when CPI is imminent
    news_actions = copilot.evaluate_hygiene(
        positions=[pos],
        ticks={"EURUSD": tick},
        active_high_impact_news={"EURUSD": ["USD CPI YoY"]},
        now=now,
    )
    assert len(news_actions) == 1
    assert news_actions[0].action == "PRE_NEWS_DERISK"
    assert news_actions[0].close_fraction_pct == 50.0

    # 2. Without news, +1.6R profit triggers PARTIAL_TP_1 (40%) + MOVE_TO_BE
    normal_actions = copilot.evaluate_hygiene(positions=[pos], ticks={"EURUSD": tick}, now=now)
    codes = {a.action for a in normal_actions}
    assert "PARTIAL_TP_1" in codes
    assert "MOVE_TO_BE" in codes

    # 3. Prop-Shield Multi-Account Copier skips account near daily loss limit & throttles DD account
    copilot.upsert_follower(
        PropFollowerAccount(
            account_id="near_breach",
            label="FTMO Near Daily Cap",
            environment="demo",
            balance_usd=100_000.0,
            equity_usd=95_800.0,
            daily_loss_used_pct=4.2,
            max_daily_loss_pct=4.5,
            drawdown_pct=4.2,
            risk_per_trade_pct=0.5,
        )
    )
    plan = copilot.plan_prop_copy(
        symbol="EURUSD",
        side=OrderSide.BUY,
        entry_price=1.0850,
        stop_loss=1.0830,
        take_profit=1.0890,
        environment=TradingEnvironment.DEMO,
    )
    by_id = {a["account_id"]: a for a in plan["allocations"]}
    assert by_id["near_breach"]["status"] == "SKIPPED_PROP_SHIELD"
    assert by_id["near_breach"]["lots"] == 0.0
    assert by_id["prop_ftmo_demo"]["status"] == "READY_TO_COPY"
    assert by_id["prop_ftmo_demo"]["lots"] > 0


def test_smart_a_plus_4_leg_scalp_burst_strict_gate_and_immediate_cut(tmp_path: Path) -> None:
    burst_eng = SmartScalpBurstEngine()
    # Non-A+ setup MUST be rejected strictly
    with pytest.raises(ValueError, match="strict A\\+"):
        burst_eng.plan_burst(
            symbol="EURUSD",
            side=OrderSide.BUY,
            entry_price=1.0850,
            stop_loss=1.0830,
            total_approved_lots=0.40,
            total_risk_pct=1.0,
            setup_grade="B",
            confluence_pct=65.0,
            entry_spread_pips=0.8,
        )

    # Full API end-to-end test: launch 4-leg A+ burst -> verify 4 open positions conserving 1x risk -> Immediate Cut All 4!
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'v25_burst.db'}",
        enable_background_worker=False,
    )
    app = create_app(settings)
    client = TestClient(app)

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "scalper_v25@cyrvanta.demo",
            "full_name": "Veteran Scalper",
            "password": "StrongPassword!2026",
            "workspace_name": "Scalp Desk",
            "age": 30,
            "country_code": "US",
            "accept_required_policies": True,
        },
    )
    assert reg.status_code == 201
    tok = client.post(
        "/api/v1/auth/login",
        json={"email": "scalper_v25@cyrvanta.demo", "password": "StrongPassword!2026"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    ws_id = client.get("/api/v1/workspaces", headers=headers).json()[0]["id"]

    # Fetch live EURUSD tick so stop loss is exactly 20 pips below entry
    rt = app.state.runtime_manager._runtimes.get(ws_id)
    if rt is None:
        client.get(f"/api/v1/workspaces/{ws_id}/trading/status", headers=headers)
        rt = app.state.runtime_manager._runtimes[ws_id]
    entry_ask = float(rt.broker.get_latest_tick("EURUSD").ask)
    sl_px = round(entry_ask - 0.0020, 5)

    # Launch strict A+ 4-Leg Scalp Burst
    res = client.post(
        f"/api/v1/workspaces/{ws_id}/scalp-burst/execute",
        headers=headers,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "stop_loss": sl_px,
            "setup_grade": "A+",
            "confluence_pct": 88.0,
            "legs_count": 4,
            "immediate_cut_adverse_r": 0.45,
            "max_hold_seconds": 300,
            "explicit_confirmed": True,
        },
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["legs_filled"] == 4
    burst = payload["burst"]
    # Risk Conservation Law: total combined risk across all 4 legs <= 1.0% single-trade budget!
    assert burst["total_risk_pct"] <= 1.0 + 1e-4
    assert len(burst["position_ids"]) == 4

    # Verify Shadow Playbook automatically spawned 4 live twins
    sh = client.get(f"/api/v1/workspaces/{ws_id}/shadow-playbook", headers=headers).json()
    assert sh["open_shadow_twins"] == 4

    # Verify Immediate-Cut adverse snap detector math
    burst_id = burst["burst_id"]
    now = datetime.now(UTC) + timedelta(seconds=30)
    adverse_tick = Tick(
        symbol="EURUSD",
        timestamp=now,
        bid=round(entry_ask - 0.0012, 5),
        ask=round(entry_ask - 0.0011, 5),
        pip_size=0.0001,
    )
    rt = app.state.runtime_manager._runtimes[ws_id]
    should_cut, reason = rt.scalp_burst.check_immediate_cut(
        burst_id=burst_id,
        tick=adverse_tick,
        open_positions=rt.broker.get_open_positions(),
        now=now,
    )
    assert should_cut is True
    assert reason is not None and "Adverse snap" in reason

    # 1-Click Immediate Cut atomically closes all 4 legs
    cut = client.post(f"/api/v1/workspaces/{ws_id}/scalp-burst/{burst_id}/cut-now", headers=headers)
    assert cut.status_code == 200
    assert cut.json()["legs_closed"] == 4

    pos_after = client.get(f"/api/v1/workspaces/{ws_id}/trading/positions", headers=headers).json()
    assert pos_after["count"] == 0

    # Shadow Playbook now shows 4 closed twins with MAE/MFE computed, and 4 consecutive losing fills activated Loss-Streak Pause
    sh_after = client.get(f"/api/v1/workspaces/{ws_id}/shadow-playbook", headers=headers).json()
    assert sh_after["closed_shadow_twins"] == 4
    r_stat = client.get(f"/api/v1/workspaces/{ws_id}/risk/status", headers=headers).json()
    if r_stat["guardrails_telemetry"]["loss_streak_pause_active"]:
        clr = client.post(f"/api/v1/workspaces/{ws_id}/risk/loss-streak/reset", headers=headers)
        assert clr.status_code == 200

    # Radar one-click order (on non-USD/non-EUR AUDJPY) must register in Shadow Playbook & occupy 1 open slot
    audjpy_bid = float(rt.broker.get_latest_tick("AUDJPY").bid)
    r_click = client.post(
        f"/api/v1/workspaces/{ws_id}/radar/one-click-order",
        headers=headers,
        json={
            "symbol": "AUDJPY",
            "side": "buy",
            "stop_loss": round(audjpy_bid - 0.25, 3),
            "take_profit": round(audjpy_bid + 0.55, 3),
            "setup_grade": "A+",
            "confluence_pct": 85.0,
            "strict_a_plus_only": True,
        },
    )
    assert r_click.status_code == 200, r_click.text
    assert r_click.json()["risk_approval"]["approved"] is True, r_click.json()["risk_approval"]
    sh_after_click = client.get(f"/api/v1/workspaces/{ws_id}/shadow-playbook", headers=headers).json()
    assert sh_after_click["open_shadow_twins"] == 1

    # Launching a 4-leg A+ burst with 1 pre-existing open position (AUDJPY) must still fill all 4 legs!
    gbp_ask = float(rt.broker.get_latest_tick("GBPUSD").ask)
    res2 = client.post(
        f"/api/v1/workspaces/{ws_id}/scalp-burst/execute",
        headers=headers,
        json={
            "symbol": "GBPUSD",
            "side": "buy",
            "stop_loss": round(gbp_ask - 0.0020, 5),
            "setup_grade": "A+",
            "confluence_pct": 90.0,
            "legs_count": 4,
            "immediate_cut_adverse_r": 0.45,
            "max_hold_seconds": 300,
            "explicit_confirmed": True,
        },
    )
    assert res2.status_code == 200, res2.text
    assert res2.json()["legs_filled"] == 4, res2.json()["leg_reports"]

    # Verify ScalpBurstStateModel persists across full app restart
    app2 = create_app(settings)
    client2 = TestClient(app2)
    bursts2 = client2.get(f"/api/v1/workspaces/{ws_id}/scalp-bursts", headers=headers)
    assert bursts2.status_code == 200
    assert len(bursts2.json()["bursts"]) >= 2
