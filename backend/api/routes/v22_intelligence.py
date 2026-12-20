"""Institutional Quantitative Intelligence, Multi-Provider Data Failover, FX Conversion & Worker Routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.dependencies import (
    get_app_settings,
    get_authorized_workspace,
    get_db_session,
    record_security_audit,
    require_roles,
)
from backend.config import Settings
from backend.database.models import NotificationChannelModel, UserModel, WorkspaceModel
from backend.database.runtime_store import (
    delete_guardrail_row,
    persistence_summary,
    save_guardrail_row,
)
from backend.subscriptions.plans import StripeWebhookBillingAdapter
from shared.constants.markets import OrderSide, Timeframe, UserRole
from shared.models.trading import BacktestCostModel
from shared.utilities.crypto import CredentialCipher
from trading.backtesting.engine import BacktestEngine
from trading.backtesting.walk_forward import parse_ohlcv_csv

router = APIRouter(prefix="/api/v1", tags=["Quantitative Intelligence, Data Failover & Governance"])


def _get_rt(request: Request, workspace: WorkspaceModel, db: Session | None = None):
    return request.app.state.runtime_manager.get_or_create(workspace, workspace.risk_config, db=db)


# --- Request Schemas ---


class MonteCarloRequest(BaseModel):
    strategy_id: str = "eurusd_trend_following"
    symbol: str = "EURUSD"
    initial_capital_usd: float = Field(default=10_000.0, ge=10.0, le=10_000_000.0)
    daily_loss_limit_pct: float = Field(default=5.0, ge=1.0, le=25.0)
    max_drawdown_limit_pct: float = Field(default=10.0, ge=2.0, le=50.0)
    profit_target_pct: float = Field(default=8.0, ge=1.0, le=100.0)
    trailing_drawdown: bool = True
    num_simulations: int = Field(default=1000, ge=100, le=2500)
    trades_per_path: int = Field(default=60, ge=20, le=250)
    slippage_stress_multiplier: float = Field(default=1.25, ge=1.0, le=4.0)
    risk_per_trade_pct: float = Field(default=1.0, gt=0.1, le=5.0)
    seed: int = Field(default=42, ge=0, le=999999)


class DevilsAdvocateRequest(BaseModel):
    symbol: str = "EURUSD"
    side: OrderSide
    stop_loss: float = Field(gt=0)
    take_profit: float = Field(gt=0)


class CustomGuardrailCreateRequest(BaseModel):
    raw_text: str = Field(min_length=5, max_length=255)


class WalkForwardRequest(BaseModel):
    strategy_id: str = "eurusd_trend_following"
    symbol: str = "EURUSD"
    folds: int = Field(default=3, ge=2, le=6)
    train_ratio: float = Field(default=0.65, ge=0.5, le=0.8)
    initial_capital_usd: float = Field(default=10_000.0, ge=10.0, le=10_000_000.0)
    spread_pips: float = Field(default=1.2, ge=0.0, le=20.0)
    commission_per_lot_usd: float = Field(default=7.0, ge=0.0, le=50.0)
    slippage_pips: float = Field(default=0.3, ge=0.0, le=5.0)
    swap_per_overnight_usd: float = Field(default=1.25, ge=0.0, le=50.0)
    num_bars: int = Field(default=2000, ge=600, le=8000)
    seed: int = Field(default=42, ge=0, le=999999)
    csv_content: str | None = Field(default=None, max_length=2_000_000)


class NotificationChannelCreateRequest(BaseModel):
    channel_type: str = Field(pattern="^(telegram|discord|email_smtp)$")
    label: str = Field(min_length=2, max_length=120)
    config: dict[str, Any] = Field(default_factory=dict)


# --- 1. Public Keyless FX Converter (Frankfurter -> ExchangeRate-API -> Offline Fallback) ---


@router.get("/fx/rates")
def public_fx_rates(request: Request, base: str = "USD") -> dict[str, Any]:
    """Fetch live ECB / ExchangeRate-API FX rates (keyless) with automatic failover & caching."""
    return request.app.state.runtime_manager.shared_fx_converter.get_rates(base)


@router.get("/fx/convert")
def public_fx_convert(
    request: Request,
    amount: float = 100.0,
    from_ccy: str = "USD",
    to_ccy: str = "EUR",
) -> dict[str, Any]:
    """Convert currency via Frankfurter -> ExchangeRate-API failover router."""
    if amount <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Amount must be positive.")
    try:
        return request.app.state.runtime_manager.shared_fx_converter.convert(amount, from_ccy, to_ccy)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


# --- 2. Multi-Provider Real Market Data, Quota Health & FRED Macro ---


@router.get("/workspaces/{workspace_id}/providers/status")
def external_providers_status(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Report live token budgets, cache hits, failover readiness & keyless status (zero secrets)."""
    rt = _get_rt(request, workspace, db=db)
    return {
        "market_data_failover_chain": rt.market_data_router.providers_status(),
        "fx_converter_chain": rt.fx_converter.providers_status(),
        "economic_calendar": rt.calendar_service.provider.health_status(),
        "fred_macro": rt.fred_adapter.status_snapshot(),
        "news_intelligence": {
            "provider": rt.news_service.provider_name,
            "configured": bool(settings.finnhub_api_key),
            "keyless": False,
        },
        "env_configuration_guide": {
            "keyless_ready_now": [
                "Frankfurter (ECB reference FX rates)",
                "ExchangeRate-API Open Tier (open.er-api.com)",
                "TradingView Embedded Charts",
                "CYRVANTA Simulated Demo Broker (43 FX pairs)",
            ],
            "optional_env_keys": [
                "CYRVANTA_TWELVE_DATA_API_KEY (Live Quotes & OHLC Candles)",
                "CYRVANTA_FINNHUB_API_KEY (Live Quotes, Candles, FX News & Economic Calendar)",
                "CYRVANTA_ITICK_API_KEY (Live FX Quotes & Klines)",
                "CYRVANTA_ALPHA_VANTAGE_API_KEY (FX Exchange Rates & Intraday Series)",
                "CYRVANTA_EXCHANGE_RATE_API_KEY (Optional higher-tier FX converter)",
                "CYRVANTA_FINANCE_CALENDAR_API_KEY (Economic Calendar)",
                "CYRVANTA_FRED_API_KEY (Federal Reserve Macro Series: FEDFUNDS, CPI, UNRATE, 10Y)",
                "CYRVANTA_TRADING_ECONOMICS_API_KEY / CYRVANTA_FMP_API_KEY",
            ],
        },
        "persistence": persistence_summary(db, workspace.id),
    }


