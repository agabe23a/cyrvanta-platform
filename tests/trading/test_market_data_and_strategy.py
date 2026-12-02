"""Tests for Phase 3 Trading Foundation: Market Data, Validator, MT5 Bridge, Intelligence & Strategy."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from shared.constants.markets import MarketRegime, OrderSide, Timeframe
from shared.models.trading import OHLCVBar, Tick
from shared.utilities.exceptions import (
    BrokerConnectionError,
    DataValidationError,
    LiveTradingBlockedError,
    StaleDataError,
)
from trading.brokers.mt5.bridge_client import MT5BridgeClient
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.historical import (
    HistoricalDataStore,
    generate_synthetic_eurusd_m15,
    resample_bars_causal,
)
from trading.market_data.validator import DataValidator, SpreadMonitor
from trading.strategies.eurusd_trend_following import EURUSDTrendFollowingStrategy


@pytest.mark.unit
def test_data_validator_rejects_stale_and_wide_spread_ticks() -> None:
    validator = DataValidator(max_data_age_seconds=60, max_spread_pips=3.0)
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

    fresh_tick = Tick(
        symbol="EURUSD",
        timestamp=now - timedelta(seconds=10),
        bid=1.08750,
        ask=1.08762,
    )
    validator.validate_tick(fresh_tick, now=now)

    stale_tick = Tick(
        symbol="EURUSD",
        timestamp=now - timedelta(seconds=120),
        bid=1.08750,
        ask=1.08762,
    )
    with pytest.raises(StaleDataError):
        validator.validate_tick(stale_tick, now=now)

    wide_spread_tick = Tick(
        symbol="EURUSD",
        timestamp=now - timedelta(seconds=5),
        bid=1.08700,
        ask=1.08750,  # 5.0 pips > 3.0 limit
    )
    with pytest.raises(DataValidationError, match="Spread"):
        validator.validate_tick(wide_spread_tick, now=now)


@pytest.mark.unit
def test_data_validator_bars_and_spread_monitor() -> None:
    bars = generate_synthetic_eurusd_m15(num_bars=300, seed=7)
    validator = DataValidator()
    summary = validator.validate_bars(bars, expected_timeframe=Timeframe.M15)
    assert summary.is_valid is True
    assert summary.bar_count == 300

    # Duplicate/out-of-order bar raises DataValidationError
    bad_bars = [bars[1], bars[0]]
    with pytest.raises(DataValidationError, match="Non-increasing"):
        validator.validate_bars(bad_bars)

    monitor = SpreadMonitor(max_spread_pips=2.5)
    tick = Tick(symbol="EURUSD", timestamp=datetime.now(tz=UTC), bid=1.0850, ask=1.08515)
    monitor.record(tick)
    assert monitor.is_spread_acceptable(tick) is True
    assert monitor.average_spread_pips("EURUSD") == pytest.approx(1.5, abs=0.01)


@pytest.mark.unit
def test_causal_h4_resampling_has_no_incomplete_buckets(tmp_path) -> None:
    m15 = generate_synthetic_eurusd_m15(num_bars=160, seed=11)
    h4 = resample_bars_causal(m15, Timeframe.H4)
    assert len(h4) >= 8
    assert all(b.timeframe == Timeframe.H4 for b in h4)
    # Every H4 close timestamp must be <= the latest M15 bar timestamp (no look-ahead)
    assert h4[-1].timestamp <= m15[-1].timestamp

    # Verify CSV persistence roundtrip
    store = HistoricalDataStore()
    store.put_bars(m15)
    csv_path = store.save_csv("EURUSD", Timeframe.M15, tmp_path / "eurusd_m15.csv")
    store2 = HistoricalDataStore()
    reloaded = store2.load_csv("EURUSD", Timeframe.M15, csv_path)
    assert len(reloaded) == len(m15)
    assert reloaded[0].close == m15[0].close


@pytest.mark.strategy
def test_eurusd_trend_following_generates_aligned_signals_and_advisory_insights() -> None:
    m15 = generate_synthetic_eurusd_m15(num_bars=1800, seed=42)
    h4 = resample_bars_causal(m15, Timeframe.H4)
    strategy = EURUSDTrendFollowingStrategy()
    intel = MarketIntelligenceEngine()

    signals = []
    regimes_seen = set()
    # Evaluate across sliding windows strictly causally
    for idx in range(900, 1750, 3):
        window_m15 = m15[idx - 120 : idx + 1]
        cutoff = window_m15[-1].timestamp
        window_h4 = [b for b in h4 if b.timestamp <= cutoff][-100:]
        ctx = intel.analyze("EURUSD", window_m15, window_h4)
        regimes_seen.add(ctx.regime)
        insight = intel.generate_advisory_insight(ctx)
        assert insight.advisory_only is True

        sig = strategy.evaluate("EURUSD", window_m15, window_h4, market_context=ctx)
        if sig is not None:
            signals.append(sig)
            assert sig.strategy_id == "eurusd_trend_following"
            assert sig.strategy_version == "1.0.0"
            assert sig.risk_reward_ratio >= 2.0
            if sig.side == OrderSide.BUY:
                assert sig.stop_loss < sig.entry_price < sig.take_profit
                assert sig.market_context.h4_bias == "bullish"
            else:
                assert sig.take_profit < sig.entry_price < sig.stop_loss
                assert sig.market_context.h4_bias == "bearish"

    assert len(signals) > 0, "Expected EUR/USD M15/H4 trend-following strategy to generate valid signals"
    assert MarketRegime.TRENDING_BULLISH in regimes_seen or MarketRegime.TRENDING_BEARISH in regimes_seen


@pytest.mark.strategy
def test_strategy_returns_none_for_unsupported_symbol_or_flat_market() -> None:
    strategy = EURUSDTrendFollowingStrategy()
    start = datetime(2026, 1, 5, 0, 15, tzinfo=UTC)
    flat_m15 = [
        OHLCVBar(
            symbol="EURUSD",
            timeframe=Timeframe.M15,
            timestamp=start + timedelta(minutes=15 * i),
            open=1.0850,
            high=1.0852,
            low=1.0848,
            close=1.0850,
            volume=500.0,
            spread_pips=1.0,
        )
        for i in range(1000)
    ]
    flat_h4 = resample_bars_causal(flat_m15, Timeframe.H4)
    assert strategy.evaluate("EURUSD", flat_m15, flat_h4) is None
    assert strategy.evaluate("XAUUSD", flat_m15, flat_h4) is None


@pytest.mark.unit
def test_mt5_bridge_client_enforces_demo_only_and_handles_disconnect() -> None:
    def mock_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"terminal_connected": True, "is_demo_account": True})
        if request.url.path == "/account":
            # Simulate an unsafe live terminal trying to connect while demo_only=True
            return httpx.Response(
                200,
                json={
                    "environment": "live",
                    "balance_usd": 50000.0,
                    "equity_usd": 50000.0,
                    "start_of_day_equity_usd": 50000.0,
                    "high_water_mark_equity_usd": 50000.0,
                },
            )
        return httpx.Response(503, text="terminal offline")

    bridge = MT5BridgeClient(
        base_url="http://mt5-windows.local:8700",
        api_key="demo-bridge-secret",
        demo_only_enforced=True,
        transport=httpx.MockTransport(mock_handler),
    )
    assert bridge.health_check() is True

    with pytest.raises(LiveTradingBlockedError):
        bridge.get_account_snapshot()

    with pytest.raises(BrokerConnectionError):
        bridge.get_latest_tick("EURUSD")
    bridge.close()
