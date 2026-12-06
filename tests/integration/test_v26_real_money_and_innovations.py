"""End-to-end & unit verification for v1.2.7 real-money readiness & top-tier innovations."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.config import Settings
from backend.database.models import BrokerConnectionModel, WorkspaceModel
from shared.constants.markets import (
    AutonomyMode,
    OrderSide,
    OrderStatus,
    OrderType,
    Timeframe,
)
from shared.models.trading import AccountSnapshot, OrderRequest, Position, Tick
from shared.utilities.crypto import CredentialCipher
from shared.utilities.logging import redact_secret_params
from shared.utilities.time_utils import utc_now
from trading.backtesting.engine import BacktestEngine
from trading.backtesting.walk_forward import WalkForwardValidator
from trading.brokers.catalog import get_broker_profile
from trading.brokers.mt5.cloud_mt5_adapter import CloudMT5BridgeAdapter
from trading.brokers.multi_broker import (
    CTraderOpenApiAdapter,
    InteractiveBrokersClientPortalAdapter,
    OandaV20DemoAdapter,
)
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.execution.session_shield import SessionLiquidityShield, SessionShieldConfig
from trading.intelligence.radar import CyrvantaRadar
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.historical import generate_synthetic_eurusd_m15
from trading.market_data.symbol_mapper import BrokerSymbolMapper
from trading.risk_engine.engine import RiskEngine
from trading.risk_engine.limits import KillSwitchState, RiskLimits
from trading.risk_engine.macro_shock import MacroShockSimulator
from trading.risk_engine.prop_firm_shield import PROP_FIRM_PROFILES, evaluate_prop_firm_tracker
from trading.strategies.registry import StrategyCoordinator, StrategyRegistry


def _register_and_login(
    client: TestClient,
    *,
    email: str,
    full_name: str = "Senior Trader",
    workspace_name: str = "Real Money Desk",
) -> tuple[dict[str, str], str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": full_name,
            "password": "StrongPassword!2026",
            "workspace_name": workspace_name,
            "age": 31,
            "country_code": "US",
            "accept_required_policies": True,
        },
    )
    assert reg.status_code in (200, 201), reg.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword!2026"},
    )
    assert login.status_code == 200, login.text
    tok = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    ws_id = client.get("/api/v1/workspaces", headers=headers).json()[0]["id"]
    return headers, ws_id


def test_simulated_pending_orders_lifecycle_and_api_routes(tmp_path: Path) -> None:
    broker = SimulatedDemoBrokerAdapter(initial_balance_usd=10_000.0)
    broker.set_market_price("EURUSD", 1.0900, spread_pips=1.0)
    buy_limit = OrderRequest(
        workspace_id="ws-1",
        symbol="EURUSD",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        requested_price=1.0850,
        stop_loss=1.0820,
        take_profit=1.0920,
    )
    rep = broker.submit_order(buy_limit, 0.10)
    assert rep.status == OrderStatus.PENDING
    assert rep.filled_lots == 0.0
    assert len(broker.get_pending_orders()) == 1
    assert len(broker.get_open_positions()) == 0

    # Round-trip export/import preserves pending orders cleanly
    exported = broker.export_state()
    broker2 = SimulatedDemoBrokerAdapter(initial_balance_usd=10_000.0)
    broker2.import_state(exported)
    assert len(broker2.get_pending_orders("EURUSD")) == 1

    # Market drops to limit price -> evaluates and fills cleanly into open positions
    broker2.set_market_price("EURUSD", 1.0848, spread_pips=1.0)
    filled = broker2.evaluate_pending_orders("EURUSD")
    assert len(filled) == 1
    assert filled[0].status == OrderStatus.FILLED
    assert len(broker2.get_open_positions("EURUSD")) == 1
    assert len(broker2.get_pending_orders()) == 0

    # Also test API routes for pending orders + cancel-all
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'pending_api.db'}",
        enable_background_worker=False,
    )
    app = create_app(settings)
    client = TestClient(app)
    headers, ws_id = _register_and_login(client, email="pending@cyrvanta.demo")

    tick_res = client.get(
        f"/api/v1/workspaces/{ws_id}/trading/status",
        headers=headers,
    ).json()
    ask_px = float(tick_res["latest_eurusd_tick"]["ask"])
    limit_px = round(ask_px - 0.0050, 5)
    sub = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/orders",
        headers=headers,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "order_type": "limit",
            "requested_price": limit_px,
            "stop_loss": round(limit_px - 0.0025, 5),
            "take_profit": round(limit_px + 0.0050, 5),
        },
    )
    assert sub.status_code == 200, sub.text
    assert sub.json()["execution"]["status"] == "pending"

    listed = client.get(f"/api/v1/workspaces/{ws_id}/trading/orders/pending", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["count"] == 1

    cancelled = client.delete(f"/api/v1/workspaces/{ws_id}/trading/orders/pending", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["cancelled_count"] == 1


def test_radar_bar_fetcher_resilient_for_non_historical_adapters() -> None:
    sim_bars = generate_synthetic_eurusd_m15(num_bars=220, seed=7)

    class _NoBarsCloudStub(CloudMT5BridgeAdapter):
        def health_check(self) -> bool:
            return True

        def get_latest_tick(self, symbol: str) -> Tick:
            return Tick(
                symbol=symbol,
                timestamp=utc_now(),
                bid=1.0870,
                ask=1.0871,
                pip_size=0.0001,
            )

        def get_historical_bars(
            self,
            symbol: str,
            timeframe: Timeframe,
            limit: int = 200,
            end_time: datetime | None = None,
        ) -> list[Any]:
            return []

    adapter = _NoBarsCloudStub(account_id="acc-1", auth_token="tok-1")
    registry = StrategyRegistry()
    radar = CyrvantaRadar(
        broker=adapter,
        symbol_mapper=BrokerSymbolMapper(available_symbols=["EURUSD"]),
        coordinator=StrategyCoordinator(registry),
        intelligence=MarketIntelligenceEngine(),
        bar_fetcher=lambda _sym, tf, lim: (
            sim_bars[-lim:] if tf == Timeframe.M15 else generate_synthetic_eurusd_m15(num_bars=lim, seed=9)
        ),
    )
    radar.configure(instrument_group="majors")
    summary = radar.scan()
    assert summary.scanner_status != "disconnected"
    assert summary.instruments_scanned == 1


def test_oanda_closed_sync_idempotency_and_reconcile_adopt(tmp_path: Path) -> None:
    closed_at = utc_now() - timedelta(minutes=5)
    opened_at = closed_at - timedelta(minutes=25)

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/trades"):
            return httpx.Response(
                200,
                json={
                    "trades": [
                        {
                            "id": "9911",
                            "instrument": "EUR_USD",
                            "initialUnits": "1000",
                            "price": "1.0850",
                            "averageClosePrice": "1.0875",
                            "realizedPL": "2.50",
                            "financing": "-0.10",
                            "openTime": opened_at.isoformat(),
                            "closeTime": closed_at.isoformat(),
                            "clientExtensions": {"id": "manual-phone-9911"},
                        }
                    ]
                },
            )
        if path.endswith("/instruments"):
            return httpx.Response(200, json={"instruments": [{"name": "EUR_USD", "marginRate": "0.02"}]})
        if path.endswith("/summary"):
            return httpx.Response(
                200,
                json={
                    "account": {
                        "balance": "500.00",
                        "NAV": "502.40",
                        "marginUsed": "0.00",
                        "marginAvailable": "502.40",
                        "unrealizedPL": "0.00",
                        "openPositionCount": 0,
                    }
                },
            )
        return httpx.Response(200, json={"positions": [], "trades": []})

    oanda = OandaV20DemoAdapter(
        account_id="101-001-1234",
        access_token="demo-token",
        transport=httpx.MockTransport(_mock_handler),
    )
    terms = oanda.get_symbol_trading_terms("EURUSD")
    assert terms["margin_rate"] == 0.02
    assert terms["effective_leverage"] == 50.0
    assert terms["source"] == "oanda_v20_live"

    closed_deals = oanda.get_recent_closed_trades(limit=20)
    assert len(closed_deals) == 1
    assert closed_deals[0].net_pnl_usd == 2.40

    # Verify probe-only capability honesty flags on cTrader & IBKR
    assert get_broker_profile("ctrader_demo").execution_supported is False  # type: ignore[union-attr]
    assert get_broker_profile("ibkr_paper").execution_supported is False  # type: ignore[union-attr]
    assert CTraderOpenApiAdapter().execution_supported is False
    assert InteractiveBrokersClientPortalAdapter().execution_supported is False

    # Verify sync_external_broker_trades deduplicates cleanly & /reconcile/adopt clears halts
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'sync_adopt.db'}",
        enable_background_worker=False,
    )
    app = create_app(settings)
    client = TestClient(app)
    headers, ws_id = _register_and_login(client, email="sync_adopt@cyrvanta.demo")

    assert client.get(f"/api/v1/workspaces/{ws_id}/trading/status", headers=headers).status_code == 200
    rt = app.state.runtime_manager._runtimes[ws_id]
    with app.state.session_factory() as db:
        ws_row = db.get(WorkspaceModel, ws_id)
        assert ws_row is not None
        rt.broker = oanda
        first_imp = app.state.runtime_manager.sync_external_broker_trades(db, rt, ws_row)
        second_imp = app.state.runtime_manager.sync_external_broker_trades(db, rt, ws_row)
    assert first_imp == 1
    assert second_imp == 0

    # Simulate an orphan broker position -> reconcile halts -> /reconcile/adopt resumes trading
    rt2 = SimulatedDemoBrokerAdapter(initial_balance_usd=5000.0)
    rt.broker = rt2
    rt.execution_engine.broker = rt2
    rt2._positions["ORPHAN-1"] = Position(
        position_id="ORPHAN-1",
        client_order_id="phone-1",
        symbol="EURUSD",
        side=OrderSide.BUY,
        volume_lots=0.05,
        entry_price=1.0870,
        current_price=1.0875,
        opened_at=utc_now(),
    )
    rec = client.post(f"/api/v1/workspaces/{ws_id}/trading/reconcile", headers=headers)
    assert rec.status_code == 200
    assert rec.json()["is_clean"] is False

    adopt = client.post(f"/api/v1/workspaces/{ws_id}/trading/reconcile/adopt", headers=headers)
    assert adopt.status_code == 200
    assert adopt.json()["adopted_count"] == 1
    assert adopt.json()["is_clean"] is True
    assert adopt.json()["new_trades_disabled"] is False


def test_margin_sufficiency_spread_sl_ratio_and_rollover_guardrails() -> None:
    limits = RiskLimits(
        max_per_trade_pct=2.0,
        max_spread_to_sl_ratio=0.35,
        rollover_guard_enabled=True,
        enforce_margin_sufficiency=True,
        leverage=30.0,
    )
    engine = RiskEngine(
        limits=limits,
        kill_switch=KillSwitchState(autonomy_mode=AutonomyMode.ASSISTED),
    )
    acct = AccountSnapshot(
        workspace_id="ws-1",
        balance_usd=500.0,
        equity_usd=500.0,
        margin_used_usd=480.0,
        free_margin_usd=20.0,  # Low free margin
        start_of_day_equity_usd=500.0,
        high_water_mark_equity_usd=500.0,
    )
    # 1. Wide spread (1.8p) vs tight 3.0p SL (ratio 0.60 > 0.35) + rollover time 21:55 UTC
    now_rollover = datetime(2026, 6, 10, 21, 55, 0, tzinfo=UTC)
    tick_wide = Tick(symbol="EURUSD", timestamp=now_rollover, bid=1.08700, ask=1.08718, pip_size=0.0001)
    order = OrderRequest(
        workspace_id="ws-1",
        symbol="EURUSD",
        side=OrderSide.BUY,
        requested_price=1.08718,
        stop_loss=1.08688,  # 3 pips SL
        take_profit=1.08808,  # 9 pips TP (3:1 RR)
        approved_by_user_id="usr-1",
    )
    approval = engine.evaluate(order, acct, tick_wide, now=now_rollover)
    codes = {c.rule_code: c.passed for c in approval.rule_checks}
    assert codes["SPREAD_TO_SL_RATIO"] is False
    assert codes["ROLLOVER_LIQUIDITY_GUARD"] is False
    assert codes["MARGIN_SUFFICIENCY_CHECK"] is False
    assert approval.approved is False


def test_backtest_arena_simulation_provenance_and_email_live_gate(tmp_path: Path) -> None:
    settings_test = Settings(
        _env_file=None,
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'prov.db'}",
        enable_background_worker=False,
    )
    app = create_app(settings_test)
    client = TestClient(app)
    headers, ws_id = _register_and_login(client, email="prov@cyrvanta.demo")

    # Resend verification token + verify email flow
    res_v = client.post("/api/v1/auth/resend-verification", headers=headers)
    assert res_v.status_code == 200
    tok = res_v.json()["dev_verification_token"]
    ok_v = client.post("/api/v1/auth/verify-email", json={"token": tok})
    assert ok_v.status_code == 200
    assert ok_v.json()["email_verified"] is True

    # Observatory reports active rate-limiter backend
    obs = client.get(f"/api/v1/workspaces/{ws_id}/observatory", headers=headers)
    assert obs.status_code == 200
    assert obs.json()["rate_limit_backend"] in ("in_memory_local", "redis_distributed")

    # Explicit synthetic_reference returns honest provenance
    bt_syn = client.post(
        f"/api/v1/workspaces/{ws_id}/backtests/run",
        headers=headers,
        json={"symbol": "EURUSD", "num_bars": 800, "data_source": "synthetic_reference"},
    )
    assert bt_syn.status_code == 200
    assert bt_syn.json()["candle_source"] == "synthetic_reference"
    assert bt_syn.json()["is_synthetic_data"] is True

    # Strict broker_or_live without enough real bars fails honestly with 503 instead of faking data
    bt_real = client.post(
        f"/api/v1/workspaces/{ws_id}/backtests/run",
        headers=headers,
        json={"symbol": "EURUSD", "num_bars": 800, "data_source": "broker_or_live"},
    )
    assert bt_real.status_code == 503

    arena_syn = client.post(
        f"/api/v1/workspaces/{ws_id}/strategies/arena/run",
        headers=headers,
        json={"symbol": "EURUSD", "num_bars": 800, "data_source": "synthetic_reference"},
    )
    assert arena_syn.status_code == 200
    assert arena_syn.json()["candle_source"] == "synthetic_reference"

    # Production email-verified gate before LIVE workspace switch
    prod_settings = Settings(
        _env_file=None,
        app_env="production",
        allow_live_trading=True,
        require_verified_email_for_live=True,
        jwt_secret_key="prod-test-secret-key-0123456789abcdef0123456789",
        encryption_key=CredentialCipher.generate_key(),
        database_url=f"sqlite:///{tmp_path / 'prod_gate.db'}",
        enable_background_worker=False,
    )
    prod_app = create_app(prod_settings)
    prod_client = TestClient(prod_app)
    p_headers, p_ws = _register_and_login(prod_client, email="unverified_prod@cyrvanta.demo")

    # Add an active LIVE broker connection directly in DB
    cipher = CredentialCipher(prod_settings.encryption_key)
    with prod_app.state.session_factory() as db:
        db.add(
            BrokerConnectionModel(
                workspace_id=p_ws,
                broker_type="oanda_live",
                account_label="Live OANDA",
                server_name="fxtrade",
                environment="live",
                is_active=True,
                encrypted_credentials=cipher.encrypt_dict(
                    {"account_id": "101-1", "api_token": "tok"}
                ),
            )
        )
        db.commit()

    sw = prod_client.put(
        f"/api/v1/workspaces/{p_ws}/environment",
        headers=p_headers,
        json={"trading_environment": "live", "confirm_live_capital_risk": True},
    )
    assert sw.status_code == 403
    assert "Email verification" in str(sw.json())


def test_prop_tracker_macro_shock_session_shield_and_trade_replay(tmp_path: Path) -> None:
    # 1. Session Shield scales London 16:00 Fix 0.5x when enabled
    shield = SessionLiquidityShield(SessionShieldConfig(enabled=True, scale_london_fix=True))
    london_fix_dt = datetime(2026, 6, 10, 15, 58, 0, tzinfo=UTC)
    ev = shield.evaluate(now=london_fix_dt)
    assert ev["risk_multiplier"] == 0.5
    assert "london_1600_fix" in ev["active_windows"]

    # 2. Macro Shock Sandbox simulates USD surge P&L impact cleanly
    sim = MacroShockSimulator()
    acct = AccountSnapshot(
        workspace_id="ws-1",
        balance_usd=10_000.0,
        equity_usd=10_000.0,
        margin_used_usd=400.0,
        free_margin_usd=9_600.0,
        start_of_day_equity_usd=10_000.0,
        high_water_mark_equity_usd=10_000.0,
    )
    pos = Position(
        position_id="p-1",
        client_order_id="c-1",
        symbol="EURUSD",
        side=OrderSide.BUY,
        volume_lots=0.50,
        entry_price=1.0870,
        current_price=1.0870,
        opened_at=utc_now(),
    )
    shock = sim.simulate(account=acct, open_positions=[pos], scenario_id="usd_surge")
    assert shock["projected_shock_pnl_usd"] < 0
    assert len(shock["per_position_impacts"]) == 1

    # 3. Prop-Firm Consistency Rule catches single-day 80% concentration
    from shared.models.trading import ClosedTrade

    day1 = ClosedTrade(
        client_order_id="t1",
        symbol="EURUSD",
        side=OrderSide.BUY,
        strategy_id="s1",
        strategy_version="1.0",
        volume_lots=0.1,
        entry_price=1.08,
        exit_price=1.09,
        opened_at=datetime(2026, 6, 1, 9, 0, tzinfo=UTC),
        closed_at=datetime(2026, 6, 1, 10, 0, tzinfo=UTC),
        close_reason="tp",
        gross_pnl_usd=400.0,
        net_pnl_usd=400.0,
    )
    day2 = ClosedTrade(
        client_order_id="t2",
        symbol="EURUSD",
        side=OrderSide.BUY,
        strategy_id="s1",
        strategy_version="1.0",
        volume_lots=0.1,
        entry_price=1.08,
        exit_price=1.082,
        opened_at=datetime(2026, 6, 2, 9, 0, tzinfo=UTC),
        closed_at=datetime(2026, 6, 2, 10, 0, tzinfo=UTC),
        close_reason="tp",
        gross_pnl_usd=100.0,
        net_pnl_usd=100.0,
    )
    tracker = evaluate_prop_firm_tracker(acct, [day1, day2], PROP_FIRM_PROFILES["ftmo_challenge"])
    assert tracker["consistency"]["best_day_share_pct"] == 80.0
    assert tracker["consistency"]["compliant"] is False
    assert tracker["verdict"] == "CAUTION"

    # 4. API endpoints for prop-tracker, macro-shock, session-shield, and trade-replay
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=f"sqlite:///{tmp_path / 'innov.db'}",
        enable_background_worker=False,
    )
    app = create_app(settings)
    client = TestClient(app)
    headers, ws_id = _register_and_login(client, email="innov_v26@cyrvanta.demo")

    pt_res = client.get(f"/api/v1/workspaces/{ws_id}/risk/prop-tracker", headers=headers)
    assert pt_res.status_code == 200
    assert "daily_loss" in pt_res.json()

    ms_res = client.post(
        f"/api/v1/workspaces/{ws_id}/risk/macro-shock",
        headers=headers,
        json={"scenario_id": "risk_off_crash"},
    )
    assert ms_res.status_code == 200
    assert ms_res.json()["scenario_id"] == "risk_off_crash"

    ss_put = client.put(
        f"/api/v1/workspaces/{ws_id}/execution/session-shield",
        headers=headers,
        json={"enabled": True, "avoid_rollover_window": True},
    )
    assert ss_put.status_code == 200
    assert ss_put.json()["enforcement_active"] is True

    # Disable session-shield back so time-of-day test doesn't affect execution, submit & close a trade
    client.put(
        f"/api/v1/workspaces/{ws_id}/execution/session-shield",
        headers=headers,
        json={"enabled": False, "avoid_rollover_window": False},
    )
    bars_res = client.get(
        f"/api/v1/workspaces/{ws_id}/trading/status",
        headers=headers,
    ).json()
    ask_px = float(bars_res["latest_eurusd_tick"]["ask"])
    ord_res = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/orders",
        headers=headers,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "stop_loss": round(ask_px - 0.0020, 5),
            "take_profit": round(ask_px + 0.0040, 5),
        },
    )
    assert ord_res.status_code == 200
    pos_id = ord_res.json()["execution"]["position_id"]
    cls_res = client.post(f"/api/v1/workspaces/{ws_id}/trading/positions/{pos_id}/close", headers=headers)
    assert cls_res.status_code == 200

    jrn = client.get(f"/api/v1/workspaces/{ws_id}/analytics/journal", headers=headers).json()
    trade_id = jrn["journal"][0]["trade_id"]
    rep_res = client.get(
        f"/api/v1/workspaces/{ws_id}/analytics/trade-replay/{trade_id}",
        headers=headers,
    )
    assert rep_res.status_code == 200
    assert len(rep_res.json()["bars"]) > 5
    assert "total_cost_drag_usd" in rep_res.json()["execution_cost_attribution"]


def test_secret_redaction_continuous_demo_ticks_and_causal_h4_oos() -> None:
    # 1. Raw API key / token query parameters must be redacted from telemetry error strings
    leaked = (
        "Client error '403 Forbidden' for url "
        "'https://financialmodelingprep.com/api/v3/economic_calendar?from=2026-12-01&apikey=SECRETKEY123&token=TOK999'"
    )
    cleaned = redact_secret_params(leaked)
    assert "SECRETKEY123" not in cleaned
    assert "TOK999" not in cleaned
    assert "***REDACTED***" in cleaned

    # 2. SimulatedDemo ticks remain continuously fresh while explicit injected stale ticks stay pinned
    broker = SimulatedDemoBrokerAdapter(initial_balance_usd=10_000.0)
    broker._ticks["EURUSD"] = Tick(
        symbol="EURUSD",
        timestamp=utc_now() - timedelta(seconds=300),
        bid=1.0870,
        ask=1.0871,
        pip_size=0.0001,
    )
    assert (utc_now() - broker.get_latest_tick("EURUSD").timestamp).total_seconds() < 5.0

    broker.set_market_price("GBPUSD", 1.2650, timestamp=utc_now() - timedelta(seconds=300))
    assert (utc_now() - broker.get_latest_tick("GBPUSD").timestamp).total_seconds() > 200.0

    # 3. Causal H4 warmup restores OOS and Walk-Forward trade generation on standard windows
    bars = generate_synthetic_eurusd_m15(num_bars=1800, seed=42)
    strat = StrategyRegistry().get("eurusd_trend_following")
    oos_report = BacktestEngine(initial_capital_usd=10_000.0).run_out_of_sample(
        strat,
        bars,
        split_ratio=0.70,
        symbol="EURUSD",
    )
    assert oos_report.out_of_sample.summary.total_trades > 0

    wf_report = WalkForwardValidator(initial_capital_usd=10_000.0).run(
        strat,
        generate_synthetic_eurusd_m15(num_bars=2000, seed=42),
        symbol="EURUSD",
        folds=3,
    )
    assert wf_report.aggregate_oos_trades > 0
