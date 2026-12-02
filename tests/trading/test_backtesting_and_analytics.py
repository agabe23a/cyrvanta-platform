"""Tests for Phase 5 Backtesting Engine, Cost Modeling, Out-of-Sample & Analytics."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from shared.constants.markets import OrderSide
from shared.models.trading import BacktestCostModel, ClosedTrade
from trading.analytics.metrics import AnalyticsEngine
from trading.backtesting.engine import BacktestEngine
from trading.market_data.historical import generate_synthetic_eurusd_m15
from trading.risk_engine.limits import RiskLimits
from trading.strategies.eurusd_trend_following import EURUSDTrendFollowingStrategy


@pytest.mark.backtest
def test_backtest_is_reproducible_and_transaction_costs_reduce_net_pnl() -> None:
    bars = generate_synthetic_eurusd_m15(num_bars=2200, seed=42)
    strategy = EURUSDTrendFollowingStrategy()
    limits = RiskLimits(max_exposure_pct=50.0, max_single_instrument_exposure_pct=40.0)

    low_cost_engine = BacktestEngine(
        initial_capital_usd=10_000.0,
        cost_model=BacktestCostModel(
            spread_pips=0.5,
            commission_per_lot_round_turn_usd=0.0,
            slippage_pips=0.0,
            use_bar_spread_when_available=False,
        ),
        risk_limits=limits,
    )
    realistic_engine = BacktestEngine(
        initial_capital_usd=10_000.0,
        cost_model=BacktestCostModel(
            spread_pips=1.5,
            commission_per_lot_round_turn_usd=8.0,
            slippage_pips=0.4,
            use_bar_spread_when_available=True,
        ),
        risk_limits=limits,
    )

    res_a = realistic_engine.run(strategy, bars, symbol="EURUSD")
    res_b = realistic_engine.run(strategy, bars, symbol="EURUSD")
    res_low = low_cost_engine.run(strategy, bars, symbol="EURUSD")

    # Strict determinism & reproducibility
    assert res_a.config_hash == res_b.config_hash
    assert res_a.dataset_hash == res_b.dataset_hash
    assert res_a.summary == res_b.summary
    assert res_a.signals_generated > 0
    assert res_a.summary.total_trades > 0

    # Transaction costs must visibly drag net P/L relative to zero-commission/low-spread baseline
    assert res_a.summary.total_cost_drag_usd > 0
    assert res_a.summary.total_commission_usd > 0
    assert res_a.summary.net_pnl_usd < res_low.summary.net_pnl_usd


@pytest.mark.backtest
def test_out_of_sample_report_and_markdown_generation() -> None:
    bars = generate_synthetic_eurusd_m15(num_bars=3200, seed=42)
    strategy = EURUSDTrendFollowingStrategy()
    engine = BacktestEngine(
        initial_capital_usd=10_000.0,
        cost_model=BacktestCostModel(
            spread_pips=1.2, commission_per_lot_round_turn_usd=7.0, slippage_pips=0.3
        ),
        risk_limits=RiskLimits(max_exposure_pct=50.0, max_single_instrument_exposure_pct=40.0),
    )
    report = engine.run_out_of_sample(strategy, bars, split_ratio=0.70, symbol="EURUSD")
    assert report.in_sample.bars_evaluated == 2240
    assert report.out_of_sample.bars_evaluated == 960
    assert len(report.robustness_notes) >= 1

    md = report.to_markdown()
    assert "In-Sample" in md
    assert "Out-of-Sample" in md
    assert report.strategy_id in md


@pytest.mark.unit
def test_analytics_engine_computes_exact_metrics() -> None:
    base_ts = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)  # Monday
    trades = [
        ClosedTrade(
            client_order_id="t1",
            symbol="EURUSD",
            side=OrderSide.BUY,
            strategy_id="s1",
            strategy_version="1.0.0",
            volume_lots=0.10,
            entry_price=1.0850,
            exit_price=1.0890,
            opened_at=base_ts,
            closed_at=base_ts + timedelta(hours=2),
            close_reason="take_profit",
            gross_pnl_usd=40.0,
            spread_cost_usd=1.2,
            commission_usd=0.7,
            slippage_cost_usd=0.3,
            net_pnl_usd=39.3,
            r_multiple=2.0,
        ),
        ClosedTrade(
            client_order_id="t2",
            symbol="EURUSD",
            side=OrderSide.BUY,
            strategy_id="s1",
            strategy_version="1.0.0",
            volume_lots=0.10,
            entry_price=1.0890,
            exit_price=1.0870,
            opened_at=base_ts + timedelta(days=1),
            closed_at=base_ts + timedelta(days=1, hours=1),
            close_reason="stop_loss",
            gross_pnl_usd=-20.0,
            spread_cost_usd=1.2,
            commission_usd=0.7,
            slippage_cost_usd=0.3,
            net_pnl_usd=-20.7,
            r_multiple=-1.0,
        ),
        ClosedTrade(
            client_order_id="t3",
            symbol="EURUSD",
            side=OrderSide.SELL,
            strategy_id="s1",
            strategy_version="1.0.0",
            volume_lots=0.10,
            entry_price=1.0870,
            exit_price=1.0830,
            opened_at=base_ts + timedelta(days=2),
            closed_at=base_ts + timedelta(days=2, hours=3),
            close_reason="take_profit",
            gross_pnl_usd=40.0,
            spread_cost_usd=1.2,
            commission_usd=0.7,
            slippage_cost_usd=0.3,
            net_pnl_usd=39.3,
            r_multiple=2.0,
        ),
    ]
    analytics = AnalyticsEngine()
    summary = analytics.compute_summary(trades, initial_capital_usd=10_000.0)

    assert summary.total_trades == 3
    assert summary.winning_trades == 2
    assert summary.losing_trades == 1
    assert summary.win_rate_pct == pytest.approx(66.67, abs=0.01)
    assert summary.net_pnl_usd == pytest.approx(57.9, abs=0.01)
    assert summary.profit_factor == pytest.approx(78.6 / 20.7, abs=0.01)
    assert summary.expected_value_usd == pytest.approx(19.3, abs=0.01)
    assert summary.pnl_by_weekday_usd["Mon"] == pytest.approx(39.3, abs=0.01)
    assert summary.pnl_by_weekday_usd["Tue"] == pytest.approx(-20.7, abs=0.01)
    assert summary.max_drawdown_usd == pytest.approx(20.7, abs=0.01)
