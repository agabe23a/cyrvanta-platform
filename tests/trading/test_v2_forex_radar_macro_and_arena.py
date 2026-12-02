"""V2 tests: 43-pair FX universe, symbol mapping, $10 adaptive sizing, Radar, Macro, Arena & AI Analyst."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from shared.constants.markets import (
    ALL_CANONICAL_FOREX_PAIRS,
    EXOTIC_PAIRS,
    MAJOR_PAIRS,
    MINOR_PAIRS,
    AccountLotMode,
    ForexCategory,
    OrderSide,
    Timeframe,
    TradingEnvironment,
)
from shared.models.trading import AccountSnapshot, BacktestCostModel, OrderRequest, Tick
from trading.backtesting.competition import StrategyCompetitionArena
from trading.backtesting.simulation_lab import MarketSimulationLab
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.economic_calendar.models import EconomicImpact
from trading.economic_calendar.providers import (
    DemoReferenceCalendarProvider,
    FMPCalendarAdapter,
    TradingEconomicsAdapter,
)
from trading.economic_calendar.service import EconomicCalendarService, find_exposed_instruments
from trading.intelligence.ai_analyst import AIMarketAnalyst
from trading.intelligence.global_markets import (
    compute_correlation_observatory,
    compute_currency_strength_matrix,
    compute_liquidity_watch,
    compute_market_heatmap,
    get_global_trading_sessions,
)
from trading.intelligence.radar import CyrvantaRadar
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.historical import generate_synthetic_eurusd_m15
from trading.market_data.symbol_mapper import BrokerSymbolMapper, canonicalize_broker_symbol
from trading.news_intelligence.service import NewsIntelligenceService, NewsVerificationStatus
from trading.risk_engine.engine import RiskEngine
from trading.risk_engine.limits import RiskLimits
from trading.risk_engine.sizer import PositionSizer
from trading.strategies.breakout import BreakoutStrategy
from trading.strategies.eurusd_trend_following import EURUSDTrendFollowingStrategy
from trading.strategies.mean_reversion import MeanReversionStrategy
from trading.strategies.registry import StrategyCoordinator, StrategyRegistry


@pytest.mark.unit
def test_complete_43_pair_forex_universe_and_broker_symbol_discovery() -> None:
    assert len(MAJOR_PAIRS) == 7
    assert len(MINOR_PAIRS) == 21
    assert len(EXOTIC_PAIRS) == 15
    assert len(ALL_CANONICAL_FOREX_PAIRS) == 43

    assert canonicalize_broker_symbol("FX:EURUSD.raw") == ("EURUSD", "FX:", ".raw")
    assert canonicalize_broker_symbol("GBPUSDm") == ("GBPUSD", "", "m")
    assert canonicalize_broker_symbol("USDJPY_i") == ("USDJPY", "", "_i")
    assert canonicalize_broker_symbol("EURCZK.ecn")[0] == "EURCZK"  # Dynamic ISO cross

    mapper = BrokerSymbolMapper()
    mapper.discover_from_broker(
        [
            {"symbol": "EURUSD.raw", "spread_pips": 0.6},
            {"symbol": "GBPUSDm", "spread_pips": 1.1},
            {"symbol": "EURCZK.pro", "spread_pips": 12.0},
        ]
    )
    assert mapper.to_broker_symbol("EURUSD") == "EURUSD.raw"
    assert mapper.to_broker_symbol("GBPUSD") == "GBPUSDm"
    assert mapper.get("EURCZK") is not None and mapper.get("EURCZK").discovered_dynamically is True
    # USDJPY was NOT offered by broker — classification must NOT imply broker availability
    assert mapper.get("USDJPY").forex_category == ForexCategory.MAJOR
    assert mapper.get("USDJPY").broker_available is False
    with pytest.raises(KeyError, match="not currently available"):
        mapper.to_broker_symbol("USDJPY")


@pytest.mark.risk
def test_adaptive_micro_capital_sizing_works_for_10_dollar_account() -> None:
    sizer = PositionSizer()

    # $10 account with adaptive micro/nano sizing enabled -> computes exact safe units (<= 2% risk)
    res_adaptive = sizer.calculate(
        symbol="EURUSD",
        equity_usd=10.0,
        entry_price=1.0875,
        stop_loss=1.0855,  # 20 pips SL
        risk_pct=2.0,  # $0.20 risk
        max_position_lots=1.0,
        leverage=30.0,
        account_lot_mode=AccountLotMode.STANDARD,
        adaptive_micro_sizing=True,
    )
    assert res_adaptive.lots > 0
    assert res_adaptive.units >= 1.0
    assert res_adaptive.risk_usd <= 0.20
    assert res_adaptive.risk_pct <= 2.0
    assert res_adaptive.effective_lot_mode in (AccountLotMode.CENT, AccountLotMode.NANO, AccountLotMode.MINI)

    # Same $10 account on a strict standard 0.01-lot broker -> honestly rejected with guidance
    res_strict = sizer.calculate(
        symbol="EURUSD",
        equity_usd=10.0,
        entry_price=1.0875,
        stop_loss=1.0855,
        risk_pct=2.0,
        max_position_lots=1.0,
        account_lot_mode=AccountLotMode.STANDARD,
        adaptive_micro_sizing=False,
    )
    assert res_strict.lots == 0.0
    assert "below safe minimum" in res_strict.guidance

    # Full RiskEngine evaluation on a $10 demo account passes cleanly!
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    engine = RiskEngine(
        limits=RiskLimits(
            max_per_trade_pct=2.0,
            max_exposure_pct=60.0,
            max_single_instrument_exposure_pct=50.0,
            max_currency_concentration_pct=60.0,
            max_strategy_exposure_pct=60.0,
            leverage=100.0,
            adaptive_micro_sizing=True,
        )
    )
    acct_10 = AccountSnapshot(
        workspace_id="ws-10",
        environment=TradingEnvironment.DEMO,
        balance_usd=10.0,
        equity_usd=10.0,
        start_of_day_equity_usd=10.0,
        high_water_mark_equity_usd=10.0,
    )
    tick = Tick(symbol="EURUSD", timestamp=now - timedelta(seconds=2), bid=1.08745, ask=1.08755)
    order = OrderRequest(
        workspace_id="ws-10",
        symbol="EURUSD",
        side=OrderSide.BUY,
        requested_price=1.08755,
        stop_loss=1.08555,
        take_profit=1.09155,
        approved_by_user_id="trader-10",
    )
    approval = engine.evaluate(order, acct_10, tick, now=now)
    assert approval.approved is True
    assert approval.approved_lots > 0
    assert approval.estimated_risk_usd <= 0.20


@pytest.mark.risk
def test_advanced_risk_currency_concentration_correlation_strategy_and_economic_blackout() -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    engine = RiskEngine(
        limits=RiskLimits(
            max_exposure_pct=50.0,
            max_single_instrument_exposure_pct=30.0,
            max_currency_concentration_pct=20.0,
            max_strategy_exposure_pct=18.0,
            max_correlation_threshold=0.80,
            economic_blackout_enabled=True,
        )
    )
    acct = AccountSnapshot(
        workspace_id="ws-adv",
        environment=TradingEnvironment.DEMO,
        balance_usd=10_000.0,
        equity_usd=10_000.0,
        start_of_day_equity_usd=10_000.0,
        high_water_mark_equity_usd=10_000.0,
        open_positions_count=1,
        total_exposure_usd=1_800.0,
        exposure_by_symbol_usd={"GBPUSD": 1_800.0},  # 18% USD concentration already open
    )
    tick = Tick(symbol="EURUSD", timestamp=now - timedelta(seconds=2), bid=1.08745, ask=1.08755)
    order = OrderRequest(
        workspace_id="ws-adv",
        symbol="EURUSD",
        side=OrderSide.BUY,
        requested_price=1.08755,
        stop_loss=1.08555,
        take_profit=1.09155,
        requested_lots=0.25,
        approved_by_user_id="trader-1",
    )
    approval = engine.evaluate(
        order,
        acct,
        tick,
        now=now,
        active_blackout_events=["USD US CPI YoY"],
        symbol_correlations={"GBPUSD": 0.91},
        strategy_exposure_usd=1_700.0,
    )
    assert approval.approved is False
    codes = {c.rule_code for c in approval.rule_checks if not c.passed}
    assert "MAX_CURRENCY_CONCENTRATION_EXCEEDED" in codes
    assert "MAX_STRATEGY_EXPOSURE_EXCEEDED" in codes
    assert "CORRELATED_EXPOSURE_EXCEEDED" in codes
    assert "ECONOMIC_EVENT_BLACKOUT" in codes


@pytest.mark.unit
def test_economic_calendar_providers_dst_timezones_and_news_verification() -> None:
    # 1. Demo reference service with DST-aware IANA timezone & exposed instrument mapping
    svc = EconomicCalendarService(provider=DemoReferenceCalendarProvider())
    ny_cal = svc.get_calendar(horizon="weekly", timezone_name="America/New_York")
    assert ny_cal["is_live_provider"] is False
    assert ny_cal["timezone"] == "America/New_York"
    assert ny_cal["count"] > 0
    assert "EURUSD" in find_exposed_instruments("USD")
    assert "EURGBP" in find_exposed_instruments("EUR")

    # 2. Trading Economics HTTP adapter via MockTransport
    def te_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {
                    "CalendarId": "9001",
                    "Date": "2026-06-01T12:30:00Z",
                    "Country": "United States",
                    "Currency": "USD",
                    "Event": "Non Farm Payrolls",
                    "Importance": 3,
                    "Actual": "210K",
                    "Previous": "195K",
                    "Revised": "198K",
                    "Forecast": "200K",
                    "Source": "BLS",
                }
            ],
        )

    te = TradingEconomicsAdapter("test-key", transport=httpx.MockTransport(te_handler))
    te_events = te.fetch_events(
        datetime(2026, 6, 1, 0, 0, tzinfo=UTC),
        datetime(2026, 6, 2, 0, 0, tzinfo=UTC),
    )
    assert len(te_events) == 1
    assert te_events[0].impact == EconomicImpact.HIGH
    assert te_events[0].revised_previous == "198K"
    assert te_events[0].is_demo_reference is False

    # 3. FMP HTTP adapter via MockTransport
    def fmp_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {
                    "date": "2026-06-01 13:00:00",
                    "country": "EU",
                    "currency": "EUR",
                    "event": "ECB Rate Decision",
                    "impact": "High",
                    "actual": None,
                    "previous": "3.25%",
                    "estimate": "3.00%",
                }
            ],
        )

    fmp = FMPCalendarAdapter("test-fmp", transport=httpx.MockTransport(fmp_handler))
    fmp_events = fmp.fetch_events(
        datetime(2026, 6, 1, 0, 0, tzinfo=UTC),
        datetime(2026, 6, 2, 0, 0, tzinfo=UTC),
    )
    assert len(fmp_events) == 1
    assert fmp_events[0].currency == "EUR"

    # 4. News intelligence strictly separates verified vs unverified items
    news = NewsIntelligenceService().list_news()
    statuses = {item["verification_status"] for item in news["items"]}
    assert NewsVerificationStatus.VERIFIED_OFFICIAL.value in statuses
    assert NewsVerificationStatus.UNVERIFIED_HEADLINE.value in statuses


@pytest.mark.strategy
def test_radar_global_markets_competition_arena_simulation_lab_and_ai_analyst() -> None:
    broker = SimulatedDemoBrokerAdapter()
    registry = StrategyRegistry()
    coordinator = StrategyCoordinator(registry)
    intel = MarketIntelligenceEngine()
    radar = CyrvantaRadar(broker, broker.symbol_mapper, coordinator, intel)

    # 1. CYRVANTA RADAR scan, pause/resume & disconnected honesty
    scan = radar.scan()
    assert scan.scanner_status == "scanning"
    assert scan.instruments_scanned == 7  # Default majors group
    assert scan.strongest_currency is not None

    radar.pause()
    paused = radar.scan()
    assert paused.scanner_status == "paused"
    radar.resume()

    broker.set_connected(False)
    disc = radar.scan()
    assert disc.scanner_status == "disconnected"
    assert disc.opportunities_count == 0
    broker.set_connected(True)

    # 2. Global Market Intelligence
    sessions = get_global_trading_sessions(user_timezone="Europe/London")
    assert len(sessions["sessions"]) == 4

    bars_map = {sym: broker.get_historical_bars(sym, Timeframe.M15, limit=120) for sym in MAJOR_PAIRS}
    ticks_map = {sym: broker.get_latest_tick(sym) for sym in MAJOR_PAIRS}

    strength = compute_currency_strength_matrix(bars_map, lookback_bars=24)
    assert len(strength["currencies"]) == 8

    heatmap = compute_market_heatmap(bars_map, lookback_bars=24)
    assert heatmap["count"] == 7

    corr = compute_correlation_observatory(bars_map, symbols=list(MAJOR_PAIRS), window=50)
    assert "EURUSD" in corr["matrix"]

    liq = compute_liquidity_watch(ticks_map, bars_map)
    assert liq["data_scope"] == "broker_specific"
    assert all(i["volume_type"] == "broker_tick_count" for i in liq["instruments"])

    # 3. Strategy Competition Arena & Simulation Lab
    bars = generate_synthetic_eurusd_m15(num_bars=1800, seed=42)
    arena = StrategyCompetitionArena(
        initial_capital_usd=100.0,
        cost_model=BacktestCostModel(
            spread_pips=1.2, commission_per_lot_round_turn_usd=7.0, slippage_pips=0.3
        ),
    )
    arena_rep = arena.compete(
        [EURUSDTrendFollowingStrategy(), MeanReversionStrategy(), BreakoutStrategy()],
        bars,
        symbol="EURUSD",
    )
    assert len(arena_rep.entries) == 3
    assert all(e.autonomous_ready is False for e in arena_rep.entries)

    lab_rep = MarketSimulationLab().run_experiment(
        EURUSDTrendFollowingStrategy(), bars, symbol="EURUSD", initial_capital_usd=100.0
    )
    assert len(lab_rep.scenarios) == 4
    assert "causal" in lab_rep.look_ahead_protection.lower()

    # 4. Read-only AI Market Analyst with tenant check
    analyst = AIMarketAnalyst()
    m15 = broker.get_historical_bars("EURUSD", Timeframe.M15, limit=150)
    h4 = broker.get_historical_bars("EURUSD", Timeframe.H4, limit=100)
    ctx = intel.analyze("EURUSD", m15, h4)
    acct = broker.get_account_snapshot(workspace_id="ws-own")
    ans = analyst.analyze_query(
        workspace_id="ws-own",
        question="Give me a market condition, economic calendar and strategy report",
        account=acct,
        market_context=ctx,
        economic_events=[],
        radar_summary=scan.model_dump(mode="json"),
        audit_records=[],
        closed_trades=[],
        strategies=registry.list_all(),
    )
    assert ans.read_only_enforced is True
    assert ans.can_execute_or_modify_risk is False
    assert len(ans.verified_facts) >= 4

    with pytest.raises(PermissionError, match="tenant isolation"):
        analyst.analyze_query(
            workspace_id="ws-other",
            question="Leak data",
            account=acct,
            market_context=ctx,
            economic_events=[],
            radar_summary={},
            audit_records=[],
            closed_trades=[],
            strategies=[],
        )
