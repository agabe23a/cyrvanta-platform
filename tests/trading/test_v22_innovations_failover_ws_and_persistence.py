"""V2.2 Comprehensive Tests: Multi-Provider Failover, 4 Innovative Engines, WebSockets, 24/7 Worker, Multi-Broker & DB Persistence."""

from __future__ import annotations

import hashlib
import hmac
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.config import Settings
from backend.notifications.dispatchers import NotificationDispatcher
from backend.subscriptions.plans import StripeWebhookBillingAdapter
from shared.constants.markets import Timeframe
from shared.utilities.exceptions import BrokerConnectionError
from trading.analytics.passport import VerifiedPassportLedger
from trading.backtesting.monte_carlo import MonteCarloSurvivalSimulator
from trading.backtesting.walk_forward import parse_ohlcv_csv
from trading.brokers.certification import run_broker_certification as run_certification
from trading.brokers.multi_broker import OandaV20DemoAdapter
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.economic_calendar.providers import (
    DemoReferenceCalendarProvider,
    FailoverEconomicCalendarProvider,
    FinanceCalendarAdapter,
    FREDMacroAdapter,
)
from trading.market_data.fx_rates import (
    ExchangeRateAPIProvider,
    FrankfurterProvider,
    FXConverterRouter,
)
from trading.market_data.historical import generate_synthetic_eurusd_m15
from trading.market_data.providers import (
    AlphaVantageProvider,
    FinnhubMarketProvider,
    ITickMarketProvider,
    MarketDataFailoverRouter,
    TwelveDataProvider,
)
from trading.news_intelligence.service import NewsIntelligenceService
from trading.risk_engine.custom_guardrails import CustomGuardrailCompiler


def _build_client(stripe_secret: str = "") -> tuple[TestClient, object]:
    settings = Settings(
        app_env="test",
        database_url="sqlite:///:memory:",
        rate_limit_requests=500,
        enable_background_worker=False,
        stripe_webhook_secret=stripe_secret,
    )
    app = create_app(settings=settings)
    return TestClient(app), app


def test_market_data_quota_protection_and_automatic_provider_failover() -> None:
    """When Twelve Data hits HTTP 429, router trips cooldown and seamlessly fails over to Finnhub."""
    td_calls = 0
    fh_calls = 0

    def td_handler(req: httpx.Request) -> httpx.Response:
        nonlocal td_calls
        td_calls += 1
        return httpx.Response(429, json={"code": 429, "message": "API credits exhausted"})

    def fh_handler(req: httpx.Request) -> httpx.Response:
        nonlocal fh_calls
        fh_calls += 1
        return httpx.Response(200, json={"c": 1.08765, "t": 1733150000})

    td = TwelveDataProvider("td-key", transport=httpx.MockTransport(td_handler))
    fh = FinnhubMarketProvider("fh-key", transport=httpx.MockTransport(fh_handler))
    it = ITickMarketProvider("it-key", transport=httpx.MockTransport(lambda _: httpx.Response(500)))
    av = AlphaVantageProvider("av-key", transport=httpx.MockTransport(lambda _: httpx.Response(500)))
    router = MarketDataFailoverRouter([td, fh, it, av])

    r1 = router.get_quote_with_failover("EURUSD")
    assert r1["is_live"] is True
    assert r1["provider"] == "finnhub"
    assert r1["from_cache"] is False
    assert len(r1["failover_events"]) == 1
    assert td_calls == 1 and fh_calls == 1

    # Second call hits Finnhub TTL cache AND skips cooled-down Twelve Data -> zero extra token burn!
    r2 = router.get_quote_with_failover("EURUSD")
    assert r2["provider"] == "finnhub"
    assert r2["from_cache"] is True
    assert td_calls == 1 and fh_calls == 1


