"""Exhaustive deterministic tests for the Independent Risk Engine (Phase 4)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from shared.constants.markets import (
    AutonomyMode,
    OrderSide,
    RiskStatus,
    TradingEnvironment,
)
from shared.models.trading import AccountSnapshot, OrderRequest, RiskApproval, Tick
from shared.utilities.exceptions import RiskViolationError
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.execution.engine import ExecutionEngine
from trading.portfolio.manager import PortfolioManager
from trading.risk_engine.engine import RiskEngine
from trading.risk_engine.limits import KillSwitchState, RiskLimits
from trading.risk_engine.sizer import PositionSizer


def _fresh_tick(now: datetime, spread_pips: float = 1.0) -> Tick:
    half = (spread_pips * 0.0001) / 2.0
    return Tick(
        symbol="EURUSD",
        timestamp=now - timedelta(seconds=2),
        bid=round(1.0875 - half, 5),
        ask=round(1.0875 + half, 5),
    )


def _healthy_account(**overrides) -> AccountSnapshot:
    defaults = {
        "workspace_id": "ws-1",
        "environment": TradingEnvironment.DEMO,
        "balance_usd": 10_000.0,
        "equity_usd": 10_000.0,
        "start_of_day_equity_usd": 10_000.0,
        "high_water_mark_equity_usd": 10_000.0,
        "daily_realized_pnl_usd": 0.0,
        "daily_unrealized_pnl_usd": 0.0,
        "open_positions_count": 0,
        "total_exposure_usd": 0.0,
        "exposure_by_symbol_usd": {},
    }
    defaults.update(overrides)
    return AccountSnapshot(**defaults)


def _valid_order(**overrides) -> OrderRequest:
    defaults = {
        "workspace_id": "ws-1",
        "symbol": "EURUSD",
        "side": OrderSide.BUY,
        "requested_price": 1.0875,
        "stop_loss": 1.0855,  # 20 pips SL
        "take_profit": 1.0915,  # 40 pips TP (R:R = 2.0)
        "strategy_id": "eurusd_trend_following",
        "approved_by_user_id": "user-123",
        "environment": TradingEnvironment.DEMO,
    }
    defaults.update(overrides)
    return OrderRequest(**defaults)


@pytest.mark.risk
def test_position_sizer_respects_fixed_fractional_risk_and_rounding() -> None:
    sizer = PositionSizer()
    # $10,000 equity * 1% = $100 risk. 25 pip SL on EURUSD ($10/pip/lot) => 0.40 lots max
    res = sizer.calculate(
        symbol="EURUSD",
        equity_usd=10_000.0,
        entry_price=1.0875,
        stop_loss=1.0850,
        risk_pct=1.0,
        max_position_lots=1.0,
    )
    assert res.lots == pytest.approx(0.40)
    assert res.risk_usd <= 100.0
    assert res.risk_pct <= 1.0


@pytest.mark.risk
def test_risk_engine_approves_valid_demo_order_and_blocks_duplicate() -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    engine = RiskEngine(limits=RiskLimits(max_exposure_pct=50.0, max_single_instrument_exposure_pct=40.0))
    order = _valid_order(client_order_id="ord-unique-1")
    approval = engine.evaluate(order, _healthy_account(), _fresh_tick(now), now=now)

    assert approval.approved is True
    assert approval.approved_lots > 0
    assert approval.estimated_risk_pct <= 1.0
    assert approval.risk_status == RiskStatus.SAFE
    assert engine.verify_approval(approval) is True

    # Replaying the exact same client_order_id MUST fail DUPLICATE_ORDER
    dup = engine.evaluate(order, _healthy_account(), _fresh_tick(now), now=now + timedelta(seconds=5))
    assert dup.approved is False
    assert any("DUPLICATE_ORDER" in r for r in dup.rejection_reasons)

    # New order on same symbol+side inside cooldown window MUST fail COOLDOWN_ACTIVE
    order2 = _valid_order(client_order_id="ord-unique-2")
    cd = engine.evaluate(order2, _healthy_account(), _fresh_tick(now), now=now + timedelta(seconds=30))
    assert cd.approved is False
    assert any("COOLDOWN_ACTIVE" in r for r in cd.rejection_reasons)


@pytest.mark.risk
def test_emergency_stop_and_new_trades_disabled_cannot_be_bypassed() -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    engine = RiskEngine()
    engine.engage_emergency_stop(reason="Manual safety test", actor="ops@cyrvanta.io")

    approval = engine.evaluate(_valid_order(), _healthy_account(), _fresh_tick(now), now=now)
    assert approval.approved is False
    assert approval.risk_status == RiskStatus.HALTED
    assert any("EMERGENCY_STOP_ACTIVE" in r for r in approval.rejection_reasons)

    # Reset without reenabling new trades still blocks fresh entries
    engine.reset_emergency_stop(actor="ops@cyrvanta.io", reenable_new_trades=False)
    approval2 = engine.evaluate(_valid_order(), _healthy_account(), _fresh_tick(now), now=now)
    assert approval2.approved is False
    assert any("NEW_TRADES_DISABLED" in r for r in approval2.rejection_reasons)


@pytest.mark.risk
def test_live_trading_blocked_by_default() -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    engine = RiskEngine()
    order = _valid_order(environment=TradingEnvironment.LIVE)
    approval = engine.evaluate(order, _healthy_account(), _fresh_tick(now), now=now)
    assert approval.approved is False
    assert any("LIVE_TRADING_BLOCKED" in r for r in approval.rejection_reasons)


@pytest.mark.risk
def test_autonomy_mode_permissions() -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    # ASSISTED mode without user approval must reject
    engine = RiskEngine(
        limits=RiskLimits(max_exposure_pct=50.0, max_single_instrument_exposure_pct=40.0),
        kill_switch=KillSwitchState(autonomy_mode=AutonomyMode.ASSISTED),
    )
    unapproved = _valid_order(approved_by_user_id=None)
    res = engine.evaluate(unapproved, _healthy_account(), _fresh_tick(now), now=now)
    assert res.approved is False
    assert any("AUTONOMY_PERMISSION" in r for r in res.rejection_reasons)

    # AUTONOMOUS mode rejects unauthorized strategy, accepts authorized strategy
    engine.set_autonomy_mode(AutonomyMode.AUTONOMOUS, authorized_strategies={"eurusd_trend_following"})
    bad_strat = _valid_order(approved_by_user_id=None, strategy_id="rogue_ai_strategy")
    res_bad = engine.evaluate(bad_strat, _healthy_account(), _fresh_tick(now), now=now)
    assert res_bad.approved is False
    assert any("AUTONOMY_PERMISSION" in r for r in res_bad.rejection_reasons)

    ok_strat = _valid_order(approved_by_user_id=None, strategy_id="eurusd_trend_following")
    res_ok = engine.evaluate(ok_strat, _healthy_account(), _fresh_tick(now), now=now)
    assert res_ok.approved is True


@pytest.mark.risk
def test_stale_data_spread_sl_rr_daily_loss_drawdown_exposure_and_size_caps() -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    engine = RiskEngine()

    # Stale data
    stale = Tick(symbol="EURUSD", timestamp=now - timedelta(seconds=180), bid=1.0874, ask=1.0875)
    r_stale = engine.evaluate(_valid_order(), _healthy_account(), stale, now=now)
    assert any("STALE_MARKET_DATA" in r for r in r_stale.rejection_reasons)

    # Wide spread
    r_spread = engine.evaluate(_valid_order(), _healthy_account(), _fresh_tick(now, spread_pips=4.5), now=now)
    assert any("EXCESSIVE_SPREAD" in r for r in r_spread.rejection_reasons)

    # Missing Stop Loss & bad R:R
    r_no_sl = engine.evaluate(_valid_order(stop_loss=None), _healthy_account(), _fresh_tick(now), now=now)
    assert any("INVALID_STOP_LOSS" in r for r in r_no_sl.rejection_reasons)

    r_bad_rr = engine.evaluate(
        _valid_order(take_profit=1.0885), _healthy_account(), _fresh_tick(now), now=now
    )
    assert any("INSUFFICIENT_RISK_REWARD" in r for r in r_bad_rr.rejection_reasons)

    # Daily loss breached (-3.5% > 3.0% limit)
    losing_day = _healthy_account(daily_realized_pnl_usd=-350.0, balance_usd=9650.0, equity_usd=9650.0)
    r_daily = engine.evaluate(_valid_order(), losing_day, _fresh_tick(now), now=now)
    assert any("DAILY_LOSS_LIMIT_BREACHED" in r for r in r_daily.rejection_reasons)
    assert r_daily.risk_status == RiskStatus.BREACHED

    # Max drawdown breached (12% > 10% limit)
    dd_acct = _healthy_account(high_water_mark_equity_usd=12_000.0, equity_usd=10_500.0, balance_usd=10_500.0)
    r_dd = engine.evaluate(_valid_order(), dd_acct, _fresh_tick(now), now=now)
    assert any("MAX_DRAWDOWN_BREACHED" in r for r in r_dd.rejection_reasons)

    # Excessive manual requested lot size (5.0 lots >> 1% risk cap)
    r_big = engine.evaluate(_valid_order(requested_lots=5.0), _healthy_account(), _fresh_tick(now), now=now)
    assert any("EXCESSIVE_POSITION_SIZE" in r for r in r_big.rejection_reasons)

    # Max open positions reached
    full_pos = _healthy_account(open_positions_count=3)
    r_pos = engine.evaluate(_valid_order(), full_pos, _fresh_tick(now), now=now)
    assert any("MAX_OPEN_POSITIONS_REACHED" in r for r in r_pos.rejection_reasons)


@pytest.mark.risk
def test_execution_engine_blocks_forged_risk_approval() -> None:
    broker = SimulatedDemoBrokerAdapter()
    risk = RiskEngine()
    portfolio = PortfolioManager()
    exec_engine = ExecutionEngine(broker=broker, risk_engine=risk, portfolio=portfolio)

    order = _valid_order()
    forged = RiskApproval(
        client_order_id=order.client_order_id,
        approved=True,
        approved_lots=0.5,
        estimated_risk_usd=100.0,
        estimated_risk_pct=1.0,
        projected_exposure_pct=10.0,
        stop_loss_pips=20.0,
        risk_reward_ratio=2.0,
        risk_status=RiskStatus.SAFE,
        autonomy_mode=AutonomyMode.ASSISTED,
        environment=TradingEnvironment.DEMO,
    )
    with pytest.raises(RiskViolationError, match="forged"):
        exec_engine.execute_approved_order(order, forged)


@pytest.mark.risk
def test_default_limits_auto_size_respects_exposure_cap_while_rejecting_manual_oversize() -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    engine = RiskEngine(limits=RiskLimits())  # Default: 1% per trade, 15% single-instrument exposure
    # Tight 12 pip SL: raw 1% risk would be ~0.83 lots (>25% margin), so auto-sizing must cap to <=15% exposure
    auto_order = _valid_order(
        client_order_id="auto-cap-1",
        requested_price=1.0875,
        stop_loss=1.0863,  # 12 pips
        take_profit=1.0905,  # 30 pips (2.5 R:R)
        requested_lots=None,
    )
    res_auto = engine.evaluate(auto_order, _healthy_account(), _fresh_tick(now), now=now)
    assert res_auto.approved is True
    assert res_auto.projected_exposure_pct <= 15.0
    assert res_auto.estimated_risk_pct <= 1.0

    # Explicit manual request exceeding 15% exposure must be deterministically rejected
    manual_over = _valid_order(
        client_order_id="manual-over-1",
        requested_price=1.0875,
        stop_loss=1.0863,
        take_profit=1.0905,
        requested_lots=0.80,
    )
    res_manual = engine.evaluate(
        manual_over,
        _healthy_account(),
        _fresh_tick(now),
        now=now + timedelta(seconds=600),
    )
    assert res_manual.approved is False
    assert any("MAX_INSTRUMENT_EXPOSURE_EXCEEDED" in r for r in res_manual.rejection_reasons)
