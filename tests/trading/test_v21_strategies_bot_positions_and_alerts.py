"""V2.1 Tests: 6 Core Strategies, Position Manager, Bot Orchestrator, Alerts, Radar Telemetry & APIs."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.config import Settings
from backend.users.policies import ALL_LEGAL_DOCUMENTS
from shared.constants.markets import OrderSide, TradingEnvironment
from shared.models.trading import Position, Tick
from shared.utilities.time_utils import utc_now
from trading.backtesting.competition import StrategyCompetitionArena
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.economic_calendar.providers import DemoReferenceCalendarProvider
from trading.economic_calendar.service import EconomicCalendarService
from trading.execution.audit import TradeAuditLedger
from trading.execution.bot_runner import AutomationBotOrchestrator, BotAutomationConfig
from trading.execution.engine import ExecutionEngine
from trading.execution.position_manager import LivePositionManager, PositionManagementConfig
from trading.intelligence.radar import CyrvantaRadar, RadarOpportunity
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.alerts import AlertCondition, PriceAlertEngine
from trading.market_data.historical import generate_synthetic_eurusd_m15
from trading.portfolio.manager import PortfolioManager
from trading.risk_engine.engine import RiskEngine
from trading.risk_engine.limits import KillSwitchState, RiskLimits
from trading.strategies.registry import StrategyCoordinator, StrategyRegistry


def _build_client() -> TestClient:
    settings = Settings(
        app_env="test",
        database_url="sqlite:///:memory:",
        rate_limit_requests=300,
    )
    app = create_app(settings=settings)
    return TestClient(app)


def test_six_core_strategies_registered_and_compete_in_arena() -> None:
    registry = StrategyRegistry()
    competitors = registry.core_six_competitors()
    ids = [s.strategy_id for s in competitors]
    assert ids == [
        "eurusd_trend_following",
        "mean_reversion",
        "breakout_strategy",
        "macd_momentum",
        "ema_scalping",
        "smc_structure_pullback",
    ]
    bars = generate_synthetic_eurusd_m15(num_bars=900, seed=77)
    arena = StrategyCompetitionArena(initial_capital_usd=10_000.0)
    report = arena.compete(competitors, bars, symbol="EURUSD", split_ratio=0.70)
    assert len(report.entries) == 6
    assert {e.strategy_id for e in report.entries} == set(ids)


def test_live_position_manager_breakeven_trailing_partial_and_manual_validation() -> None:
    mgr = LivePositionManager(
        PositionManagementConfig(
            break_even_enabled=True,
            break_even_trigger_r=1.0,
            break_even_buffer_pips=2.0,
            trailing_stop_enabled=True,
            trailing_distance_pips=15.0,
            trailing_step_pips=4.0,
            partial_tp_enabled=True,
            partial_tp_trigger_r=1.5,
            partial_tp_close_fraction=0.5,
        )
    )
    pos = Position(
        position_id="pos-1",
        client_order_id="ord-pos-1",
        workspace_id="ws-1",
        symbol="EURUSD",
        side=OrderSide.BUY,
        volume_lots=0.20,
        entry_price=1.08000,
        current_price=1.08050,
        stop_loss=1.07800,  # 20 pips initial risk (1R = 0.00200)
        take_profit=1.08600,
        trailing_stop=True,
        strategy_id="eurusd_trend_following",
        strategy_version="1.0.0",
        opened_at=utc_now(),
    )

    # Invalid manual SL (above current price for BUY) must raise ValueError
    with pytest.raises(ValueError, match="strictly below"):
        mgr.modify_sl_tp(pos, stop_loss=1.08500)

    # Price reaches +1.05R (1.08210) -> Break-Even triggers (and trailing tightens further to 1.08060)
    tick_be = Tick(symbol="EURUSD", bid=1.08210, ask=1.08220, timestamp=utc_now())
    evts1 = mgr.evaluate_position(pos, tick_be)
    assert any(e.action == "break_even" for e in evts1)
    assert pos.stop_loss is not None and pos.stop_loss >= 1.08020

    # Price reaches +2.0R (1.08400) -> Trailing stop ratchets to 1.08250 AND Partial TP scales 50%
    tick_trail = Tick(symbol="EURUSD", bid=1.08400, ask=1.08410, timestamp=utc_now())
    evts2 = mgr.evaluate_position(pos, tick_trail)
    actions = {e.action for e in evts2}
    assert "trailing_stop" in actions
    assert "partial_tp" in actions
    assert pos.stop_loss == pytest.approx(1.08250, abs=1e-5)
    assert pos.volume_lots == pytest.approx(0.10, abs=1e-5)

    # Price pulls back to 1.08300 -> Trailing stop MUST NEVER loosen below 1.08250
    tick_pullback = Tick(symbol="EURUSD", bid=1.08300, ask=1.08310, timestamp=utc_now())
    evts3 = mgr.evaluate_position(pos, tick_pullback)
    assert evts3 == []
    assert pos.stop_loss == pytest.approx(1.08250, abs=1e-5)


def test_bot_orchestrator_assisted_proposals_and_emergency_stop() -> None:
    broker = SimulatedDemoBrokerAdapter()
    risk_engine = RiskEngine(limits=RiskLimits(), kill_switch=KillSwitchState())
    portfolio = PortfolioManager()
    exec_engine = ExecutionEngine(
        broker=broker,
        risk_engine=risk_engine,
        portfolio=portfolio,
        audit_ledger=TradeAuditLedger(),
    )
    registry = StrategyRegistry()
    radar = CyrvantaRadar(
        broker=broker,
        symbol_mapper=broker.symbol_mapper,
        coordinator=StrategyCoordinator(registry),
        intelligence=MarketIntelligenceEngine(),
    )
    cal = EconomicCalendarService(provider=DemoReferenceCalendarProvider())
    bot = AutomationBotOrchestrator(
        workspace_id="ws-demo",
        radar=radar,
        execution_engine=exec_engine,
        calendar_service=cal,
        config=BotAutomationConfig(enabled=True, respect_session_filter=False),
    )

    # Verify Radar returns live scanned_instruments telemetry for all majors
    scan = radar.scan()
    assert scan.instruments_scanned == 7
    assert len(scan.scanned_instruments) == 7
    assert all(
        row.setup_state in {"validated_signal", "near_setup", "monitoring"}
        for row in scan.scanned_instruments
    )

    # Stage a proposal in ASSISTED mode and approve it through Risk Engine
    tick = broker.get_latest_tick("EURUSD")
    opp = RadarOpportunity(
        opportunity_id="rad-test-1",
        symbol="EURUSD",
        category="major",
        direction="bullish",
        timeframe="M15",
        strategy_id="eurusd_trend_following",
        strategy_version="1.0.0",
        market_regime="trending_bullish",
        signal_timestamp=utc_now(),
        entry_price=tick.ask,
        stop_loss=round(tick.ask - 0.0020, 5),
        take_profit=round(tick.ask + 0.0045, 5),
        risk_reward_ratio=2.25,
        signal_quality_score=82.0,
        spread_pips=tick.spread_pips,
        data_freshness_seconds=0.5,
        currency_strength_aligned=True,
        session_context="London",
        risk_assessment="Clean",
        explanation="Test validated bullish trend setup.",
        radar_angle_deg=45.0,
        radar_radius_pct=35.0,
    )
    prop = bot.stage_proposal(opp)
    # Deduplication keeps identical pending proposal single
    assert bot.stage_proposal(opp).proposal_id == prop.proposal_id
    approved = bot.approve_proposal(prop.proposal_id, user_id="trader-1")
    assert approved["risk_approval"]["approved"] is True
    assert approved["proposal"]["status"] == "approved_executed"

    # Emergency Stop halts bot cycles cleanly
    risk_engine.engage_emergency_stop("Unit test halt", actor="test-suite")
    rep = bot.run_cycle()
    assert rep.skipped_reason == "Emergency Stop is active."


def test_price_alert_engine_triggers_on_matching_ticks() -> None:
    engine = PriceAlertEngine()
    a_above = engine.create(
        workspace_id="ws-1",
        symbol="EURUSD",
        condition=AlertCondition.PRICE_ABOVE,
        threshold=1.0900,
        note="Breakout level",
    )
    a_spread = engine.create(
        workspace_id="ws-1",
        symbol="EURUSD",
        condition=AlertCondition.SPREAD_ABOVE,
        threshold=2.5,
        note="Spread spike",
    )
    t_calm = Tick(symbol="EURUSD", bid=1.0850, ask=1.0851, timestamp=utc_now())
    assert engine.evaluate_tick(t_calm) == []

    t_hit = Tick(symbol="EURUSD", bid=1.0910, ask=1.0914, timestamp=utc_now())  # spread 4.0 pips
    fired = engine.evaluate_tick(t_hit)
    fired_ids = {a.alert_id for a in fired}
    assert a_above.alert_id in fired_ids
    assert a_spread.alert_id in fired_ids
    # Does not re-fire once triggered
    assert engine.evaluate_tick(t_hit) == []


@pytest.mark.integration
def test_v21_full_api_policies_brokers_bot_alerts_calculator_and_exports() -> None:
    client = _build_client()

    # 1. All 7 full non-placeholder policy documents load cleanly; traversal is rejected
    for key in ALL_LEGAL_DOCUMENTS:
        resp = client.get(f"/api/v1/policies/{key}")
        assert resp.status_code == 200, key
        body = resp.json()
        assert body["word_count"] >= 240, f"Policy {key} looks too short ({body['word_count']} words)"
        assert "placeholder" not in body["content_markdown"].lower()

    assert client.get("/api/v1/policies/nonexistent_policy").status_code == 404

    # 2. Public $10 adaptive position calculator works without auth
    calc_10 = client.post(
        "/api/v1/calculator/position-size",
        json={
            "symbol": "EURUSD",
            "equity_usd": 10.0,
            "risk_pct": 1.0,
            "stop_loss_pips": 20.0,
            "take_profit_pips": 40.0,
            "account_lot_mode": "mini",
            "adaptive_micro_sizing": True,
        },
    )
    assert calc_10.status_code == 200
    assert calc_10.json()["recommended_lots"] > 0
    assert calc_10.json()["estimated_risk_usd"] <= 0.101
    assert calc_10.json()["effective_lot_mode"] in {"cent", "nano"}

    # 3. Register + Login
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "v21@cyrvanta.io",
            "full_name": "V21 Architect",
            "password": "StrongPassword!2026",
            "age": 30,
            "country_code": "US",
            "accept_required_policies": True,
        },
    )
    assert reg.status_code == 201
    ws_id = reg.json()["workspace"]["id"]
    tok = client.post(
        "/api/v1/auth/login",
        json={"email": "v21@cyrvanta.io", "password": "StrongPassword!2026"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # 4. Broker Connection create (MT5 Demo with encrypted password), mask check, test, activate, delete
    b_sim = client.post(
        f"/api/v1/workspaces/{ws_id}/brokers",
        headers=headers,
        json={
            "broker_type": "simulated_demo",
            "account_label": "CYRVANTA Internal Demo",
            "server_name": "cyrvanta-sim-demo",
            "environment": TradingEnvironment.DEMO.value,
            "credentials": {"account_lot_mode": "cent", "magic_number": 777001},
        },
    )
    assert b_sim.status_code == 201
    sim_id = b_sim.json()["id"]

    b_mt5 = client.post(
        f"/api/v1/workspaces/{ws_id}/brokers",
        headers=headers,
        json={
            "broker_type": "mt5_bridge",
            "account_label": "ICMarkets MT5 Demo",
            "server_name": "ICMarketsSC-Demo",
            "environment": TradingEnvironment.DEMO.value,
            "credentials": {
                "mt5_login": "50981234",
                "mt5_password": "SuperSecretPassword!99",
                "bridge_url": "http://127.0.0.1:19999",
                "bridge_api_key": "secret-bridge-key",
                "account_lot_mode": "mini",
                "magic_number": 202699,
                "max_slippage_pips": 2.0,
                "auto_trade_enabled": True,
            },
        },
    )
    assert b_mt5.status_code == 201
    mt5_body = b_mt5.json()
    assert mt5_body["login_masked"] == "****1234"
    assert "SuperSecretPassword" not in str(mt5_body)
    assert "secret-bridge-key" not in str(mt5_body)

    # Test Simulated Demo -> honestly reachable=True
    test_sim = client.post(f"/api/v1/workspaces/{ws_id}/brokers/{sim_id}/test", headers=headers)
    assert test_sim.status_code == 200
    assert test_sim.json()["reachable"] is True
    assert test_sim.json()["symbols_detected"] >= 110

    # Test unreachable MT5 Bridge -> honestly reachable=False (NEVER faked!)
    test_mt5 = client.post(f"/api/v1/workspaces/{ws_id}/brokers/{mt5_body['id']}/test", headers=headers)
    assert test_mt5.status_code == 200
    assert test_mt5.json()["reachable"] is False

    # Activate + Delete
    act = client.put(f"/api/v1/workspaces/{ws_id}/brokers/{mt5_body['id']}/activate", headers=headers)
    assert act.status_code == 200
    assert act.json()["is_active"] is True
    assert (
        client.delete(f"/api/v1/workspaces/{ws_id}/brokers/{mt5_body['id']}", headers=headers).status_code
        == 200
    )

    # 5. Open a Demo position, modify SL/TP live, close it, and download CSV & JSON exports
    status_res = client.get(f"/api/v1/workspaces/{ws_id}/trading/status", headers=headers).json()
    ask = status_res["latest_eurusd_tick"]["ask"]
    order_res = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/orders",
        headers=headers,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "stop_loss": round(ask - 0.0025, 5),
            "take_profit": round(ask + 0.0060, 5),
            "trailing_stop": True,
        },
    )
    assert order_res.status_code == 200
    assert order_res.json()["risk_approval"]["approved"] is True

    positions = client.get(f"/api/v1/workspaces/{ws_id}/trading/positions", headers=headers).json()[
        "positions"
    ]
    assert len(positions) == 1
    pos_id = positions[0]["position_id"]

    mod = client.put(
        f"/api/v1/workspaces/{ws_id}/trading/positions/{pos_id}",
        headers=headers,
        json={"stop_loss": round(ask - 0.0018, 5), "take_profit": round(ask + 0.0075, 5)},
    )
    assert mod.status_code == 200
    assert mod.json()["position"]["stop_loss"] == pytest.approx(round(ask - 0.0018, 5), abs=1e-5)

    assert (
        client.post(
            f"/api/v1/workspaces/{ws_id}/trading/positions/{pos_id}/close", headers=headers
        ).status_code
        == 200
    )

    csv_resp = client.get(f"/api/v1/workspaces/{ws_id}/analytics/export.csv", headers=headers)
    assert csv_resp.status_code == 200
    assert "trade_id,symbol,side" in csv_resp.text
    assert "EURUSD" in csv_resp.text

    audit_resp = client.get(f"/api/v1/workspaces/{ws_id}/audit/export.json", headers=headers)
    assert audit_resp.status_code == 200
    assert audit_resp.json()["record_count"] >= 1

    # 6. Bot status, config update, cycle execution, Alerts CRUD & 6-Way Arena API
    assert (
        client.put(
            f"/api/v1/workspaces/{ws_id}/trading/bot/config",
            headers=headers,
            json={
                "enabled": True,
                "magic_number": 303030,
                "position_management": {"trailing_distance_pips": 22.0},
            },
        ).status_code
        == 200
    )
    bot_stat = client.get(f"/api/v1/workspaces/{ws_id}/trading/bot/status", headers=headers).json()
    assert bot_stat["config"]["magic_number"] == 303030
    assert bot_stat["config"]["position_management"]["trailing_distance_pips"] == 22.0

    cyc = client.post(f"/api/v1/workspaces/{ws_id}/trading/bot/cycle", headers=headers)
    assert cyc.status_code == 200

    al = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/alerts",
        headers=headers,
        json={"symbol": "EURUSD", "condition": "price_above", "threshold": 0.5, "note": "Immediate trigger"},
    )
    assert al.status_code == 201
    ev = client.post(f"/api/v1/workspaces/{ws_id}/trading/alerts/evaluate", headers=headers)
    assert ev.status_code == 200
    assert ev.json()["triggered_count"] == 1

    arena_res = client.post(
        f"/api/v1/workspaces/{ws_id}/strategies/arena/run",
        headers=headers,
        json={"symbol": "EURUSD", "num_bars": 800, "seed": 42},
    )
    assert arena_res.status_code == 200
    assert len(arena_res.json()["entries"]) == 6