def test_fx_converter_frankfurter_to_exchangerate_failover_and_fred_macro() -> None:
    def ff_fail(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"message": "too many requests"})

    def er_ok(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"result": "success", "rates": {"EUR": 0.92, "KES": 129.5}})

    fx = FXConverterRouter(
        frankfurter=FrankfurterProvider(transport=httpx.MockTransport(ff_fail)),
        exchangerate_api=ExchangeRateAPIProvider(transport=httpx.MockTransport(er_ok)),
    )
    conv = fx.convert(100.0, "USD", "KES")
    assert conv["provider"] == "exchangerate_api"
    assert conv["is_live"] is True
    assert conv["converted_amount"] == pytest.approx(12950.0)
    assert len(conv["failover_events"]) == 1

    # FRED Macro & FinanceCalendar + Finnhub News mock verification
    fred = FREDMacroAdapter(
        api_key="fred-test",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "observations": [
                        {"date": "2026-11-01", "value": "4.50"},
                        {"date": "2026-10-01", "value": "4.75"},
                    ]
                },
            )
        ),
    )
    fred_res = fred.fetch_macro_indicators()
    assert fred_res["is_live"] is True
    assert len(fred_res["indicators"]) == 5

    fc_fail = FinanceCalendarAdapter("fc-key", transport=httpx.MockTransport(lambda _: httpx.Response(503)))
    cal = FailoverEconomicCalendarProvider([fc_fail], DemoReferenceCalendarProvider())
    from datetime import timedelta

    from shared.utilities.time_utils import utc_now

    events = cal.fetch_events(utc_now() - timedelta(days=1), utc_now() + timedelta(days=7))
    assert len(events) > 0
    assert cal.active_provider_name == "demo_reference"

    news = NewsIntelligenceService(
        finnhub_api_key="fh-key",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json=[
                    {
                        "id": 99,
                        "headline": "ECB holds EUR rates steady",
                        "summary": "Policy note",
                        "source": "Reuters",
                        "datetime": 1733150000,
                    }
                ],
            )
        ),
    ).list_news()
    assert news["provider"] == "finnhub_news"
    assert news["is_live_provider"] is True
    assert news["count"] == 1


def test_hash_chain_passport_tamper_detection_and_oanda_demo_lock() -> None:
    ledger = VerifiedPassportLedger()
    e1 = ledger.append(workspace_id="ws-1", event_type="order_executed", payload={"symbol": "EURUSD"})
    e2 = ledger.append(workspace_id="ws-1", event_type="order_closed", payload={"pnl": 25.0})
    assert e2.prev_hash == e1.entry_hash
    valid, _ = ledger.verify_chain()
    assert valid is True

    # Tampering a historical entry breaks cryptographic verification immediately
    ledger._entries[0].payload_hash = "deadbeef" * 8
    valid_after, msg = ledger.verify_chain()
    assert valid_after is False
    assert "tamper" in msg.lower()

    # OANDA adapter MUST reject live URLs when demo_only_enforced=True
    with pytest.raises(BrokerConnectionError, match="fxpractice"):
        OandaV20DemoAdapter(
            account_id="001",
            access_token="tok",
            base_url="https://api-fxtrade.oanda.com/v3",
            demo_only_enforced=True,
        )

    # Broker certification harness passes on Simulated Demo
    cert = run_certification(SimulatedDemoBrokerAdapter())
    assert cert["certified"] is True


def test_monte_carlo_survival_and_csv_parser_and_guardrail_compiler() -> None:
    mc = MonteCarloSurvivalSimulator().simulate(
        strategy_id="eurusd_trend_following",
        symbol="EURUSD",
        source_trades=[],
        initial_capital_usd=100.0,
        daily_loss_limit_pct=5.0,
        max_drawdown_limit_pct=10.0,
        profit_target_pct=8.0,
        num_simulations=300,
        trades_per_path=40,
    )
    assert mc.num_simulations == 300
    assert len(mc.equity_fan) >= 5
    assert 0.0 <= mc.pass_probability_pct <= 100.0
    assert 0.0 <= mc.breach_probability_pct <= 100.0

    # Build valid 220-bar CSV and parse cleanly
    bars = generate_synthetic_eurusd_m15(num_bars=220, seed=11)
    lines = ["timestamp,open,high,low,close,volume"]
    for b in bars:
        lines.append(f"{b.timestamp.isoformat()},{b.open},{b.high},{b.low},{b.close},{b.volume}")
    parsed = parse_ohlcv_csv("\n".join(lines), symbol="EURUSD", timeframe=Timeframe.M15)
    assert len(parsed) == 220

    compiler = CustomGuardrailCompiler()
    r1 = compiler.compile("ws-1", "Never trade JPY pairs on Friday after 14:00 UTC")
    assert r1.rule_type == "block_day_time"
    assert r1.target_currency_or_symbol == "JPY"
    assert r1.day_of_week == 4
    assert r1.after_hour_utc == 14

    r2 = compiler.compile("ws-1", "Max spread 1.5 pips on EURUSD")
    assert r2.rule_type == "max_spread_pips"
    assert r2.threshold_value == 1.5

    # Notification dispatcher mock delivery
    disp = NotificationDispatcher(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"ok": True}))
    )
    assert disp.send_telegram(bot_token="123:abc", chat_id="456", text="Hi")["delivered"] is True
    assert (
        disp.send_discord(webhook_url="https://discord.com/api/webhooks/1/2", text="Hi")["delivered"] is True
    )


