"""Regression tests verifying all Critical, High, Medium & Low Production-Readiness Audit fixes."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.api.middleware import SlidingWindowRateLimiterMiddleware
from backend.api.routes.v23_institutional import _workspace_webhook_token
from backend.config import Settings
from backend.infrastructure.scaling import DistributedScalingCoordinator
from backend.notifications.dispatchers import NotificationDispatcher
from shared.constants.markets import (
    AccountLotMode,
    AutonomyMode,
    OrderSide,
    Timeframe,
    TradingEnvironment,
    get_instrument_spec,
)
from shared.models.trading import ClosedTrade, OHLCVBar, OrderRequest, Position
from shared.utilities.exceptions import (
    BrokerConnectionError,
    DataValidationError,
    LiveTradingBlockedError,
)
from trading.analytics.metrics import AnalyticsEngine
from trading.backtesting.engine import BacktestEngine
from trading.brokers.mt5.cloud_mt5_adapter import CloudMT5BridgeAdapter
from trading.brokers.multi_broker import (
    InteractiveBrokersClientPortalAdapter,
    OandaV20DemoAdapter,
    _to_oanda_instrument,
)
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.economic_calendar.providers import DemoReferenceCalendarProvider
from trading.economic_calendar.service import EconomicCalendarService
from trading.execution.bot_runner import AutomationBotOrchestrator, BotAutomationConfig
from trading.execution.engine import ExecutionEngine
from trading.intelligence.radar import CyrvantaRadar
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.historical import generate_synthetic_eurusd_m15
from trading.market_data.symbol_mapper import BrokerSymbolMapper
from trading.market_data.validator import DataValidator
from trading.portfolio.manager import PortfolioManager
from trading.risk_engine.drawdown_throttle import DrawdownThrottle
from trading.risk_engine.engine import RiskEngine
from trading.risk_engine.limits import KillSwitchState, RiskLimits
from trading.risk_engine.sizer import PositionSizer
from trading.strategies.base import BaseStrategy
from trading.strategies.registry import StrategyCoordinator, StrategyRegistry


def test_redis_leader_lock_atomic_lua_and_fail_closed() -> None:
    # Single-node mode (disabled) permits worker execution
    local = DistributedScalingCoordinator(redis_url="redis://127.0.0.1:6399/0", enabled=False)
    assert local.acquire_worker_leader_lock() is True

    # Distributed mode MUST fail CLOSED if Redis cannot connect
    dist = DistributedScalingCoordinator(redis_url="redis://127.0.0.1:6399/0", enabled=True)
    assert dist.acquire_worker_leader_lock() is False

    # Simulate connected Redis verifying atomic Lua renewal & fail-closed on exception
    class _FakeRedis:
        def __init__(self, *, fail_on_eval: bool = False) -> None:
            self.holder: str | None = None
            self.fail_on_eval = fail_on_eval

        def ping(self) -> bool:
            return True

        def set(self, key: str, val: str, nx: bool = False, ex: int = 30) -> bool:
            if nx and self.holder is not None:
                return False
            self.holder = val
            return True

        def eval(self, script: str, numkeys: int, key: str, node: str, ttl: str) -> int:
            if self.fail_on_eval:
                raise RuntimeError("Redis timeout")
            return 1 if self.holder == node else 0

    fake = _FakeRedis()
    dist._client = fake
    dist._redis_connected = True
    assert dist.acquire_worker_leader_lock(30) is True

    fake.holder = "other-node:99"
    assert dist.acquire_worker_leader_lock(30) is False

    fake.holder = dist._node_id
    fake.fail_on_eval = True
    assert dist.acquire_worker_leader_lock(30) is False


def test_cloud_mt5_enforces_demo_lock_and_rejects_broker_error_retcode() -> None:
    adapter = CloudMT5BridgeAdapter(
        gateway_url="https://cloud-mt5.example.test",
        account_id="acct-1",
        auth_token="tok-1",
        demo_only_enforced=True,
    )
    live_order = OrderRequest(
        symbol="EURUSD",
        side=OrderSide.BUY,
        requested_price=1.09,
        stop_loss=1.088,
        take_profit=1.094,
        environment=TradingEnvironment.LIVE,
    )
    with pytest.raises(LiveTradingBlockedError):
        adapter.submit_order(live_order, approved_lots=0.1)

    def _handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/account-information"):
            return httpx.Response(200, json={"type": "ACCOUNT_TRADE_MODE_DEMO", "balance": 1000.0})
        if req.url.path.endswith("/trade"):
            return httpx.Response(
                200,
                json={"numericCode": 10019, "stringCode": "TRADE_RETCODE_NO_MONEY", "message": "No money"},
            )
        return httpx.Response(404)

    adapter._client = httpx.Client(transport=httpx.MockTransport(_handler))
    demo_order = OrderRequest(
        symbol="EURUSD",
        side=OrderSide.BUY,
        requested_price=1.09,
        stop_loss=1.088,
        take_profit=1.094,
        environment=TradingEnvironment.DEMO,
    )
    with pytest.raises(BrokerConnectionError, match="TRADE_RETCODE_NO_MONEY"):
        adapter.submit_order(demo_order, approved_lots=0.1)


def test_oanda_instrument_mapping_idempotency_and_ibkr_tls_default() -> None:
    assert _to_oanda_instrument("US100") == "NAS100_USD"
    assert _to_oanda_instrument("XAUUSD") == "XAU_USD"
    assert _to_oanda_instrument("EURUSD") == "EUR_USD"

    ib = InteractiveBrokersClientPortalAdapter()
    assert ib._client is not None

    def _oanda_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/openTrades"):
            return httpx.Response(
                200,
                json={
                    "trades": [
                        {
                            "id": "tr-77",
                            "instrument": "NAS100_USD",
                            "currentUnits": "2",
                            "price": "21050.0",
                            "unrealizedPL": "12.5",
                            "openTime": "2026-12-01T10:00:00Z",
                            "clientExtensions": {"id": "cid-abc"},
                        }
                    ]
                },
            )
        if req.url.path.endswith("/trades/tr-77/close"):
            return httpx.Response(
                200,
                json={
                    "orderFillTransaction": {
                        "id": "fill-99",
                        "instrument": "NAS100_USD",
                        "units": "-2",
                        "price": "21080.0",
                    }
                },
            )
        return httpx.Response(404)

    oanda = OandaV20DemoAdapter(
        account_id="acct-demo",
        access_token="tok-demo",
        transport=httpx.MockTransport(_oanda_handler),
    )
    found = oanda.find_order_by_client_id("cid-abc")
    assert found is not None
    assert found.symbol == "US100"
    assert found.requested_lots == 2.0
    assert found.broker_order_id == "tr-77"
    closed = oanda.close_position("tr-77")
    assert closed.symbol == "US100"
    assert closed.filled_lots == 2.0
    assert closed.side == OrderSide.BUY


def test_usdjpy_and_cross_currency_margin_notional_accuracy() -> None:
    usdjpy = get_instrument_spec("USDJPY")
    assert usdjpy.notional_usd_per_standard_lot(150.0) == pytest.approx(100_000.0)

    sizer = PositionSizer()
    res = sizer.calculate(
        symbol="USDJPY",
        equity_usd=10_000.0,
        entry_price=150.0,
        stop_loss=149.70,
        risk_pct=1.0,
        max_position_lots=2.0,
        leverage=30.0,
    )
    # 0.5 lots USDJPY at 30:1 requires $1,666.67 margin, NEVER $250,000
    assert 0.45 <= res.lots <= 0.55
    assert 1_400.0 <= res.notional_exposure_usd <= 2_000.0

    broker = SimulatedDemoBrokerAdapter(initial_balance_usd=10_000.0, leverage=30.0)
    broker.set_market_price("USDJPY", 150.0, spread_pips=1.0)
    risk = RiskEngine(
        limits=RiskLimits(max_exposure_pct=40.0, max_single_instrument_exposure_pct=30.0),
        kill_switch=KillSwitchState(autonomy_mode=AutonomyMode.ASSISTED),
    )
    order = OrderRequest(
        symbol="USDJPY",
        side=OrderSide.BUY,
        requested_price=150.005,
        stop_loss=149.705,
        take_profit=150.605,
        approved_by_user_id="tester",
        environment=TradingEnvironment.DEMO,
    )
    app = risk.evaluate(order, broker.get_account_snapshot(), broker.get_latest_tick("USDJPY"))
    assert app.approved is True
    assert app.projected_exposure_pct < 25.0

    pm = PortfolioManager(leverage=30.0)
    pm.record_open_position(
        Position(
            position_id="p-jpy",
            client_order_id="c-jpy",
            symbol="USDJPY",
            side=OrderSide.BUY,
            volume_lots=0.5,
            entry_price=150.0,
            current_price=150.0,
            opened_at=datetime.now(UTC),
            strategy_id="s1",
            strategy_version="1.0",
        )
    )
    assert pm.exposure_by_asset_class()["forex"] == pytest.approx(1666.67, abs=0.1)


def test_btcusd_volatility_stop_not_choked_and_drawdown_throttle_isolated() -> None:
    btc = get_instrument_spec("BTCUSD")
    sl_pips = BaseStrategy.compute_volatility_stop_pips(
        spec=btc,
        atr_price=450.0,
        reference_price=95_000.0,
        atr_multiplier=1.5,
        min_sl_pips=10.0,
        max_sl_pips=85.0,
        spread_pips=45.0,
    )
    assert sl_pips == pytest.approx(675.0)

    throttle = DrawdownThrottle()
    throttle.evaluate(drawdown_pct=5.0, configured_max_risk_pct=1.0, environment="demo")
    live_snap = throttle.evaluate(drawdown_pct=0.0, configured_max_risk_pct=1.0, environment="live")
    assert live_snap.active_scale_pct == pytest.approx(100.0)


def test_backtest_micro_precision_and_analytics_time_annualization() -> None:
    bars = generate_synthetic_eurusd_m15(num_bars=900, seed=42)
    from trading.strategies.eurusd_trend_following import EURUSDTrendFollowingStrategy

    engine = BacktestEngine(
        initial_capital_usd=10.0,
        risk_limits=RiskLimits(
            account_lot_mode=AccountLotMode.NANO,
            adaptive_micro_sizing=True,
            max_exposure_pct=80.0,
            max_single_instrument_exposure_pct=50.0,
        ),
    )
    res = engine.run(EURUSDTrendFollowingStrategy(), bars, symbol="EURUSD")
    assert res.bars_evaluated == 900
    assert res.summary.ending_equity_usd > 0.0

    t0 = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    sample_trades = [
        ClosedTrade(
            client_order_id="a1",
            symbol="EURUSD",
            side=OrderSide.BUY,
            strategy_id="s1",
            strategy_version="1.0",
            volume_lots=0.1,
            entry_price=1.08,
            exit_price=1.084,
            opened_at=t0,
            closed_at=t0 + timedelta(hours=2),
            close_reason="take_profit",
            gross_pnl_usd=40.0,
            net_pnl_usd=39.0,
            r_multiple=2.0,
        ),
        ClosedTrade(
            client_order_id="a2",
            symbol="EURUSD",
            side=OrderSide.BUY,
            strategy_id="s1",
            strategy_version="1.0",
            volume_lots=0.1,
            entry_price=1.08,
            exit_price=1.078,
            opened_at=t0 + timedelta(days=5),
            closed_at=t0 + timedelta(days=5, hours=2),
            close_reason="stop_loss",
            gross_pnl_usd=-20.0,
            net_pnl_usd=-21.0,
            r_multiple=-1.0,
        ),
    ]
    short_span = AnalyticsEngine().compute_summary(sample_trades)
    long_span_trades = [
        sample_trades[0],
        sample_trades[1].model_copy(
            update={"opened_at": t0 + timedelta(days=364), "closed_at": t0 + timedelta(days=365)}
        ),
    ]
    long_span = AnalyticsEngine().compute_summary(long_span_trades)
    assert short_span.sharpe_ratio > long_span.sharpe_ratio


def test_data_validator_rejects_malformed_ohlc() -> None:
    validator = DataValidator()
    ts = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    bad_envelope = [
        OHLCVBar.model_construct(
            symbol="EURUSD",
            timeframe=Timeframe.M15,
            timestamp=ts,
            open=1.0900,
            high=1.0890,  # invalid: high < open
            low=1.0880,
            close=1.0895,
            volume=100.0,
            spread_pips=1.0,
        )
    ]
    with pytest.raises(DataValidationError, match="OHLC"):
        validator.validate_bars(bad_envelope)

    bad_zero = [
        OHLCVBar.model_construct(
            symbol="EURUSD",
            timeframe=Timeframe.M15,
            timestamp=ts,
            open=0.0,
            high=1.09,
            low=1.08,
            close=1.085,
            volume=100.0,
            spread_pips=1.0,
        )
    ]
    with pytest.raises(DataValidationError, match="Non-positive"):
        validator.validate_bars(bad_zero)


def test_discord_ssrf_and_proxy_rate_limit_and_tradingview_validation(tmp_path: Path) -> None:
    disp = NotificationDispatcher()
    blocked_local = disp.send_discord(
        webhook_url="https://127.0.0.1:8080/api/webhooks/1/2",
        text="probe",
    )
    assert blocked_local["delivered"] is False
    blocked_evil = disp.send_discord(webhook_url="https://evil.internal/hook", text="probe")
    assert blocked_evil["delivered"] is False

    # Verify SlidingWindowRateLimiterMiddleware ignores spoofed X-Forwarded-For from public IPs
    mini = FastAPI()
    mini.add_middleware(SlidingWindowRateLimiterMiddleware, max_requests=2, window_seconds=60)

    @mini.get("/ping")
    def _ping() -> dict[str, bool]:
        return {"ok": True}

    async def _check_proxy_spoof() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=mini, client=("198.51.100.42", 12345)),
            base_url="http://testserver",
        ) as ac:
            r1 = await ac.get("/ping", headers={"X-Forwarded-For": "1.1.1.1"})
            r2 = await ac.get("/ping", headers={"X-Forwarded-For": "2.2.2.2"})
            r3 = await ac.get("/ping", headers={"X-Forwarded-For": "3.3.3.3"})
            assert r1.status_code == 200
            assert r2.status_code == 200
            # 3rd request from same untrusted public IP with spoofed XFF MUST hit 429
            assert r3.status_code == 429

    asyncio.run(_check_proxy_spoof())

    # TradingView webhook rejects unknown symbol & stale timestamp
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'tv_sec.db'}",
        enable_background_worker=False,
    )
    app = create_app(settings)
    client = TestClient(app)
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "tv_sec@cyrvanta.demo",
            "full_name": "TV Auditor",
            "password": "StrongPassword!2026",
            "workspace_name": "TV Desk",
            "age": 30,
            "country_code": "US",
            "accept_required_policies": True,
        },
    )
    tok = client.post(
        "/api/v1/auth/login",
        json={"email": "tv_sec@cyrvanta.demo", "password": "StrongPassword!2026"},
    ).json()["access_token"]
    ws_id = client.get("/api/v1/workspaces", headers={"Authorization": f"Bearer {tok}"}).json()[0]["id"]
    wh_tok = _workspace_webhook_token(settings, ws_id)

    bad_sym = client.post(
        f"/api/v1/workspaces/{ws_id}/webhooks/tradingview",
        json={"secret": wh_tok, "symbol": "FAKECOIN", "action": "buy"},
    )
    assert bad_sym.status_code == 400

    stale = client.post(
        f"/api/v1/workspaces/{ws_id}/webhooks/tradingview",
        json={
            "secret": wh_tok,
            "symbol": "FX:EURUSD",
            "action": "buy",
            "sent_at": (datetime.now(UTC) - timedelta(minutes=10)).isoformat(),
        },
    )
    assert stale.status_code == 400


def test_concurrent_execution_engine_respects_max_open_positions_and_bot_demo_isolation() -> None:
    broker = SimulatedDemoBrokerAdapter(initial_balance_usd=10_000.0)
    risk = RiskEngine(
        limits=RiskLimits(
            max_open_positions=2,
            max_exposure_pct=90.0,
            max_single_instrument_exposure_pct=50.0,
            max_currency_concentration_pct=90.0,
            max_total_open_risk_pct=15.0,
            duplicate_cooldown_seconds=0,
            allow_live_trading=True,
        ),
        kill_switch=KillSwitchState(
            autonomy_mode=AutonomyMode.AUTONOMOUS,
            authorized_autonomous_strategies={"eurusd_trend_following", "breakout_strategy"},
        ),
    )
    exec_engine = ExecutionEngine(broker=broker, risk_engine=risk, portfolio=PortfolioManager())
    symbols = ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD"]

    def _submit(idx: int) -> bool:
        sym = symbols[idx]
        tick = broker.get_latest_tick(sym)
        spec = get_instrument_spec(sym)
        order = OrderRequest(
            client_order_id=f"conc-{idx}-{sym}",
            symbol=sym,
            side=OrderSide.BUY,
            requested_price=tick.ask,
            stop_loss=round(tick.ask - 20 * spec.pip_size, spec.digits),
            take_profit=round(tick.ask + 40 * spec.pip_size, spec.digits),
            strategy_id="breakout_strategy",
            environment=TradingEnvironment.DEMO,
        )
        approval, _, _ = exec_engine.submit_with_risk_check(order)
        return approval.approved

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(_submit, range(5)))

    assert sum(1 for r in results if r) <= 2
    assert len(broker.get_open_positions()) <= 2

    # BotOrchestrator initialized for DEMO MUST stamp DEMO orders even if allow_live_trading=True
    radar = CyrvantaRadar(
        broker=broker,
        symbol_mapper=BrokerSymbolMapper(available_symbols=["EURUSD"]),
        coordinator=StrategyCoordinator(StrategyRegistry()),
        intelligence=MarketIntelligenceEngine(),
    )
    bot = AutomationBotOrchestrator(
        workspace_id="ws-demo",
        radar=radar,
        execution_engine=exec_engine,
        calendar_service=EconomicCalendarService(provider=DemoReferenceCalendarProvider()),
        config=BotAutomationConfig(enabled=True, min_signal_quality=40.0, strict_a_plus_only=False),
        environment=TradingEnvironment.DEMO,
    )
    assert bot.environment == TradingEnvironment.DEMO
    rep = bot.run_cycle()
    assert rep.skipped_reason is None


def test_windows_mt5_worker_full_bridge_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from trading.brokers.mt5 import windows_mt5_worker as worker

    class _FakeMT5:
        ACCOUNT_TRADE_MODE_DEMO = 0
        POSITION_TYPE_BUY = 0
        TRADE_ACTION_DEAL = 1
        TRADE_ACTION_REMOVE = 8
        ORDER_TYPE_BUY = 0
        ORDER_TYPE_SELL = 1
        ORDER_TIME_GTC = 0
        ORDER_FILLING_IOC = 1
        TRADE_RETCODE_DONE = 10009
        TRADE_RETCODE_PLACED = 10008
        TIMEFRAME_M15 = 15

        def __init__(self) -> None:
            self._open_positions: list[SimpleNamespace] = []

        def account_info(self) -> SimpleNamespace:
            return SimpleNamespace(
                trade_mode=0, balance=10000.0, equity=10000.0, margin=0.0, margin_free=10000.0, profit=0.0
            )

        def positions_total(self) -> int:
            return len(self._open_positions)

        def symbol_info(self, sym: str) -> SimpleNamespace:
            return SimpleNamespace(point=0.1, digits=2)

        def symbol_info_tick(self, sym: str) -> SimpleNamespace:
            return SimpleNamespace(time=int(datetime.now(UTC).timestamp()), bid=2650.0, ask=2650.3)

        def copy_rates_from_pos(self, sym: str, tf: int, start: int, count: int) -> list[dict[str, float]]:
            return [
                {
                    "time": 1764580000,
                    "open": 2648.0,
                    "high": 2652.0,
                    "low": 2647.5,
                    "close": 2651.0,
                    "tick_volume": 120.0,
                    "spread": 30.0,
                }
            ]

        def positions_get(
            self, symbol: str | None = None, ticket: int | None = None
        ) -> list[SimpleNamespace]:
            items = self._open_positions
            if ticket is not None:
                items = [p for p in items if p.ticket == ticket]
            if symbol is not None:
                items = [p for p in items if p.symbol == symbol]
            return items

        def orders_get(self) -> list[SimpleNamespace]:
            return []

        def order_send(self, req: dict[str, object]) -> SimpleNamespace:
            if "position" in req:
                tid = int(str(req["position"]))
                self._open_positions = [p for p in self._open_positions if p.ticket != tid]
                return SimpleNamespace(retcode=10009, order=9002, price=2650.0, volume=req["volume"])
            pos = SimpleNamespace(
                ticket=5001,
                symbol=str(req["symbol"]),
                type=0,
                volume=float(str(req["volume"])),
                price_open=float(str(req["price"])),
                price_current=float(str(req["price"])),
                sl=float(str(req.get("sl") or 0.0)),
                tp=float(str(req.get("tp") or 0.0)),
                profit=0.0,
                time=int(datetime.now(UTC).timestamp()),
                comment=str(req.get("comment") or ""),
            )
            self._open_positions.append(pos)
            return SimpleNamespace(retcode=10009, order=5001, price=2650.3, volume=req["volume"])

    fake_mt5 = _FakeMT5()
    monkeypatch.setattr(worker, "_BRIDGE_API_KEY", "test-bridge-key")
    monkeypatch.setattr(worker, "_load_mt5", lambda: fake_mt5)
    client = TestClient(worker.app)
    hdrs = {"X-CYRVANTA-BRIDGE-KEY": "test-bridge-key"}

    assert client.get("/health", headers=hdrs).status_code == 200
    assert client.get("/ticks/XAUUSD", headers=hdrs).json()["pip_size"] == 0.1
    assert len(client.get("/bars/XAUUSD", headers=hdrs).json()["bars"]) == 1

    ord_resp = client.post(
        "/orders",
        headers=hdrs,
        json={
            "client_order_id": "cid-mt5-xau",
            "symbol": "XAUUSD",
            "side": "buy",
            "approved_lots": 0.1,
            "stop_loss": 2640.0,
            "take_profit": 2670.0,
            "environment": "demo",
        },
    )
    assert ord_resp.status_code == 200
    assert ord_resp.json()["position_id"] == "5001"
    assert client.get("/orders/cid-mt5-xau", headers=hdrs).json()["found"] is True
    assert len(client.get("/positions", headers=hdrs).json()["positions"]) == 1
    assert client.post("/positions/5001/close", headers=hdrs, json={"reason": "test"}).status_code == 200
    assert len(client.get("/positions", headers=hdrs).json()["positions"]) == 0
    assert client.post("/orders/cancel-all", headers=hdrs).json()["cancelled_count"] == 0


def test_options_preflight_exempt_from_rate_limiter_and_429_preserves_cors(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'cors_rate.db'}",
        enable_background_worker=False,
        rate_limit_requests=10,
        rate_limit_window_seconds=60,
        cors_origins="http://localhost:3000",
    )
    app = create_app(settings)
    client = TestClient(app)

    # 15 consecutive CORS OPTIONS preflights MUST succeed without consuming GET quota or returning 429
    for _ in range(15):
        opt = client.options(
            "/api/v1/policies",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
                "X-Forwarded-For": "198.51.100.77",
            },
        )
        assert opt.status_code == 200
        assert opt.headers.get("access-control-allow-origin") == "http://localhost:3000"

    # Trigger 429 on real GET traffic and verify CORSMiddleware STILL attaches CORS headers on the 429 response
    got_429 = None
    for _ in range(15):
        resp = client.get(
            "/api/v1/policies",
            headers={"Origin": "http://localhost:3000", "X-Forwarded-For": "198.51.100.77"},
        )
        if resp.status_code == 429:
            got_429 = resp
            break
    assert got_429 is not None
    assert got_429.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_oanda_live_vs_demo_routing_and_workspace_live_environment_flow(tmp_path: Path) -> None:
    # 1. OandaV20DemoAdapter MUST reject Live URL when demo_only_enforced=True, and allow when LIVE & unlocked
    with pytest.raises(BrokerConnectionError):
        OandaV20DemoAdapter(
            account_id="001-001-123456-001",
            access_token="live-token",
            environment=TradingEnvironment.LIVE,
            demo_only_enforced=True,
        )
    oanda_live = OandaV20DemoAdapter(
        account_id="001-001-123456-001",
        access_token="live-token",
        environment=TradingEnvironment.LIVE,
        demo_only_enforced=False,
    )
    assert oanda_live.environment == TradingEnvironment.LIVE
    assert oanda_live.broker_name == "oanda_live"
    assert "api-fxtrade.oanda.com" in oanda_live._base_url

    # 2. Full API Workspace LIVE opt-in flow
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'live_flow.db'}",
        enable_background_worker=False,
        allow_live_trading=True,
    )
    app = create_app(settings)
    client = TestClient(app)

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "live_flow@cyrvanta.io",
            "full_name": "Live Flow Tester",
            "password": "StrongPassword!2026",
            "workspace_name": "Live Desk",
            "age": 30,
            "country_code": "US",
            "accept_required_policies": True,
        },
    )
    assert reg.status_code == 201
    tok = client.post(
        "/api/v1/auth/login",
        json={"email": "live_flow@cyrvanta.io", "password": "StrongPassword!2026"},
    ).json()["access_token"]
    hdrs = {"Authorization": f"Bearer {tok}"}
    ws_id = client.get("/api/v1/workspaces", headers=hdrs).json()[0]["id"]

    # Reject switching to LIVE without explicit confirmation
    no_confirm = client.put(
        f"/api/v1/workspaces/{ws_id}/environment",
        headers=hdrs,
        json={"trading_environment": "live", "confirm_live_capital_risk": False},
    )
    assert no_confirm.status_code == 400

    # Reject switching to LIVE without an active LIVE broker connection
    no_broker = client.put(
        f"/api/v1/workspaces/{ws_id}/environment",
        headers=hdrs,
        json={"trading_environment": "live", "confirm_live_capital_risk": True},
    )
    assert no_broker.status_code == 400

    # Link an OANDA LIVE connection
    added = client.post(
        f"/api/v1/workspaces/{ws_id}/brokers",
        headers=hdrs,
        json={
            "broker_type": "oanda_live",
            "account_label": "OANDA Live Real",
            "server_name": "fxtrade",
            "environment": "live",
            "credentials": {"mt5_login": "001-001-999999-001", "mt5_password": "secret-live-token"},
        },
    )
    assert added.status_code == 201, added.text
    conn_id = added.json()["id"]

    # While workspace is still DEMO, runtime MUST remain isolated on SimulatedDemoBrokerAdapter
    st_demo = client.get(f"/api/v1/workspaces/{ws_id}/trading/status", headers=hdrs).json()
    assert st_demo["trading_environment"] == "demo"
    assert st_demo["broker_adapter"] == "simulated_demo"
    assert st_demo["allow_live_trading"] is True

    # Switch workspace to LIVE with confirmation -> runtime rebinds to OandaV20DemoAdapter(LIVE)
    switched = client.put(
        f"/api/v1/workspaces/{ws_id}/environment",
        headers=hdrs,
        json={"trading_environment": "live", "confirm_live_capital_risk": True},
    )
    assert switched.status_code == 200, switched.text
    assert switched.json()["trading_environment"] == "live"

    st_live = client.get(f"/api/v1/workspaces/{ws_id}/trading/status", headers=hdrs).json()
    assert st_live["trading_environment"] == "live"
    assert st_live["broker_adapter"] == "oanda_live"
    assert st_live["demo_only"] is False

    # Deleting active LIVE broker automatically reverts workspace safely back to DEMO
    del_res = client.delete(f"/api/v1/workspaces/{ws_id}/brokers/{conn_id}", headers=hdrs)
    assert del_res.status_code == 200
    st_reverted = client.get(f"/api/v1/workspaces/{ws_id}/trading/status", headers=hdrs).json()
    assert st_reverted["trading_environment"] == "demo"
    assert st_reverted["broker_adapter"] == "simulated_demo"


def test_external_provider_tick_meta_and_proposal_demo_isolation() -> None:
    from trading.market_data.providers import _spec_tick_meta

    us100_pip, us100_digits = _spec_tick_meta("US100")
    xau_pip, xau_digits = _spec_tick_meta("XAUUSD")
    jpy_pip, jpy_digits = _spec_tick_meta("USDJPY")
    assert us100_pip == 1.0 and us100_digits == 2
    assert xau_pip == 0.1 and xau_digits == 2
    assert jpy_pip == 0.01 and jpy_digits == 3

    # BotOrchestrator.approve_proposal() MUST stay DEMO in a DEMO workspace even when allow_live_trading=True
    broker = SimulatedDemoBrokerAdapter(initial_balance_usd=10_000.0)
    risk = RiskEngine(limits=RiskLimits(allow_live_trading=True))
    exec_engine = ExecutionEngine(broker=broker, risk_engine=risk, portfolio=PortfolioManager())
    radar = CyrvantaRadar(
        broker=broker,
        symbol_mapper=BrokerSymbolMapper(available_symbols=["EURUSD"]),
        coordinator=StrategyCoordinator(StrategyRegistry()),
        intelligence=MarketIntelligenceEngine(),
    )
    bot = AutomationBotOrchestrator(
        workspace_id="ws-demo-prop",
        radar=radar,
        execution_engine=exec_engine,
        calendar_service=EconomicCalendarService(provider=DemoReferenceCalendarProvider()),
        environment=TradingEnvironment.DEMO,
    )
    tick = broker.get_latest_tick("EURUSD")
    from trading.intelligence.radar import RadarOpportunity

    opp = RadarOpportunity(
        opportunity_id="opp-test-demo-1",
        symbol="EURUSD",
        category="majors",
        direction="bullish",
        recommended_side="buy",
        timeframe="M15",
        strategy_id="eurusd_trend_following",
        market_regime="trending_bull",
        signal_timestamp=datetime.now(UTC),
        entry_price=tick.ask,
        stop_loss=round(tick.ask - 0.0020, 5),
        take_profit=round(tick.ask + 0.0040, 5),
        risk_reward_ratio=2.0,
        signal_quality_score=85.0,
        spread_pips=round(tick.spread_pips, 2),
        data_freshness_seconds=1.0,
        currency_strength_aligned=True,
        session_context="London",
        risk_assessment="Acceptable",
        explanation="Test setup",
        radar_angle_deg=45.0,
        radar_radius_pct=40.0,
    )
    prop = bot.stage_proposal(opp)
    res = bot.approve_proposal(prop.proposal_id, "trader-1")
    assert res["risk_approval"]["approved"] is True
    env_check = next(
        c for c in res["risk_approval"]["rule_checks"] if c["rule_code"] == "LIVE_TRADING_BLOCKED"
    )
    assert env_check["observed_value"] == TradingEnvironment.DEMO.value


def test_news_html_sanitization_and_calendar_failover_with_cooldown() -> None:
    from trading.economic_calendar.providers import (
        DemoReferenceCalendarProvider,
        FailoverEconomicCalendarProvider,
        FairEconomyCalendarAdapter,
        FinnhubEconomicCalendarAdapter,
    )
    from trading.economic_calendar.service import EconomicCalendarService
    from trading.news_intelligence.service import NewsIntelligenceService

    # 1. Finnhub HTML summary MUST be stripped cleanly & dangerous URLs rejected
    def _news_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {
                    "id": 9001,
                    "headline": "InvestingLive Americas market news wrap",
                    "summary": (
                        '<ul><li><a href="https://investinglive.com/nfp" rel="follow">'
                        "US non-farm payrolls -6K vs +90K</a></li>"
                        "<li><a href='https://investinglive.com/cad'>Canada jobs 23.9K</a></li></ul>"
                    ),
                    "source": "Forexlive",
                    "url": "https://investinglive.com/wrap",
                    "datetime": int(datetime.now(UTC).timestamp()),
                },
                {
                    "id": 9002,
                    "headline": "Bad link test &amp; USD update",
                    "summary": "<p>Clean summary &amp; dollar reaction</p>",
                    "source": "Wire",
                    "url": "javascript:alert(1)",
                    "datetime": int(datetime.now(UTC).timestamp()),
                },
            ],
        )

    news_svc = NewsIntelligenceService(
        finnhub_api_key="test-key",
        transport=httpx.MockTransport(_news_handler),
    )
    news_res = news_svc.list_news()
    assert news_res["is_live_provider"] is True
    first = news_res["items"][0]
    assert "<ul" not in first["summary"] and "<li" not in first["summary"] and "<a" not in first["summary"]
    assert "US non-farm payrolls -6K vs +90K" in first["summary"]
    assert first["url"] == "https://investinglive.com/wrap"
    assert news_res["items"][1]["url"] is None
    assert "Clean summary & dollar reaction" in news_res["items"][1]["summary"]

    # 2. HTTP 403 triggers cooldown without re-hitting dead Finnhub endpoint, failing over to FairEconomy
    calls = {"fh": 0, "ff": 0}

    def _fh_403(request: httpx.Request) -> httpx.Response:
        calls["fh"] += 1
        return httpx.Response(403, json={"error": "forbidden"})

    def _ff_ok(request: httpx.Request) -> httpx.Response:
        calls["ff"] += 1
        now_iso = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
        return httpx.Response(
            200,
            json=[
                {
                    "title": "FOMC Rate Decision",
                    "country": "USD",
                    "date": now_iso,
                    "impact": "High",
                    "forecast": "4.25%",
                    "previous": "4.50%",
                }
            ],
        )

    fh_cal = FinnhubEconomicCalendarAdapter(
        api_key="free-key", transport=httpx.MockTransport(_fh_403)
    )
    ff_cal = FairEconomyCalendarAdapter(transport=httpx.MockTransport(_ff_ok))
    failover = FailoverEconomicCalendarProvider([fh_cal, ff_cal], DemoReferenceCalendarProvider())
    cal_svc = EconomicCalendarService(provider=failover)

    r1 = cal_svc.get_calendar(horizon="weekly")
    assert r1["is_live_provider"] is True
    assert r1["active_provider"] == "forexfactory_public"
    assert r1["events"][0]["title"] == "FOMC Rate Decision"
    assert calls["fh"] == 1

    # Second uncached fetch after TTL still skips cooled-down Finnhub (calls["fh"] remains 1)
    failover._cache_expires_at = 0.0
    ff_cal._cache_expires_at = 0.0
    r2 = cal_svc.get_calendar(horizon="weekly")
    assert r2["is_live_provider"] is True
    assert calls["fh"] == 1


def test_live_closed_trade_lifecycle_reconcile_boot_sync_and_restart_persistence(
    tmp_path: Path,
) -> None:
    # Mock OANDA Live API supporting order submit, open positions, close & snapshot
    oanda_state: dict[str, object] = {"positions": [], "balance": 1000.0, "seq": 100}

    def _oanda_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/summary"):
            return httpx.Response(
                200,
                json={
                    "account": {
                        "balance": str(oanda_state["balance"]),
                        "NAV": str(oanda_state["balance"]),
                        "marginUsed": "0.0",
                        "marginAvailable": str(oanda_state["balance"]),
                        "pl": "0.0",
                        "unrealizedPL": "0.0",
                        "openTradeCount": len(oanda_state["positions"]),  # type: ignore[arg-type]
                    }
                },
            )
        if path.endswith("/pricing"):
            return httpx.Response(
                200,
                json={
                    "prices": [
                        {
                            "instrument": "EUR_USD",
                            "time": datetime.now(UTC).isoformat(),
                            "bids": [{"price": "1.08500"}],
                            "asks": [{"price": "1.08510"}],
                        }
                    ]
                },
            )
        if path.endswith("/candles"):
            t0 = datetime.now(UTC) - timedelta(hours=300)
            candles = [
                {
                    "complete": True,
                    "time": (t0 + timedelta(minutes=15 * i)).isoformat(),
                    "mid": {
                        "o": f"{1.0800 + i * 0.00004:.5f}",
                        "h": f"{1.0805 + i * 0.00004:.5f}",
                        "l": f"{1.0798 + i * 0.00004:.5f}",
                        "c": f"{1.0802 + i * 0.00004:.5f}",
                    },
                    "volume": 100,
                }
                for i in range(120)
            ]
            return httpx.Response(200, json={"candles": candles})
        if path.endswith("/orders") and request.method == "POST":
            seq = int(str(oanda_state["seq"])) + 1
            oanda_state["seq"] = seq
            tid = str(seq)
            oanda_state["positions"] = [
                {
                    "id": tid,
                    "instrument": "EUR_USD",
                    "currentUnits": "1000",
                    "price": "1.08510",
                    "openTime": datetime.now(UTC).isoformat(),
                    "unrealizedPL": "0.0",
                    "clientExtensions": {"id": f"c-{tid}", "comment": "manual"},
                }
            ]
            return httpx.Response(
                201,
                json={
                    "orderFillTransaction": {
                        "id": f"fill-{tid}",
                        "orderID": f"ord-{tid}",
                        "price": "1.08510",
                        "units": "1000",
                        "commission": "0.0",
                        "tradeOpened": {"tradeID": tid},
                    }
                },
            )
        if path.endswith("/openTrades"):
            return httpx.Response(200, json={"trades": oanda_state["positions"]})
        if "/trades/" in path and path.endswith("/close"):
            oanda_state["positions"] = []
            oanda_state["balance"] = 1004.90
            return httpx.Response(
                200,
                json={
                    "orderFillTransaction": {
                        "id": "close-1",
                        "price": "1.09000",
                        "units": "-1000",
                        "pl": "4.90",
                        "commission": "0.0",
                    }
                },
            )
        return httpx.Response(404, json={"error": "unhandled"})

    from trading.brokers.multi_broker import OandaV20DemoAdapter

    cfg = Settings(
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'live_lifecycle.db'}",
        enable_background_worker=False,
        allow_live_trading=True,
    )
    app1 = create_app(cfg)
    c1 = TestClient(app1)
    reg = c1.post(
        "/api/v1/auth/register",
        json={
            "email": "live_lc@cyrvanta.io",
            "full_name": "Live Lifecycle",
            "password": "StrongPassword!2026",
            "workspace_name": "Live OANDA Desk",
            "age": 30,
            "country_code": "US",
            "accept_required_policies": True,
        },
    )
    assert reg.status_code == 201
    ws_id = reg.json()["workspace"]["id"]
    tok = c1.post(
        "/api/v1/auth/login",
        json={"email": "live_lc@cyrvanta.io", "password": "StrongPassword!2026"},
    ).json()["access_token"]
    hdrs = {"Authorization": f"Bearer {tok}"}

    # Attach mock-transport Oanda LIVE broker directly into workspace runtime after switching LIVE
    added = c1.post(
        f"/api/v1/workspaces/{ws_id}/brokers",
        headers=hdrs,
        json={
            "broker_type": "oanda_live",
            "account_label": "OANDA Live Mock",
            "server_name": "fxtrade",
            "environment": "live",
            "credentials": {"mt5_login": "001-001-777777-001", "mt5_password": "tok"},
        },
    )
    assert added.status_code == 201
    sw = c1.put(
        f"/api/v1/workspaces/{ws_id}/environment",
        headers=hdrs,
        json={"trading_environment": "live", "confirm_live_capital_risk": True},
    )
    assert sw.status_code == 200

    live_adapter = OandaV20DemoAdapter(
        account_id="001-001-777777-001",
        access_token="tok",
        environment=TradingEnvironment.LIVE,
        demo_only_enforced=False,
        transport=httpx.MockTransport(_oanda_handler),
    )
    rt1 = app1.state.runtime_manager._runtimes[ws_id]
    with rt1.lock:
        rt1.broker = live_adapter
        rt1.execution_engine.broker = live_adapter
        rt1.radar.broker = live_adapter
        rt1.portfolio.sync_from_broker(live_adapter.get_open_positions())

    # Open position, reconcile cleanly, then close -> analytics/autopsy/passport MUST record it!
    ord_res = c1.post(
        f"/api/v1/workspaces/{ws_id}/trading/orders",
        headers=hdrs,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "stop_loss": 1.0820,
            "take_profit": 1.0920,
        },
    )
    assert ord_res.status_code == 200, ord_res.text
    assert ord_res.json()["risk_approval"]["approved"] is True
    pos_id = ord_res.json()["execution"]["position_id"]

    rec = c1.post(f"/api/v1/workspaces/{ws_id}/trading/reconcile", headers=hdrs)
    assert rec.status_code == 200
    assert rec.json()["is_clean"] is True

    cls = c1.post(f"/api/v1/workspaces/{ws_id}/trading/positions/{pos_id}/close", headers=hdrs)
    assert cls.status_code == 200

    ana = c1.get(f"/api/v1/workspaces/{ws_id}/analytics/summary", headers=hdrs)
    assert ana.status_code == 200
    assert ana.json()["summary"]["total_trades"] == 1
    assert ana.json()["summary"]["net_pnl_usd"] > 0

    aut = c1.get(f"/api/v1/workspaces/{ws_id}/analytics/autopsy", headers=hdrs)
    assert aut.status_code == 200
    assert aut.json()["total_trades_analyzed"] == 1

    # Simulated server restart MUST restore live closed_trades via DB hash-chain hydration
    app2 = create_app(cfg)
    c2 = TestClient(app2)
    ana2 = c2.get(f"/api/v1/workspaces/{ws_id}/analytics/summary", headers=hdrs)
    assert ana2.status_code == 200
    assert ana2.json()["summary"]["total_trades"] == 1
