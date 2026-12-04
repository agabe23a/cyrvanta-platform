"""Deterministic Unit & Integration Tests for Target Upgrades:
1. Lot & risk sizing math (including non-USD account currency conversion & $10+ micro-sizing).
2. Automatic Drawdown Throttle math (100% -> 40% past 2% DD, gradual recovery, never >100%).
3. Multi-Timeframe Voting hard pre-trade blocks & Adaptive Learner auto-benching.
4. Tap-to-Trade free-text signal parser, alias resolution & shareable encoded links.
5. Strict Demo vs. Live isolation across Risk, Adaptive Learner & 6 Specialist Desks.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.config import Settings
from shared.constants.markets import AccountLotMode, OrderSide, Timeframe, TradingEnvironment
from shared.models.trading import AccountSnapshot, OrderRequest, Tick
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.intelligence.signal_parser import (
    decode_signal_payload,
    encode_signal_payload,
    parse_tap_signal,
)
from trading.risk_engine.drawdown_throttle import DrawdownThrottle
from trading.risk_engine.engine import RiskEngine
from trading.risk_engine.limits import KillSwitchState, RiskLimits
from trading.risk_engine.sizer import PositionSizer
from trading.strategies.adaptive_learner import AdaptiveStrategyLearner
from trading.strategies.registry import StrategyCoordinator, StrategyRegistry
from trading.strategies.specialist_desks import SpecialistDesksCoordinator
from trading.strategies.voting_engine import MultiTimeframeVotingEngine


def test_deterministic_lot_sizing_and_account_currency_conversion() -> None:
    sizer = PositionSizer()
    # Standard USD account: $10,000 equity, 1% risk = $100, 20 pip SL on EURUSD ($10/pip/lot) => 0.50 lots
    res_usd = sizer.calculate(
        symbol="EURUSD",
        equity_usd=10_000.0,
        entry_price=1.0850,
        stop_loss=1.0830,
        risk_pct=1.0,
        max_position_lots=5.0,
    )
    assert res_usd.lots == pytest.approx(0.50, abs=0.01)
    assert res_usd.risk_pct <= 1.0 + 1e-4

    # EUR account: €10,000 at EUR/USD = 1.10 => $11,000 equivalent => 1% risk = $110 => 0.55 lots
    res_eur = sizer.calculate(
        symbol="EURUSD",
        equity_usd=10_000.0,
        entry_price=1.0850,
        stop_loss=1.0830,
        risk_pct=1.0,
        max_position_lots=5.0,
        account_currency="EUR",
        account_to_usd_rate=1.10,
    )
    assert res_eur.lots == pytest.approx(0.55, abs=0.01)
    assert res_eur.lots > res_usd.lots

    # Adaptive $10 micro-capital sizing never violates 1% risk ceiling
    res_micro = sizer.calculate(
        symbol="EURUSD",
        equity_usd=10.0,
        entry_price=1.0850,
        stop_loss=1.0830,
        risk_pct=1.0,
        max_position_lots=1.0,
        account_lot_mode=AccountLotMode.STANDARD,
        adaptive_micro_sizing=True,
    )
    assert res_micro.lots > 0
    assert res_micro.risk_pct <= 1.0 + 1e-4


def test_drawdown_throttle_math_and_gradual_recovery() -> None:
    throttle = DrawdownThrottle(
        enabled=True,
        trigger_dd_pct=2.0,
        floor_dd_pct=6.0,
        min_scale=0.40,
        recovery_step=0.15,
    )

    # <= 2.0% DD => 100% scale (1.0% effective risk)
    s0 = throttle.evaluate(drawdown_pct=1.5, configured_max_risk_pct=1.0)
    assert s0.active_scale_pct == 100.0
    assert s0.effective_risk_pct == 1.0
    assert s0.status == "FULL_RISK"

    # Exactly midpoint (4.0% DD) => linearly throttled to 70% (0.70% effective risk)
    s_mid = throttle.evaluate(drawdown_pct=4.0, configured_max_risk_pct=1.0)
    assert s_mid.active_scale_pct == pytest.approx(70.0, abs=0.1)
    assert s_mid.effective_risk_pct == pytest.approx(0.70, abs=0.01)
    assert s_mid.status == "THROTTLED"

    # >= 6.0% DD => floored cleanly at 40% (0.40% effective risk)
    s_floor = throttle.evaluate(drawdown_pct=7.5, configured_max_risk_pct=1.0)
    assert s_floor.active_scale_pct == 40.0
    assert s_floor.effective_risk_pct == 0.40
    assert s_floor.status == "FLOOR_40PCT"

    # Drawdown improves back to 0.5% WITHOUT winning recovery step => stays safely at 40% (hysteresis)
    s_hold = throttle.evaluate(drawdown_pct=0.5, configured_max_risk_pct=1.0, advance_recovery=False)
    assert s_hold.active_scale_pct == 40.0
    assert s_hold.status == "RECOVERING"

    # Each realized winning trade restores +15% gradually: 40% -> 55% -> 70% -> 85% -> 100% (NEVER >100%)
    s_rec1 = throttle.record_winning_recovery(0.5, 1.0)
    assert s_rec1.active_scale_pct == pytest.approx(55.0, abs=0.1)
    for _ in range(6):
        s_final = throttle.record_winning_recovery(0.0, 1.0)
    assert s_final.active_scale_pct == 100.0
    assert s_final.effective_risk_pct <= 1.0


def test_voting_engine_hard_pre_trade_blocks_and_adaptive_learner() -> None:
    broker = SimulatedDemoBrokerAdapter()
    registry = StrategyRegistry()
    assert "smc_orderblock_liquidity" in registry.enabled_ids()
    assert "news_fundamental_catalyst" in registry.enabled_ids()

    learner = AdaptiveStrategyLearner()
    learner.set_enabled(True)
    voter = MultiTimeframeVotingEngine(
        coordinator=StrategyCoordinator(registry),
        intelligence=MarketIntelligenceEngine(),
        learner=learner,
    )

    m15 = broker.get_historical_bars("EURUSD", Timeframe.M15, limit=160)
    h1 = broker.get_historical_bars("EURUSD", Timeframe.H1, limit=120)
    h4 = broker.get_historical_bars("EURUSD", Timeframe.H4, limit=100)
    tick = broker.get_latest_tick("EURUSD")

    # 1. Rollover window (21:55 UTC Wednesday) MUST force WAIT
    rollover_dt = datetime(2026, 12, 2, 21, 55, tzinfo=UTC)
    v_roll = voter.evaluate(symbol="EURUSD", tick=tick, m15_bars=m15, h1_bars=h1, h4_bars=h4, now=rollover_dt)
    assert v_roll.verdict == "WAIT"
    assert any(b.code == "ROLLOVER_WINDOW" for b in v_roll.hard_blocks)

    # 2. Saturday market closed MUST block EURUSD but NOT 24/7 BTCUSD
    sat_dt = datetime(2026, 12, 5, 14, 0, tzinfo=UTC)
    v_sat = voter.evaluate(symbol="EURUSD", tick=tick, m15_bars=m15, h1_bars=h1, h4_bars=h4, now=sat_dt)
    assert any(b.code == "MARKET_CLOSED" for b in v_sat.hard_blocks)
    btc_tick = broker.get_latest_tick("BTCUSD")
    v_btc = voter.evaluate(
        symbol="BTCUSD",
        tick=btc_tick,
        m15_bars=broker.get_historical_bars("BTCUSD", Timeframe.M15, limit=160),
        h1_bars=broker.get_historical_bars("BTCUSD", Timeframe.H1, limit=120),
        h4_bars=broker.get_historical_bars("BTCUSD", Timeframe.H4, limit=100),
        now=sat_dt,
    )
    assert not any(b.code == "MARKET_CLOSED" for b in v_btc.hard_blocks)

    # 3. High-impact news window + excessive spread-to-ATR MUST block
    wide_tick = Tick(
        symbol="EURUSD", timestamp=datetime(2026, 12, 2, 13, 0, tzinfo=UTC), bid=1.0850, ask=1.0890
    )
    v_news = voter.evaluate(
        symbol="EURUSD",
        tick=wide_tick,
        m15_bars=m15,
        h1_bars=h1,
        h4_bars=h4,
        now=datetime(2026, 12, 2, 13, 0, tzinfo=UTC),
        active_high_impact_news=["US Non-Farm Payrolls (NFP)"],
    )
    codes = {b.code for b in v_news.hard_blocks}
    assert "HIGH_IMPACT_NEWS_WINDOW" in codes
    assert "SPREAD_TO_ATR_EXCESSIVE" in codes
    assert v_news.verdict == "WAIT"

    # 4. Adaptive Learner auto-benches after 3 consecutive losses & unbenches cleanly
    for _ in range(3):
        learner.record_trade_outcome(
            symbol="EURUSD",
            strategy_id="breakout_strategy",
            r_multiple=-1.0,
            net_pnl_usd=-100.0,
            environment=TradingEnvironment.DEMO,
        )
    mult, benched, _ = learner.get_multiplier(
        "EURUSD", "breakout_strategy", environment=TradingEnvironment.DEMO
    )
    assert benched is True and mult == 0.0
    assert learner.unbench("EURUSD", "breakout_strategy", environment=TradingEnvironment.DEMO) is True
    mult2, benched2, _ = learner.get_multiplier(
        "EURUSD", "breakout_strategy", environment=TradingEnvironment.DEMO
    )
    assert benched2 is False and mult2 == 0.75


def test_tap_to_trade_signal_parser_aliases_and_encoded_links() -> None:
    # Free-text with GOLD alias
    sig_gold = parse_tap_signal("BUY GOLD 2350 SL 2340 TP 2370")
    assert sig_gold.resolved_symbol == "XAUUSD"
    assert sig_gold.alias_applied is True
    assert sig_gold.side == OrderSide.BUY
    assert sig_gold.entry_price == 2350.0
    assert sig_gold.stop_loss == 2340.0
    assert sig_gold.take_profit == 2370.0
    assert sig_gold.risk_reward_ratio == 2.0

    # Other common aliases: NAS100 -> US100, GU -> GBPUSD
    sig_nas = parse_tap_signal("LONG NAS100 21150 SL 21080 TP 21320")
    assert sig_nas.resolved_symbol == "US100"
    sig_gu = parse_tap_signal("SHORT GU @ 1.2720 SL 1.2755 TP 1.2640")
    assert sig_gu.resolved_symbol == "GBPUSD"
    assert sig_gu.side == OrderSide.SELL

    # Shareable encoded token roundtrip (including URL query extraction)
    tok = encode_signal_payload(
        symbol="XAUUSD", side=OrderSide.BUY, entry_price=2350.0, stop_loss=2340.0, take_profit=2370.0
    )
    decoded = decode_signal_payload(f"https://app.cyrvanta.io/trade?tap={tok}")
    assert decoded.resolved_symbol == "XAUUSD"
    assert decoded.stop_loss == 2340.0
    assert decoded.take_profit == 2370.0

    # Invalid BUY stop loss above entry MUST raise ValueError
    with pytest.raises(ValueError):
        parse_tap_signal("BUY GOLD 2350 SL 2360 TP 2370")


def test_strict_demo_vs_live_isolation_across_risk_learner_and_specialist_desks() -> None:
    # 1. RiskEngine loss-streak pause in DEMO must NEVER block or taint LIVE state
    limits = RiskLimits(max_consecutive_losses=2, loss_streak_pause_minutes=60, allow_live_trading=True)
    engine = RiskEngine(limits=limits, kill_switch=KillSwitchState())
    now = datetime(2026, 12, 2, 13, 0, tzinfo=UTC)
    engine.record_trade_outcome(
        is_win=False, current_drawdown_pct=1.0, environment=TradingEnvironment.DEMO, now=now
    )
    engine.record_trade_outcome(
        is_win=False, current_drawdown_pct=2.0, environment=TradingEnvironment.DEMO, now=now
    )

    demo_acct = AccountSnapshot(
        workspace_id="ws-demo",
        environment=TradingEnvironment.DEMO,
        balance_usd=9800.0,
        equity_usd=9800.0,
        start_of_day_equity_usd=10000.0,
        high_water_mark_equity_usd=10000.0,
    )
    live_acct = AccountSnapshot(
        workspace_id="ws-live",
        environment=TradingEnvironment.LIVE,
        balance_usd=10000.0,
        equity_usd=10000.0,
        start_of_day_equity_usd=10000.0,
        high_water_mark_equity_usd=10000.0,
    )
    tick = Tick(symbol="EURUSD", timestamp=now, bid=1.0850, ask=1.0851)
    demo_ord = OrderRequest(
        workspace_id="ws-demo",
        symbol="EURUSD",
        side=OrderSide.BUY,
        requested_price=1.0851,
        stop_loss=1.0831,
        take_profit=1.0891,
        approved_by_user_id="u1",
        environment=TradingEnvironment.DEMO,
    )
    live_ord = OrderRequest(
        workspace_id="ws-live",
        symbol="EURUSD",
        side=OrderSide.BUY,
        requested_price=1.0851,
        stop_loss=1.0831,
        take_profit=1.0891,
        approved_by_user_id="u1",
        environment=TradingEnvironment.LIVE,
    )
    demo_verdict = engine.evaluate(demo_ord, demo_acct, tick, now=now)
    live_verdict = engine.evaluate(live_ord, live_acct, tick, now=now)
    assert demo_verdict.approved is False
    assert any("LOSS_STREAK_PAUSE" in r for r in demo_verdict.rejection_reasons)
    assert live_verdict.approved is True

    # 2. Adaptive Learner isolation: benching in DEMO must leave LIVE weight at 1.00
    learner = AdaptiveStrategyLearner()
    learner.set_enabled(True)
    for _ in range(3):
        learner.record_trade_outcome(
            symbol="EURUSD",
            strategy_id="mean_reversion",
            r_multiple=-1.0,
            net_pnl_usd=-50.0,
            environment=TradingEnvironment.DEMO,
        )
    assert learner.get_multiplier("EURUSD", "mean_reversion", environment=TradingEnvironment.DEMO)[1] is True
    assert learner.get_multiplier("EURUSD", "mean_reversion", environment=TradingEnvironment.LIVE) == (
        1.0,
        False,
        None,
    )

    # 3. Specialist Desks isolation: 3 losses on Trend Desk in DEMO auto-rests DEMO only; LIVE stays ACTIVE with $0 PnL
    desks = SpecialistDesksCoordinator()
    for _ in range(3):
        desks.record_trade_outcome(
            desk_id="desk_trend",
            net_pnl_usd=-75.0,
            r_multiple=-1.0,
            environment=TradingEnvironment.DEMO,
            now=now,
        )
    demo_trend = next(
        d
        for d in desks.list_desks(environment=TradingEnvironment.DEMO, now=now)
        if d["desk_id"] == "desk_trend"
    )
    live_trend = next(
        d
        for d in desks.list_desks(environment=TradingEnvironment.LIVE, now=now)
        if d["desk_id"] == "desk_trend"
    )
    assert demo_trend["status"] == "RESTING"
    assert demo_trend["realized_pnl_usd"] == -225.0
    assert live_trend["status"] == "ACTIVE"
    assert live_trend["realized_pnl_usd"] == 0.0
    assert live_trend["trades"] == 0


def test_v24_api_end_to_end_voting_learner_tap_to_trade_and_desks(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            app_env="test",
            database_url=f"sqlite:///{tmp_path / 'v24_e2e.db'}",
            enable_background_worker=False,
        )
    )
    client = TestClient(app)
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "v24@cyrvanta.io",
            "password": "StrongPassword!2026",
            "full_name": "Quant Designer",
            "workspace_name": "Specialist Desk",
            "country_code": "US",
            "age": 29,
            "accept_required_policies": True,
        },
    )
    assert reg.status_code == 201
    ws_id = reg.json()["workspace"]["id"]
    tok = client.post(
        "/api/v1/auth/login",
        json={"email": "v24@cyrvanta.io", "password": "StrongPassword!2026"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # 1. Multi-Timeframe Voting API
    v = client.get(f"/api/v1/workspaces/{ws_id}/voting/evaluate?symbol=EURUSD", headers=headers)
    assert v.status_code == 200, v.text
    assert v.json()["verdict"] in ("BUY", "SELL", "WAIT")
    assert len(v.json()["votes"]) == 6

    # 2. Adaptive Learner toggle API
    lt = client.put(f"/api/v1/workspaces/{ws_id}/learner/toggle", headers=headers, json={"enabled": True})
    assert lt.status_code == 200 and lt.json()["config"]["enabled"] is True

    # 3. Tap-to-Trade Parse, Build & Explicit-Confirmation Execution
    parsed = client.post(
        f"/api/v1/workspaces/{ws_id}/tap-to-trade/parse",
        headers=headers,
        json={"text_or_link": "BUY GOLD 2645 SL 2630 TP 2675"},
    )
    assert parsed.status_code == 200, parsed.text
    assert parsed.json()["parsed"]["resolved_symbol"] == "XAUUSD"

    built = client.post(
        f"/api/v1/workspaces/{ws_id}/tap-to-trade/build",
        headers=headers,
        json={
            "symbol": "GOLD",
            "side": "buy",
            "entry_price": 2645.0,
            "stop_loss": 2630.0,
            "take_profit": 2675.0,
        },
    )
    assert built.status_code == 200 and built.json()["shareable_path"].startswith("/trade?tap=")

    # Must reject without explicit_confirmed=True
    unconfirmed = client.post(
        f"/api/v1/workspaces/{ws_id}/tap-to-trade/execute",
        headers=headers,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "stop_loss": 1.07,
            "take_profit": 1.11,
            "explicit_confirmed": False,
        },
    )
    assert unconfirmed.status_code == 400

    # Confirmed execution succeeds and tags desk_id
    tick = client.get(f"/api/v1/workspaces/{ws_id}/trading/status", headers=headers).json()[
        "latest_eurusd_tick"
    ]
    ref = float(tick["ask"])
    confirmed = client.post(
        f"/api/v1/workspaces/{ws_id}/tap-to-trade/execute",
        headers=headers,
        json={
            "symbol": "EU",
            "side": "buy",
            "stop_loss": round(ref - 0.0020, 5),
            "take_profit": round(ref + 0.0040, 5),
            "desk_id": "desk_smart_money",
            "explicit_confirmed": True,
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["risk_approval"]["approved"] is True
    assert confirmed.json()["desk_id"] == "desk_smart_money"

    # 4. Specialist Desks evaluation & Risk guardrails telemetry
    desks = client.get(f"/api/v1/workspaces/{ws_id}/desks/evaluate?symbol=EURUSD", headers=headers)
    assert desks.status_code == 200 and len(desks.json()["desks"]) == 6
    rstat = client.get(f"/api/v1/workspaces/{ws_id}/risk/status", headers=headers)
    assert rstat.status_code == 200 and "drawdown_throttle" in rstat.json()["guardrails_telemetry"]
