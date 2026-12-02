"""Tests for Phase 4 Execution Engine: fills, slippage, retries, reconciliation, audit & emergency stop."""

from __future__ import annotations

import pytest

from shared.constants.markets import OrderSide, OrderStatus, TradingEnvironment
from shared.models.trading import OrderRequest, Position
from shared.utilities.time_utils import utc_now
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.execution.engine import ExecutionEngine
from trading.portfolio.manager import PortfolioManager
from trading.risk_engine.engine import RiskEngine
from trading.risk_engine.limits import RiskLimits


def _setup_execution_stack() -> tuple[SimulatedDemoBrokerAdapter, RiskEngine, ExecutionEngine]:
    broker = SimulatedDemoBrokerAdapter(initial_balance_usd=10_000.0, simulated_slippage_pips=0.25)
    broker.set_market_price("EURUSD", 1.0875, spread_pips=1.0)
    risk = RiskEngine(
        limits=RiskLimits(
            max_exposure_pct=50.0,
            max_single_instrument_exposure_pct=40.0,
            duplicate_cooldown_seconds=0,
        )
    )
    portfolio = PortfolioManager()
    exec_engine = ExecutionEngine(
        broker=broker,
        risk_engine=risk,
        portfolio=portfolio,
        max_retries=3,
        retry_backoff_seconds=0.0,
    )
    return broker, risk, exec_engine


@pytest.mark.execution
def test_demo_order_execution_slippage_close_and_seven_point_audit() -> None:
    broker, risk, exec_engine = _setup_execution_stack()
    tick = broker.get_latest_tick("EURUSD")

    order = OrderRequest(
        workspace_id="ws-demo",
        symbol="EURUSD",
        side=OrderSide.BUY,
        requested_price=tick.ask,
        stop_loss=round(tick.ask - 0.0025, 5),
        take_profit=round(tick.ask + 0.0055, 5),
        approved_by_user_id="trader-1",
        environment=TradingEnvironment.DEMO,
    )
    approval, report, audit = exec_engine.submit_with_risk_check(order)

    assert approval.approved is True
    assert report.status == OrderStatus.FILLED
    assert report.filled_lots == approval.approved_lots
    assert report.slippage_pips == pytest.approx(0.25, abs=0.05)
    assert report.position_id is not None

    # Move market favorably and close position
    broker.set_market_price("EURUSD", 1.0905, spread_pips=1.0)
    close_report = exec_engine.close_position(report.position_id, reason="take_profit_manual")
    assert close_report.status == OrderStatus.CLOSED

    # Verify complete 7-point audit record
    stored_audit = exec_engine.audit_ledger.get_by_client_order_id(order.client_order_id)
    assert stored_audit is not None
    assert stored_audit.signal_summary["source"] == "manual_order"
    assert stored_audit.strategy_id == "manual"
    assert stored_audit.risk_calculation["approval_id"] == approval.approval_id
    assert stored_audit.accepted is True
    assert stored_audit.execution_outcome["status"] == OrderStatus.FILLED.value
    assert stored_audit.close_outcome is not None
    assert stored_audit.close_outcome["close_reason"] == "take_profit_manual"


@pytest.mark.execution
def test_bounded_retry_recovers_on_transient_fault_and_stops_on_prolonged_outage() -> None:
    broker, risk, exec_engine = _setup_execution_stack()
    tick = broker.get_latest_tick("EURUSD")
    order1 = OrderRequest(
        symbol="EURUSD",
        side=OrderSide.BUY,
        requested_price=tick.ask,
        stop_loss=round(tick.ask - 0.0025, 5),
        take_profit=round(tick.ask + 0.0050, 5),
        approved_by_user_id="trader-1",
    )
    approval1 = risk.evaluate(order1, broker.get_account_snapshot(), tick)
    assert approval1.approved is True

    # Inject 2 transient failures; max_retries=3 so attempt 3 must succeed cleanly
    broker.inject_transient_failures(2)
    report1 = exec_engine.execute_approved_order(order1, approval1)
    assert report1.status == OrderStatus.FILLED
    assert report1.retry_count == 2

    # Now inject permanent disconnect -> must terminate cleanly as FAILED after bounded retries
    order2 = OrderRequest(
        symbol="EURUSD",
        side=OrderSide.SELL,
        requested_price=tick.bid,
        stop_loss=round(tick.bid + 0.0025, 5),
        take_profit=round(tick.bid - 0.0050, 5),
        approved_by_user_id="trader-1",
    )
    approval2 = risk.evaluate(order2, broker.get_account_snapshot(), tick)
    broker.set_connected(False)
    report2 = exec_engine.execute_approved_order(order2, approval2)
    assert report2.status == OrderStatus.FAILED
    assert report2.retry_count == 3


@pytest.mark.execution
def test_reconciliation_detects_orphan_position_and_disables_new_trades() -> None:
    broker, risk, exec_engine = _setup_execution_stack()
    clean_report = exec_engine.reconcile_positions()
    assert clean_report.is_clean is True

    # Inject an untracked position directly on broker
    broker.inject_orphan_position(
        Position(
            position_id="ORPHAN-999",
            client_order_id="unknown-external",
            symbol="EURUSD",
            side=OrderSide.BUY,
            volume_lots=0.10,
            entry_price=1.0850,
            current_price=1.0875,
            opened_at=utc_now(),
        )
    )
    mismatch = exec_engine.reconcile_positions(halt_on_mismatch=True)
    assert mismatch.is_clean is False
    assert mismatch.discrepancies[0].discrepancy_type == "orphan_at_broker"
    assert risk.state.new_trades_disabled is True


@pytest.mark.execution
def test_emergency_stop_flattens_positions_and_halts_trading() -> None:
    broker, risk, exec_engine = _setup_execution_stack()
    tick = broker.get_latest_tick("EURUSD")
    order = OrderRequest(
        symbol="EURUSD",
        side=OrderSide.BUY,
        requested_price=tick.ask,
        stop_loss=round(tick.ask - 0.0025, 5),
        take_profit=round(tick.ask + 0.0055, 5),
        approved_by_user_id="trader-1",
    )
    _, rep, _ = exec_engine.submit_with_risk_check(order)
    assert rep.status == OrderStatus.FILLED
    assert len(broker.get_open_positions()) == 1

    halt_summary = exec_engine.trigger_emergency_stop(
        reason="Volatility spike drill",
        actor="risk-officer",
        flatten_positions=True,
    )
    assert halt_summary["emergency_stop_active"] is True
    assert halt_summary["closed_positions_count"] == 1
    assert len(broker.get_open_positions()) == 0
    assert risk.state.emergency_stop_active is True