@router.get("/workspaces/{workspace_id}/market-data/live-quote/{symbol}")
def live_quote_with_failover(
    symbol: str,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Fetch quote via Twelve Data -> Finnhub -> iTick -> Alpha Vantage failover, falling back to broker."""
    rt = _get_rt(request, workspace, db=db)
    sym = symbol.upper().replace("/", "")
    res = rt.market_data_router.get_quote_with_failover(sym)
    if res["tick"] is not None:
        return {
            "symbol": sym,
            "provider": res["provider"],
            "is_live": True,
            "from_cache": res["from_cache"],
            "failover_events": res["failover_events"],
            "tick": res["tick"].model_dump(mode="json"),
        }
    broker_tick = rt.broker.get_latest_tick(sym)
    return {
        "symbol": sym,
        "provider": rt.broker.broker_name,
        "is_live": False,
        "from_cache": False,
        "failover_events": res["failover_events"],
        "tick": broker_tick.model_dump(mode="json"),
        "notice": (
            "No external live-quote API key active or all external providers in cooldown; "
            f"gracefully serving verified {rt.broker.broker_name} quote."
        ),
    }


@router.get("/workspaces/{workspace_id}/market-data/live-candles/{symbol}")
def live_candles_with_failover(
    symbol: str,
    request: Request,
    timeframe: Timeframe = Timeframe.M15,
    limit: int = 80,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_rt(request, workspace, db=db)
    sym = symbol.upper().replace("/", "")
    res = rt.market_data_router.get_candles_with_failover(sym, timeframe, limit=limit)
    if res["bars"]:
        return {
            "symbol": sym,
            "timeframe": timeframe.value,
            "provider": res["provider"],
            "is_live": True,
            "from_cache": res["from_cache"],
            "failover_events": res["failover_events"],
            "count": len(res["bars"]),
            "bars": [b.model_dump(mode="json") for b in res["bars"]],
        }
    bars = rt.broker.get_historical_bars(sym, timeframe, limit=limit)
    return {
        "symbol": sym,
        "timeframe": timeframe.value,
        "provider": rt.broker.broker_name,
        "is_live": False,
        "from_cache": False,
        "failover_events": res["failover_events"],
        "count": len(bars),
        "bars": [b.model_dump(mode="json") for b in bars],
    }


@router.get("/workspaces/{workspace_id}/macro/fred")
def fred_macro_indicators(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Fetch official Federal Reserve Economic Data (FRED) US macroeconomic indicators."""
    rt = _get_rt(request, workspace, db=db)
    return rt.fred_adapter.fetch_macro_indicators()


# --- 3. Cryptographically Verified Strategy Passport ---


@router.get("/workspaces/{workspace_id}/passport")
def issue_strategy_passport(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Issue & verify SHA-256 hash-chained Strategy Passport proving execution integrity."""
    rt = _get_rt(request, workspace, db=db)
    trades = rt.get_closed_trades()
    summary = rt.analytics.compute_summary(trades, initial_capital_usd=rt.get_equity_baseline())
    passport = rt.passport_ledger.issue_passport(
        workspace_id=workspace.id,
        workspace_name=workspace.name,
        trading_environment=workspace.trading_environment,
        closed_trades=trades,
        summary=summary,
    )
    return {"passport": passport.model_dump(mode="json")}


@router.get("/passport/verify/{passport_id}")
def verify_public_strategy_passport(passport_id: str, request: Request) -> dict[str, Any]:
    """Public read-only verification endpoint for a shareable CYRVANTA Strategy Passport ID."""
    found = request.app.state.runtime_manager.find_passport(passport_id)
    if found is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Strategy Passport '{passport_id}' not found in active registry.",
        )
    return {"verified": found.chain_verified, "passport": found.model_dump(mode="json")}


# --- 4. Regime-Adaptive Meta-Allocator ---


@router.get("/workspaces/{workspace_id}/strategies/meta-allocation")
def strategy_meta_allocation(
    request: Request,
    symbol: str = "EURUSD",
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Compute live regime-adaptive capital allocation weights across all 6 core strategies."""
    rt = _get_rt(request, workspace, db=db)
    sym = symbol.upper().replace("/", "")
    m15 = rt.get_bars_resilient(sym, Timeframe.M15, limit=160)
    h4 = rt.get_bars_resilient(sym, Timeframe.H4, limit=120)
    ctx = rt.intelligence.analyze(sym, m15, h4)
    report = rt.meta_allocator.compute(
        ctx,
        enabled_strategy_ids=rt.strategy_registry.enabled_ids(),
    )
    return report.model_dump(mode="json")


# --- 5. Prop-Firm & Drawdown Survival Monte Carlo ---


@router.post("/workspaces/{workspace_id}/strategies/monte-carlo")
def run_monte_carlo_survival(
    body: MonteCarloRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Run bootstrap Monte Carlo survival simulation against prop-firm / personal drawdown limits."""
    rt = _get_rt(request, workspace, db=db)
    try:
        strategy = rt.strategy_registry.get(body.strategy_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    bars, candle_source, is_synthetic = rt.resolve_research_bars(
        symbol=body.symbol,
        num_bars=1800,
        seed=body.seed,
        data_source="auto",
    )
    engine = BacktestEngine(
        initial_capital_usd=body.initial_capital_usd,
        cost_model=BacktestCostModel(),
        risk_limits=rt.risk_engine.limits,
    )
    bt = engine.run(
        strategy,
        bars,
        symbol=body.symbol,
        data_source=candle_source,
        is_synthetic=is_synthetic,
    )
    report = rt.monte_carlo.simulate(
        strategy_id=body.strategy_id,
        symbol=body.symbol,
        source_trades=bt.trades,
        initial_capital_usd=body.initial_capital_usd,
        daily_loss_limit_pct=body.daily_loss_limit_pct,
        max_drawdown_limit_pct=body.max_drawdown_limit_pct,
        profit_target_pct=body.profit_target_pct,
        trailing_drawdown=body.trailing_drawdown,
        num_simulations=body.num_simulations,
        trades_per_path=body.trades_per_path,
        slippage_stress_multiplier=body.slippage_stress_multiplier,
        risk_per_trade_pct=body.risk_per_trade_pct,
        seed=body.seed,
    )
    out = report.model_dump(mode="json")
    out["candle_source"] = candle_source
    out["is_synthetic_data"] = is_synthetic
    return out


# --- 6. Devil's Advocate Pre-Trade Copilot & Custom Guardrails ---


@router.post("/workspaces/{workspace_id}/trading/devils-advocate")
def run_devils_advocate_check(
    body: DevilsAdvocateRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Run strictly read-only factual counter-argument scrutiny prior to trade execution."""
    rt = _get_rt(request, workspace, db=db)
    sym = body.symbol.upper().replace("/", "")
    tick = rt.broker.get_latest_tick(sym)
    m15 = rt.broker.get_historical_bars(sym, Timeframe.M15, limit=160)
    h4 = rt.broker.get_historical_bars(sym, Timeframe.H4, limit=120)
    ctx = rt.intelligence.analyze(sym, m15, h4)
    account = rt.broker.get_account_snapshot(workspace_id=workspace.id)
    open_pos = rt.broker.get_open_positions()
    blackouts = rt.calendar_service.get_active_blackout_events(sym)

    report = rt.devils_advocate.challenge_trade(
        symbol=sym,
        side=body.side,
        tick=tick,
        context=ctx,
        account=account,
        open_positions=open_pos,
        upcoming_blackout_events=blackouts,
        stop_loss=body.stop_loss,
        take_profit=body.take_profit,
        max_daily_loss_pct=rt.risk_engine.limits.max_daily_loss_pct,
        max_drawdown_pct=rt.risk_engine.limits.max_drawdown_pct,
    )
    custom_blocks = rt.guardrails.evaluate(workspace_id=workspace.id, symbol=sym, tick=tick, context=ctx)
    return {
        "report": report.model_dump(mode="json"),
        "custom_guardrail_blocks": custom_blocks,
    }


@router.get("/workspaces/{workspace_id}/risk/guardrails")
def list_custom_guardrails(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_rt(request, workspace, db=db)
    rules = rt.guardrails.list_rules(workspace.id)
    return {"count": len(rules), "rules": [r.model_dump(mode="json") for r in rules]}


@router.post("/workspaces/{workspace_id}/risk/guardrails", status_code=status.HTTP_201_CREATED)
def create_custom_guardrail(
    body: CustomGuardrailCreateRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Compile a plain-English risk rule into a deterministic, DB-persisted pre-trade guardrail."""
    rt = _get_rt(request, workspace, db=db)
    try:
        rule = rt.guardrails.add_from_text(workspace.id, body.raw_text)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    save_guardrail_row(db, rule)
    record_security_audit(
        db,
        action="risk.guardrail.create",
        resource=f"guardrail:{rule.rule_id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details={"rule_type": rule.rule_type, "raw_text": rule.raw_text},
    )
    return {"rule": rule.model_dump(mode="json")}


@router.delete("/workspaces/{workspace_id}/risk/guardrails/{rule_id}")
def delete_custom_guardrail(
    rule_id: str,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_rt(request, workspace, db=db)
    removed_db = delete_guardrail_row(db, rule_id, workspace_id=workspace.id)
    removed_mem = rt.guardrails.delete(rule_id)
    if not removed_db and not removed_mem:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Guardrail '{rule_id}' not found in workspace.",
        )
    return {"deleted": True, "rule_id": rule_id}


# --- 7. Competitive Reality #1: CSV OHLCV Importer & Multi-Fold Walk-Forward Validation ---


@router.post("/workspaces/{workspace_id}/backtests/walk-forward")
def run_walk_forward_validation(
    body: WalkForwardRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Run rolling multi-fold out-of-sample walk-forward validation on uploaded CSV or historical bars."""
    rt = _get_rt(request, workspace, db=db)
    try:
        strategy = rt.strategy_registry.get(body.strategy_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if body.csv_content and body.csv_content.strip():
        try:
            bars = parse_ohlcv_csv(body.csv_content, symbol=body.symbol, timeframe=Timeframe.M15)
            data_source = "uploaded_broker_csv"
            is_synthetic = False
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    else:
        bars, data_source, is_synthetic = rt.resolve_research_bars(
            symbol=body.symbol,
            num_bars=body.num_bars,
            seed=body.seed,
            data_source="auto",
        )

    rt.walk_forward.initial_capital_usd = body.initial_capital_usd
    rt.walk_forward.cost_model = BacktestCostModel(
        spread_pips=body.spread_pips,
        commission_per_lot_round_turn_usd=body.commission_per_lot_usd,
        slippage_pips=body.slippage_pips,
    )
    report = rt.walk_forward.run(
        strategy,
        bars,
        symbol=body.symbol,
        folds=body.folds,
        train_ratio=body.train_ratio,
        swap_per_overnight_usd=body.swap_per_overnight_usd,
        data_source=data_source,
    )
    return report.model_dump(mode="json")


# --- 8. 24/7 Headless Worker Telemetry & External Notification Channels ---


@router.get("/workspaces/{workspace_id}/worker/status")
def background_worker_status(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
) -> dict[str, Any]:
    daemon = request.app.state.bg_daemon
    ws_hub = request.app.state.ws_hub
    return {
        "worker": daemon.status_snapshot(),
        "ws_connections_total": ws_hub.total_connections(),
        "ws_workspace_subscribed": ws_hub.has_clients(workspace.id),
    }


@router.post("/workspaces/{workspace_id}/worker/tick")
async def trigger_worker_tick(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    _get_rt(request, workspace, db=db)
    res = await request.app.state.bg_daemon.run_once()
    return {"tick_result": res}


@router.get("/workspaces/{workspace_id}/notifications/channels")
def list_notification_channels(
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(NotificationChannelModel).where(NotificationChannelModel.workspace_id == workspace.id)
    ).all()
    return [
        {
            "id": r.id,
            "channel_type": r.channel_type,
            "label": r.label,
            "enabled": r.enabled,
            "configured": bool(r.encrypted_config),
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/workspaces/{workspace_id}/notifications/channels", status_code=status.HTTP_201_CREATED)
def add_notification_channel(
    body: NotificationChannelCreateRequest,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    cipher = CredentialCipher(settings.encryption_key)
    row = NotificationChannelModel(
        workspace_id=workspace.id,
        channel_type=body.channel_type,
        label=body.label,
        encrypted_config=cipher.encrypt_dict(body.config),
        enabled=True,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "channel_type": row.channel_type,
        "label": row.label,
        "enabled": row.enabled,
        "configured": True,
    }


@router.post("/workspaces/{workspace_id}/notifications/channels/{channel_id}/test")
def test_notification_channel(
    channel_id: str,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    row = db.get(NotificationChannelModel, channel_id)
    if row is None or row.workspace_id != workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Channel not found.")
    cipher = CredentialCipher(settings.encryption_key)
    cfg = cipher.decrypt_dict(row.encrypted_config)
    disp = request.app.state.dispatcher
    if row.channel_type == "telegram":
        return disp.send_telegram(
            bot_token=str(cfg.get("bot_token", "")),
            chat_id=str(cfg.get("chat_id", "")),
            text=f"Test alert from CYRVANTA workspace '{workspace.name}'.",
        )
    if row.channel_type == "discord":
        return disp.send_discord(
            webhook_url=str(cfg.get("webhook_url", "")),
            text=f"Test alert from CYRVANTA workspace '{workspace.name}'.",
        )
    return disp.send_email_smtp(
        to_email=str(cfg.get("to_email", user.email)),
        subject="CYRVANTA Alert Channel Test",
        body=f"Verified test alert for workspace '{workspace.name}'.",
    )


@router.delete("/workspaces/{workspace_id}/notifications/channels/{channel_id}")
def delete_notification_channel(
    channel_id: str,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    row = db.get(NotificationChannelModel, channel_id)
    if row is None or row.workspace_id != workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Channel not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True, "channel_id": channel_id}


# --- 9. Stripe Webhook Signature Verification Endpoint ---


@router.post("/billing/webhook/stripe")
async def stripe_billing_webhook(
    request: Request,
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """HMAC-SHA256 verified Stripe billing webhook receiver (inert until secret configured)."""
    if not settings.stripe_webhook_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Stripe billing webhook is not active in Demo No-Op mode.",
        )
    raw_body = await request.body()
    max_age = 300 if settings.app_env != "test" else None
    if not StripeWebhookBillingAdapter.verify_signature(
        raw_body,
        stripe_signature or "",
        settings.stripe_webhook_secret,
        max_age_seconds=max_age,
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired Stripe-Signature header."
        )
    return {"received": True, "signature_verified": True}
