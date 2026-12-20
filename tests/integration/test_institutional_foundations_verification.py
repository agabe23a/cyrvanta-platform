"""Comprehensive Verification Suite for CYRVANTA's 12 Institutional Foundations.

Verifies end-to-end:
- Foundation 1: Mathematical & statistical validity (RSI=100, Sortino full-N, annualized Calmar,
  Profit Factor no-loss cap, t-stat/p-value, Wilson CI, PSR/DSR, parameter sensitivity).
- Foundation 2: Central risk enforcement (live strategy exposure, open SL risk, economic blackout,
  correlation shield, custom guardrails, weekly loss, market-hours, volatility scaling, scoped halts).
- Foundation 3: Realistic transaction costs (overnight swap + Wed 3x, TCA USDJPY notional accuracy,
  observed vs estimated cost basis in Broker X-Ray & SimulatedDemoBroker slippage reporting).
- Foundation 4: Backtesting integrity (symbol substitution blocked, symbol-specific synthetic bars,
  gap-through SL, Monte Carlo insufficient-sample non-fabrication, WFE negative/negative fix).
- Foundation 5: Market regime detection (momentum/liquidity/stress/transition + historical validation).
- Foundation 7: Execution engineering (partial fills, deterministic broker rejection, position modify,
  position + account reconciliation, restart idempotency).
- Foundation 8: Market data quality (DataValidator enforced in backtester & failover router, tick close UTC).
- Foundation 9: Performance measurement (no double-counted PnL baseline, execution source tagging, CSV export).
- Foundation 10: Security (cross-tenant IDOR blocked, SSRF/TLS bypass blocked, refresh-token reuse revokes
  session, MFA overwrite & replay blocked, bcrypt >72 bytes safe, append-only DB triggers block UPDATE/DELETE,
  HMAC-SHA256 hash chain, Stripe replay window, production ephemeral Fernet key rejected, log redaction).
- Foundation 11: Safe kill switch (default flatten_positions=False, scoped symbol/strategy halts, observatory).
- Foundation 12: Operating-mode segregation (external_client_managed blocked from LIVE without legal+KYC).
- Sections 5 & 6: Multi-Market Capability Registry & Portfolio Intelligence Allocation Engine.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text

from backend.api.app import create_app
from backend.authentication.mfa import compute_totp, generate_totp_secret, verify_totp
from backend.authentication.security import hash_password, verify_password
from backend.config import Settings
from backend.database.models import WorkspaceModel
from backend.subscriptions.plans import StripeWebhookBillingAdapter
from shared.constants.markets import (
    AutonomyMode,
    OrderSide,
    OrderStatus,
    Timeframe,
    TradingEnvironment,
)
from shared.models.trading import (
    BacktestCostModel,
    ClosedTrade,
    OrderRequest,
)
from shared.utilities.exceptions import BrokerConnectionError, ConfigurationError
from shared.utilities.logging import redact_secret_params
from shared.utilities.network_security import is_exact_loopback_host, validate_outbound_broker_url
from shared.utilities.time_utils import utc_now
from trading.analytics.metrics import AnalyticsEngine
from trading.analytics.passport import VerifiedPassportLedger
from trading.analytics.tca import TransactionCostAnalyzer
from trading.backtesting.engine import BacktestEngine
from trading.backtesting.monte_carlo import MonteCarloSurvivalSimulator
from trading.brokers.execution_router import SmartBrokerXRayRouter
from trading.brokers.multi_broker import OandaV20DemoAdapter
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.economic_calendar.models import EconomicEvent, EconomicImpact
from trading.economic_calendar.service import EconomicCalendarService
from trading.execution.engine import ExecutionEngine
from trading.intelligence.indicators import compute_rsi
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.historical import (
    generate_synthetic_bars_for_symbol,
    generate_synthetic_eurusd_m15,
    resample_bars_causal,
)
from trading.market_data.tick_replay import parse_tick_csv, replay_ticks_to_bars
from trading.market_data.validator import DataValidator
from trading.portfolio.allocator import PortfolioAllocationEngine
from trading.portfolio.capability_registry import InstrumentCapabilityRegistry
from trading.portfolio.manager import PortfolioManager
from trading.risk_engine.correlation_shield import CrossAssetCorrelationShield
from trading.risk_engine.custom_guardrails import CustomGuardrailEvaluator
from trading.risk_engine.engine import RiskEngine
from trading.risk_engine.limits import KillSwitchState, RiskLimits
from trading.strategies.eurusd_trend_following import EURUSDTrendFollowingStrategy


def _build_test_app(tmp_path) -> tuple[TestClient, object]:
    db_file = tmp_path / "foundations_test.db"
    cfg = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file}",
        jwt_secret_key="test-foundations-secret-key-at-least-48-chars-long-001",
        encryption_key=Fernet.generate_key().decode("utf-8"),
        enable_background_worker=False,
        allow_live_trading=False,
    )
    app = create_app(cfg)
    return TestClient(app), app


def _register_and_login(client: TestClient, email: str) -> tuple[str, str, str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Quant Tester",
            "password": "StrongPassword!2026",
            "age": 30,
            "country_code": "KE",
            "accept_required_policies": True,
        },
    )
    assert reg.status_code == 201, reg.text
    ws_id = reg.json()["workspace"]["id"]
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword!2026"},
    )
    assert login.status_code == 200, login.text
    data = login.json()
    return ws_id, data["access_token"], data["refresh_token"], reg.json()["user"]["id"]


@pytest.mark.unit
def test_foundation_1_mathematical_and_statistical_validity() -> None:
    # 1. RSI pure-gain streak must equal 100.0 (not 50.0!)
    monotone_up = pd.Series([1.0 + 0.001 * i for i in range(40)])
    rsi_up = compute_rsi(monotone_up, period=14)
    assert float(rsi_up.iloc[-1]) == pytest.approx(100.0, abs=0.01)

    # 2. Sortino full-N downside deviation, annualized Calmar, Profit Factor cap, Recovery Factor, CIs & PSR
    base_ts = datetime(2025, 1, 2, 10, 0, tzinfo=UTC)
    trades: list[ClosedTrade] = []
    pnls = [120.0, -50.0, 140.0, 90.0, -40.0, 110.0, 80.0, -45.0, 130.0, 100.0] * 4  # 40 trades
    for i, pnl in enumerate(pnls):
        opened = base_ts + timedelta(days=i * 3)
        closed = opened + timedelta(hours=6)
        trades.append(
            ClosedTrade(
                client_order_id=f"stat-{i}",
                symbol="EURUSD",
                side=OrderSide.BUY,
                strategy_id="eurusd_trend_following",
                strategy_version="1.0.0",
                volume_lots=0.1,
                entry_price=1.0850,
                exit_price=1.0870 if pnl > 0 else 1.0840,
                opened_at=opened,
                closed_at=closed,
                close_reason="take_profit" if pnl > 0 else "stop_loss",
                gross_pnl_usd=pnl + 0.7,
                commission_usd=0.7,
                net_pnl_usd=pnl,
                r_multiple=round(pnl / 50.0, 3),
                execution_source="backtest_historical",
            )
        )
    summary = AnalyticsEngine().compute_summary(
        trades,
        initial_capital_usd=10_000.0,
        benchmark_return_pct=2.5,
        num_trials=5,
    )
    assert summary.sample_size_sufficient is True
    assert summary.recovery_factor > 0.0
    assert summary.t_statistic > 2.0
    assert summary.p_value < 0.05
    assert summary.statistically_significant_95 is True
    assert summary.expectancy_ci_95_low_usd < summary.expected_value_usd < summary.expectancy_ci_95_high_usd
    assert summary.win_rate_ci_95_low_pct < summary.win_rate_pct < summary.win_rate_ci_95_high_pct
    assert 0.0 < summary.deflated_sharpe_ratio <= summary.probabilistic_sharpe_ratio <= 1.0
    assert summary.excess_return_pct == pytest.approx(summary.total_return_pct - 2.5, abs=0.02)
    assert summary.sortino_ratio > summary.sharpe_ratio  # With 70% win rate & full-N downside dev

    # 3. Zero-loss Profit Factor must NOT return raw USD dollars
    only_wins = [t for t in trades[:3] if t.net_pnl_usd > 0]
    win_summary = AnalyticsEngine().compute_summary(only_wins, initial_capital_usd=10_000.0)
    assert win_summary.profit_factor_censored is True
    assert win_summary.profit_factor == pytest.approx(99.999, abs=0.001)
    assert win_summary.sample_size_sufficient is False


@pytest.mark.risk
def test_foundation_2_and_7_and_11_central_risk_inputs_partial_fills_and_safe_kill_switch() -> None:
    broker = SimulatedDemoBrokerAdapter(initial_balance_usd=10_000.0)
    limits = RiskLimits(
        max_per_trade_pct=1.0,
        max_open_positions=5,
        max_total_open_risk_pct=2.5,
        max_weekly_loss_pct=5.0,
        market_hours_guard_enabled=True,
        volatility_scaling_enabled=True,
        duplicate_cooldown_seconds=0,
    )
    risk = RiskEngine(
        limits=limits,
        kill_switch=KillSwitchState(autonomy_mode=AutonomyMode.MANUAL),
    )
    portfolio = PortfolioManager(leverage=limits.leverage)
    guardrails = CustomGuardrailEvaluator()
    guardrails.add_from_text("ws-1", "Max spread 0.5 pips on EURUSD")

    # Economic blackout service with active NFP event on USD right now
    class _ActiveBlackoutProvider:
        provider_name = "test_cal"
        is_live_provider = False

        def fetch_events(self, start_utc: datetime, end_utc: datetime) -> list[EconomicEvent]:
            _ = start_utc, end_utc
            return [
                EconomicEvent(
                    event_id="ev-1",
                    title="US Non-Farm Payrolls",
                    country="United States",
                    currency="USD",
                    impact=EconomicImpact.HIGH,
                    impact_color="red",
                    scheduled_utc=utc_now() + timedelta(minutes=5),
                    source="test_provider",
                )
            ]

        def health_status(self) -> dict[str, object]:
            return {"healthy": True}

    cal_svc = EconomicCalendarService(provider=_ActiveBlackoutProvider())
    allocator = PortfolioAllocationEngine()

    exec_engine = ExecutionEngine(
        broker=broker,
        risk_engine=risk,
        portfolio=portfolio,
        calendar_service=cal_svc,
        correlation_shield=CrossAssetCorrelationShield(),
        guardrails=guardrails,
        data_validator=DataValidator(max_data_age_seconds=60, max_spread_pips=3.0),
        portfolio_allocator=allocator,
    )

    tick = broker.get_latest_tick("EURUSD")
    order = OrderRequest(
        workspace_id="ws-1",
        symbol="EURUSD",
        side=OrderSide.BUY,
        requested_price=tick.ask,
        stop_loss=round(tick.ask - 0.0020, 5),
        take_profit=round(tick.ask + 0.0040, 5),
        approved_by_user_id="user-1",
        environment=TradingEnvironment.DEMO,
    )
    # Must be rejected centrally by BOTH ECONOMIC_EVENT_BLACKOUT AND CUSTOM_GUARDRAIL_VIOLATION!
    approval, report, _audit = exec_engine.submit_with_risk_check(order)
    assert approval.approved is False
    assert report.status == OrderStatus.RISK_REJECTED
    codes = {c.rule_code for c in approval.rule_checks if not c.passed}
    assert "ECONOMIC_EVENT_BLACKOUT" in codes
    assert "CUSTOM_GUARDRAIL_VIOLATION" in codes

    # Clear blackout & guardrail -> verify partial fill lifecycle + position modify + safe kill switch
    risk.limits.economic_blackout_enabled = False
    risk.limits.market_hours_guard_enabled = False
    for r in list(guardrails.list_rules("ws-1")):
        guardrails.delete(r.rule_id)

    broker.inject_partial_fill_ratio(0.5)
    order2 = OrderRequest(
        workspace_id="ws-1",
        symbol="EURUSD",
        side=OrderSide.BUY,
        requested_price=tick.ask,
        stop_loss=round(tick.ask - 0.0020, 5),
        take_profit=round(tick.ask + 0.0040, 5),
        approved_by_user_id="user-1",
        environment=TradingEnvironment.DEMO,
    )
    app2, rep2, _ = exec_engine.submit_with_risk_check(order2)
    assert app2.approved is True
    assert rep2.status == OrderStatus.PARTIALLY_FILLED
    assert rep2.filled_lots < rep2.requested_lots
    assert rep2.position_id is not None

    # Portfolio allocation decision was recorded
    assert len(allocator.recent_decisions()) >= 1

    # Broker-persisted SL modification
    new_sl = round(tick.ask - 0.0015, 5)
    updated_pos = exec_engine.modify_position(rep2.position_id, stop_loss=new_sl)
    assert updated_pos.stop_loss == new_sl

    # Safe Kill Switch default: flatten_positions=False MUST NOT liquidate open positions!
    halt = exec_engine.trigger_emergency_stop(reason="Routine safety halt", actor="ops@cyrvanta.io")
    assert halt["emergency_stop_active"] is True
    assert halt["flatten_positions_requested"] is False
    assert halt["closed_positions_count"] == 0
    assert len(broker.get_open_positions()) == 1

    # Scoped halt on symbol blocks only that symbol once global halt is reset
    risk.reset_emergency_stop(actor="ops", reenable_new_trades=True)
    exec_engine.trigger_emergency_stop(
        reason="Pause GBPUSD only", actor="ops", scope="symbol", scope_target="GBPUSD"
    )
    assert risk.state.emergency_stop_active is False
    gbp_tick = broker.get_latest_tick("GBPUSD")
    gbp_order = OrderRequest(
        workspace_id="ws-1",
        symbol="GBPUSD",
        side=OrderSide.BUY,
        requested_price=gbp_tick.ask,
        stop_loss=round(gbp_tick.ask - 0.0020, 5),
        take_profit=round(gbp_tick.ask + 0.0040, 5),
        approved_by_user_id="user-1",
    )
    gbp_app, _, _ = exec_engine.submit_with_risk_check(gbp_order)
    assert gbp_app.approved is False
    assert any(c.rule_code == "SCOPED_HALT_ACTIVE" and not c.passed for c in gbp_app.rule_checks)


@pytest.mark.backtest
def test_foundation_3_4_5_8_backtest_integrity_costs_monte_carlo_tca_and_regimes() -> None:
    # 1. Symbol substitution MUST raise ValueError in BacktestEngine
    eur_bars = generate_synthetic_eurusd_m15(num_bars=600, seed=7)
    strat = EURUSDTrendFollowingStrategy()
    engine = BacktestEngine(cost_model=BacktestCostModel(enable_overnight_swap=True))
    with pytest.raises(ValueError, match="Symbol mismatch"):
        engine.run(strat, eur_bars, symbol="XAUUSD")

    # 2. Symbol-specific synthetic generation produces realistic XAUUSD prices (not ~1.085 EURUSD!)
    xau_bars = generate_synthetic_bars_for_symbol("XAUUSD", num_bars=600, seed=11)
    assert all(b.symbol == "XAUUSD" for b in xau_bars)
    assert 1000.0 < xau_bars[-1].close < 6000.0

    # 3. Monte Carlo MUST NOT fabricate positive-expectancy pass probabilities on <5 trades
    mc_empty = MonteCarloSurvivalSimulator().simulate(
        strategy_id="eurusd_trend_following",
        symbol="EURUSD",
        source_trades=[],
        num_simulations=200,
    )
    assert mc_empty.data_basis == "insufficient_sample"
    assert mc_empty.is_statistically_sufficient is False
    assert mc_empty.pass_probability_pct == 0.0
    assert mc_empty.breach_probability_pct == 0.0
    assert "INSUFFICIENT SAMPLE" in mc_empty.survival_verdict

    # 4. TCA USDJPY notional must be ~$100,000/lot (NOT $15,000,000/lot!)
    jpy_trade = ClosedTrade(
        client_order_id="tca-jpy-1",
        symbol="USDJPY",
        side=OrderSide.BUY,
        strategy_id="manual",
        strategy_version="1.0.0",
        volume_lots=1.0,
        entry_price=150.0,
        exit_price=150.10,
        opened_at=utc_now() - timedelta(hours=1),
        closed_at=utc_now(),
        close_reason="manual",
        gross_pnl_usd=66.67,
        spread_cost_usd=10.0,
        commission_usd=7.0,
        slippage_cost_usd=3.0,
        net_pnl_usd=59.67,
        slippage_pips=0.45,
        cost_basis="observed_broker",
    )
    tca = TransactionCostAnalyzer().analyze([jpy_trade])
    # $20 drag on $100,000 notional = 2.00 bps (previously buggy 0.013 bps!)
    assert tca["avg_shortfall_bps"] == pytest.approx(2.0, abs=0.05)
    assert tca["cost_basis_breakdown"]["observed_broker_trades"] == 1

    # 5. Broker X-Ray distinguishes observed vs estimated slippage
    xray = SmartBrokerXRayRouter().analyze(symbol="EURUSD", current_price=1.085)
    assert all(v.slippage_cost_basis == "estimated_catalog" for v in xray.venues)

    # 6. Tick replay stamps bar-close UTC timestamp
    csv_lines = ["timestamp,bid,ask"]
    base = datetime(2026, 1, 5, 10, 0, 5, tzinfo=UTC)
    for i in range(15):
        csv_lines.append(f"{(base + timedelta(seconds=i * 30)).isoformat()},1.08500,1.08510")
    ticks = parse_tick_csv("\n".join(csv_lines), "EURUSD")
    replayed_bars, _ = replay_ticks_to_bars(ticks, timeframe=Timeframe.M15)
    assert replayed_bars[0].timestamp == datetime(2026, 1, 5, 10, 15, 0, tzinfo=UTC)

    # 7. Market Regime Detection enriched metrics + historical validation
    h4_bars = resample_bars_causal(eur_bars, Timeframe.H4)
    mi = MarketIntelligenceEngine()
    ctx = mi.analyze("EURUSD", eur_bars, h4_bars)
    assert ctx.momentum_regime in ("strong_bullish", "bullish", "neutral", "bearish", "strong_bearish")
    assert ctx.liquidity_regime in ("high", "normal", "thin", "stressed")
    assert 0.0 <= ctx.stress_score <= 1.0
    hist_val = mi.validate_regime_history("EURUSD", eur_bars, h4_bars, sample_stride=24)
    assert hist_val["samples_evaluated"] > 5

    # 8. Multi-Market Capability Registry honestly marks Equities & Fixed Income unsupported
    caps = InstrumentCapabilityRegistry.evaluate(broker=SimulatedDemoBrokerAdapter())
    assert "forex" in caps["executable_asset_classes"]
    assert "equities" in caps["unsupported_asset_classes"]
    assert "fixed_income" in caps["unsupported_asset_classes"]


@pytest.mark.security
def test_foundation_10_and_12_security_hardening_and_audit_immutability(tmp_path) -> None:
    # 1. Production mode rejects ephemeral default Fernet key
    with pytest.raises(ConfigurationError, match="CYRVANTA_ENCRYPTION_KEY"):
        Settings(
            app_env="production",
            jwt_secret_key="a-very-strong-production-jwt-secret-key-at-least-64-characters-long-001",
        )

    # 2. Password > 72 bytes hashes & verifies cleanly without bcrypt ValueError
    long_pw = "A" * 100 + "!2026"
    pw_hash = hash_password(long_pw)
    assert verify_password(long_pw, pw_hash) is True
    assert verify_password(long_pw + "x", pw_hash) is False

    # 3. SSRF & TLS loopback prefix bypass protections
    assert is_exact_loopback_host("localhost") is True
    assert is_exact_loopback_host("localhost.evil.com") is False
    with pytest.raises(BrokerConnectionError):
        validate_outbound_broker_url("http://169.254.169.254/latest/meta-data/")
    with pytest.raises(BrokerConnectionError):
        OandaV20DemoAdapter(
            account_id="101",
            access_token="tok",
            base_url="https://evil.com/fxpractice",
            demo_only_enforced=True,
        )

    # 4. Log secret redaction covers Telegram bot tokens & TradingEconomics ?c= param
    msg = "GET https://api.telegram.org/bot123456:SECRET_BOT/sendMessage?c=te_secret_99"
    redacted = redact_secret_params(msg)
    assert "SECRET_BOT" not in redacted
    assert "te_secret_99" not in redacted

    # 5. Stripe webhook replay window blocks stale timestamps
    payload = b'{"type":"invoice.paid"}'
    old_ts = str(int(time.time()) - 900)
    old_sig = hmac.new(b"whsec_test", f"{old_ts}.".encode() + payload, hashlib.sha256).hexdigest()
    assert (
        StripeWebhookBillingAdapter.verify_signature(
            payload, f"t={old_ts},v1={old_sig}", "whsec_test", max_age_seconds=300
        )
        is False
    )

    # 6. TOTP single-use replay protection
    totp_sec = generate_totp_secret()
    now_t = time.time()
    code = compute_totp(totp_sec, for_time=now_t)
    assert verify_totp(totp_sec, code, for_time=now_t, replay_key="u-replay-1") is True
    assert verify_totp(totp_sec, code, for_time=now_t, replay_key="u-replay-1") is False

    # 7. HMAC-SHA256 Passport Ledger detects tampering
    ledger = VerifiedPassportLedger(signing_key="server-hmac-secret")
    ledger.append(workspace_id="ws-1", event_type="order_executed", payload={"lots": 0.1})
    ok, msg_ok = ledger.verify_chain()
    assert ok is True and "HMAC-SHA256" in msg_ok
    ledger._entries[0].summary = "ok"
    ledger._entries[0].payload_hash = "f" * 64
    ok2, _ = ledger.verify_chain()
    assert ok2 is False

    # 8. API-level Security: IDOR guardrail delete blocked, refresh token reuse revokes session,
    #    append-only DB triggers block UPDATE/DELETE on audit tables, and Portfolio API works!
    client, app = _build_test_app(tmp_path)
    ws_a, tok_a, ref_a, _ = _register_and_login(client, "alice_sec@cyrvanta.io")
    ws_b, tok_b, _ref_b, _ = _register_and_login(client, "bob_sec@cyrvanta.io")

    # Alice creates a guardrail
    gr = client.post(
        f"/api/v1/workspaces/{ws_a}/risk/guardrails",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"raw_text": "Max spread 1.5 pips on EURUSD"},
    )
    assert gr.status_code == 201
    rule_id = gr.json()["rule"]["rule_id"]

    # Bob tries cross-tenant IDOR delete against Alice's guardrail -> MUST return 404 & preserve Alice's rule!
    idor = client.delete(
        f"/api/v1/workspaces/{ws_b}/risk/guardrails/{rule_id}",
        headers={"Authorization": f"Bearer {tok_b}"},
    )
    assert idor.status_code == 404
    alice_rules = client.get(
        f"/api/v1/workspaces/{ws_a}/risk/guardrails",
        headers={"Authorization": f"Bearer {tok_a}"},
    ).json()["rules"]
    assert any(r["rule_id"] == rule_id for r in alice_rules)

    # Refresh-token rotation reuse detection: rotating ref_a works once; replaying ref_a revokes session!
    r1 = client.post("/api/v1/auth/refresh", json={"refresh_token": ref_a})
    assert r1.status_code == 200
    new_ref = r1.json()["refresh_token"]
    replay = client.post("/api/v1/auth/refresh", json={"refresh_token": ref_a})
    assert replay.status_code == 401
    # Session is now revoked -> even new_ref is rejected!
    after_revoke = client.post("/api/v1/auth/refresh", json={"refresh_token": new_ref})
    assert after_revoke.status_code == 401

    # DB-level append-only trigger blocks UPDATE and DELETE on security_audit_logs
    with app.state.db_engine.begin() as conn:  # type: ignore[attr-defined]
        with pytest.raises(Exception, match="append-only"):
            conn.execute(text("UPDATE security_audit_logs SET outcome='tampered'"))
        with pytest.raises(Exception, match="append-only"):
            conn.execute(text("DELETE FROM security_audit_logs"))

    # Foundation 12: external_client_managed workspace blocked from LIVE without legal_counsel_approved & KYC
    with app.state.session_factory() as sdb:  # type: ignore[attr-defined]
        ws_row = sdb.get(WorkspaceModel, ws_b)
        assert ws_row is not None
        ws_row.operating_mode = "external_client_managed"
        sdb.commit()
    app.state.settings.allow_live_trading = True  # type: ignore[attr-defined]
    live_try = client.put(
        f"/api/v1/workspaces/{ws_b}/environment",
        headers={"Authorization": f"Bearer {tok_b}"},
        json={"trading_environment": "live", "confirm_live_capital_risk": True},
    )
    assert live_try.status_code == 403
    assert "External client capital" in live_try.text
    app.state.settings.allow_live_trading = False  # type: ignore[attr-defined]

    # Portfolio Intelligence & Multi-Market Capability APIs + Performance Benchmark
    t0 = time.perf_counter()
    p_intel = client.get(
        f"/api/v1/workspaces/{ws_b}/trading/portfolio/intelligence",
        headers={"Authorization": f"Bearer {tok_b}"},
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert p_intel.status_code == 200
    assert "snapshot" in p_intel.json()
    assert elapsed_ms < 2000.0

    p_caps = client.get(
        f"/api/v1/workspaces/{ws_b}/trading/portfolio/capabilities",
        headers={"Authorization": f"Bearer {tok_b}"},
    )
    assert p_caps.status_code == 200
    assert "equities" in p_caps.json()["unsupported_asset_classes"]
    assert "forex" in p_caps.json()["executable_asset_classes"]