@pytest.mark.integration
def test_v22_api_innovations_refresh_ws_persistence_metrics_and_webhooks() -> None:
    secret = "whsec_cyrvanta_test_secret_123"
    client, app = _build_client(stripe_secret=secret)

    # 1. Public Prometheus /metrics & keyless /fx/convert
    m = client.get("/metrics")
    assert m.status_code == 200
    assert "cyrvanta_database_up 1" in m.text

    fx = client.get("/api/v1/fx/convert?amount=50&from_ccy=USD&to_ccy=EUR")
    assert fx.status_code == 200
    assert fx.json()["converted_amount"] > 0

    # 2. Register, Login & Refresh Token Rotation
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "v22@cyrvanta.io",
            "full_name": "V22 Quant",
            "password": "StrongPassword!2026",
            "age": 29,
            "country_code": "US",
            "accept_required_policies": True,
        },
    )
    assert reg.status_code == 201
    ws_id = reg.json()["workspace"]["id"]
    login_data = client.post(
        "/api/v1/auth/login",
        json={"email": "v22@cyrvanta.io", "password": "StrongPassword!2026"},
    ).json()
    tok = login_data["access_token"]
    ref_tok = login_data["refresh_token"]

    rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": ref_tok})
    assert rotated.status_code == 200
    tok = rotated.json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # 3. Providers status, Live Quote Failover & FRED Macro
    pstat = client.get(f"/api/v1/workspaces/{ws_id}/providers/status", headers=headers)
    assert pstat.status_code == 200
    assert len(pstat.json()["market_data_failover_chain"]) == 4

    lq = client.get(f"/api/v1/workspaces/{ws_id}/market-data/live-quote/EURUSD", headers=headers)
    assert lq.status_code == 200
    assert lq.json()["tick"]["bid"] > 0

    # 4. Meta-Allocator (6 core strategies summing to ~100%)
    meta = client.get(f"/api/v1/workspaces/{ws_id}/strategies/meta-allocation?symbol=EURUSD", headers=headers)
    assert meta.status_code == 200
    allocs = meta.json()["allocations"]
    assert len(allocs) == 6
    assert sum(a["weight_pct"] for a in allocs) == pytest.approx(100.0, abs=0.5)

    # 5. Prop-Firm Monte Carlo Survival & Multi-Fold Walk-Forward
    mc = client.post(
        f"/api/v1/workspaces/{ws_id}/strategies/monte-carlo",
        headers=headers,
        json={"strategy_id": "eurusd_trend_following", "num_simulations": 250, "initial_capital_usd": 10000},
    )
    assert mc.status_code == 200
    assert mc.json()["num_simulations"] == 250

    wf = client.post(
        f"/api/v1/workspaces/{ws_id}/backtests/walk-forward",
        headers=headers,
        json={"strategy_id": "eurusd_trend_following", "folds": 2, "num_bars": 800},
    )
    assert wf.status_code == 200
    assert wf.json()["folds_count"] == 2

    # 6. Devil's Advocate + Plain-English Custom Guardrail Enforcement + DB Persistence
    tick = lq.json()["tick"]
    da = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/devils-advocate",
        headers=headers,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "stop_loss": round(tick["ask"] - 0.0020, 5),
            "take_profit": round(tick["ask"] + 0.0045, 5),
        },
    )
    assert da.status_code == 200
    assert da.json()["report"]["advisory_only"] is True

    # Add strict custom guardrail ("Max spread 0.01 pips on EURUSD") -> MUST block order!
    grd = client.post(
        f"/api/v1/workspaces/{ws_id}/risk/guardrails",
        headers=headers,
        json={"raw_text": "Max spread 0.01 pips on EURUSD"},
    )
    assert grd.status_code == 201
    rule_id = grd.json()["rule"]["rule_id"]

    blocked_order = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/orders",
        headers=headers,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "stop_loss": round(tick["ask"] - 0.0025, 5),
            "take_profit": round(tick["ask"] + 0.0055, 5),
        },
    )
    assert blocked_order.status_code == 400
    assert "Custom guardrail" in blocked_order.text

    # Delete guardrail -> order now succeeds AND writes SHA-256 Strategy Passport link!
    assert (
        client.delete(f"/api/v1/workspaces/{ws_id}/risk/guardrails/{rule_id}", headers=headers).status_code
        == 200
    )
    ok_order = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/orders",
        headers=headers,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "stop_loss": round(tick["ask"] - 0.0025, 5),
            "take_profit": round(tick["ask"] + 0.0055, 5),
        },
    )
    assert ok_order.status_code == 200
    assert len(ok_order.json()["passport_entry_hash"]) == 64

    # Issue & publicly verify Strategy Passport
    pp = client.get(f"/api/v1/workspaces/{ws_id}/passport", headers=headers)
    assert pp.status_code == 200
    pid = pp.json()["passport"]["passport_id"]
    assert pp.json()["passport"]["chain_verified"] is True
    assert pp.json()["passport"]["chain_length"] >= 1

    pub_verify = client.get(f"/api/v1/passport/verify/{pid}")
    assert pub_verify.status_code == 200
    assert pub_verify.json()["verified"] is True

    # 7. Simulate server restart by clearing in-memory runtime cache -> verify DB rehydration!
    assert (
        client.put(
            f"/api/v1/workspaces/{ws_id}/trading/bot/config",
            headers=headers,
            json={"enabled": True, "magic_number": 987654},
        ).status_code
        == 200
    )
    app.state.runtime_manager._runtimes.clear()  # type: ignore[attr-defined]
    rehydrated_bot = client.get(f"/api/v1/workspaces/{ws_id}/trading/bot/status", headers=headers)
    assert rehydrated_bot.status_code == 200
    # Hydrate happens on first db-backed call (alerts/bot/config/etc.)
    client.get(f"/api/v1/workspaces/{ws_id}/trading/alerts", headers=headers)
    rehydrated_bot2 = client.get(f"/api/v1/workspaces/{ws_id}/trading/bot/status", headers=headers)
    assert rehydrated_bot2.json()["config"]["magic_number"] == 987654

    # 8. Authenticated WebSocket Streaming + Ping/Pong
    with client.websocket_connect(f"/api/v1/ws/{ws_id}?token={tok}") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "connected"
        assert hello["workspace_id"] == ws_id
        ws.send_text("ping")
        pong = ws.receive_json()
        assert pong["type"] == "pong"

    # 9. Background worker on-demand tick & Stripe HMAC webhook verification
    tick_res = client.post(f"/api/v1/workspaces/{ws_id}/worker/tick", headers=headers)
    assert tick_res.status_code == 200
    assert tick_res.json()["tick_result"]["cycles_executed"] >= 1

    payload_bytes = json.dumps({"type": "customer.subscription.updated"}).encode("utf-8")
    ts = "1733150000"
    sig = hmac.new(secret.encode("utf-8"), f"{ts}.".encode() + payload_bytes, hashlib.sha256).hexdigest()
    assert StripeWebhookBillingAdapter.verify_signature(payload_bytes, f"t={ts},v1={sig}", secret) is True
    assert (
        client.post(
            "/api/v1/billing/webhook/stripe",
            content=payload_bytes,
            headers={"Stripe-Signature": f"t={ts},v1={sig}"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/billing/webhook/stripe",
            content=payload_bytes,
            headers={"Stripe-Signature": "t=1733150000,v1=bad"},
        ).status_code
        == 400
    )
