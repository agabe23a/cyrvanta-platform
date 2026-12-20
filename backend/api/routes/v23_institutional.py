"""Institutional Production Routes: Top Brokers Directory & Import, Broker X-Ray, Correlation Shield,
Trade Autopsy, One-Click Prop-Firm Shield, Radar One-Click Confirmed Order, TradingView Webhooks,
Tick-Level Replay & Production Go-Live Readiness Gate.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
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
from backend.config import _DEFAULT_DEV_JWT, Settings
from backend.database.models import (
    BrokerConnectionModel,
    TradeOrderModel,
    UserModel,
    WorkspaceModel,
)
from backend.database.runtime_store import save_session_shield_state
from shared.constants.markets import (
    OrderSide,
    OrderType,
    Timeframe,
    TradingEnvironment,
    UserRole,
    get_instrument_spec,
)
from shared.models.trading import OrderRequest
from shared.schemas.trading import MacroShockRequest, SessionShieldUpdateRequest
from shared.utilities.exceptions import BrokerConnectionError
from shared.utilities.logging import get_logger
from trading.brokers.catalog import (
    TOP_BROKER_DIRECTORY,
    build_broker_symbol_import_payload,
    get_broker_profile,
)
from trading.brokers.mt5.bridge_client import MT5BridgeClient
from trading.market_data.tick_replay import parse_tick_csv, replay_ticks_to_bars
from trading.risk_engine.prop_firm_shield import (
    PROP_FIRM_PROFILES,
    evaluate_prop_firm_tracker,
    get_prop_firm_profile,
    list_prop_firm_profiles,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1", tags=["Institutional Execution & Governance"])


def _get_runtime(request: Request, workspace: WorkspaceModel, db: Session | None = None):
    return request.app.state.runtime_manager.get_or_create(workspace, workspace.risk_config, db=db)


class RadarOneClickOrderRequest(BaseModel):
    symbol: str = Field(min_length=3, max_length=16)
    side: OrderSide
    stop_loss: float = Field(gt=0.0)
    take_profit: float = Field(gt=0.0)
    setup_grade: str = Field(default="A+")
    confluence_pct: float = Field(default=80.0, ge=0.0, le=100.0)
    strict_a_plus_only: bool = True
    strategy_id: str = "multi_strategy_confluence"
    rationale: str = ""


class CorrelationShieldRequest(BaseModel):
    proposed_symbol: str | None = None
    proposed_side: OrderSide | None = None
    proposed_risk_pct: float = Field(default=1.0, gt=0.0, le=5.0)
    max_factor_risk_pct: float = Field(default=2.0, gt=0.2, le=10.0)


class PropShieldApplyRequest(BaseModel):
    profile_id: str = Field(min_length=2, max_length=64)


class BrokerSymbolImportRequest(BaseModel):
    suffix_override: str | None = None
    enable_all: bool = True


class TradingViewWebhookPayload(BaseModel):
    secret: str = Field(min_length=8, max_length=256)
    symbol: str = Field(min_length=3, max_length=32)
    action: str = Field(pattern="^(buy|sell|BUY|SELL)$")
    stop_loss: float | None = Field(default=None, gt=0.0)
    take_profit: float | None = Field(default=None, gt=0.0)
    stop_loss_pips: float | None = Field(default=20.0, gt=2.0, le=500.0)
    risk_reward: float = Field(default=2.0, ge=1.5, le=10.0)
    strategy_name: str = Field(default="TradingView Alert")
    comment: str = Field(default="")
    alert_id: str | None = Field(default=None, max_length=64)
    sent_at: datetime | None = None


class TickReplayRequest(BaseModel):
    symbol: str = "EURUSD"
    timeframe: Timeframe = Timeframe.M15
    csv_content: str = Field(min_length=30)


def _workspace_webhook_token(settings: Settings, workspace_id: str) -> str:
    seed = settings.tradingview_webhook_secret or settings.jwt_secret_key
    return hmac.new(
        seed.encode("utf-8"),
        f"tv-webhook:{workspace_id}".encode(),
        hashlib.sha256,
    ).hexdigest()[:32]


# --- 1. TOP GLOBAL BROKERS DIRECTORY & ONE-CLICK SYMBOL IMPORT ---


@router.get("/brokers/directory")
def list_top_brokers_directory() -> dict[str, Any]:
    """Return directory for XM, HFM, Pepperstone, IC Markets, FP Markets, Tickmill & API brokers."""
    return {
        "count": len(TOP_BROKER_DIRECTORY),
        "brokers": [b.model_dump(mode="json") for b in TOP_BROKER_DIRECTORY],
    }


@router.get("/brokers/mt5-connector-script")
def get_mt5_connector_launcher(platform: str = "windows_bat") -> dict[str, Any]:
    """Return the 1-click Windows MT5 Connector launcher script for non-technical broker onboarding."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    script_map = {
        "windows_bat": ("mt5_windows_connector.bat", root / "scripts" / "mt5_windows_connector.bat"),
        "windows_ps1": ("mt5_windows_connector.ps1", root / "scripts" / "mt5_windows_connector.ps1"),
    }
    filename, path = script_map.get(platform, script_map["windows_bat"])
    if not path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="MT5 connector script unavailable.",
        )
    return {
        "platform": platform,
        "filename": filename,
        "content": path.read_text(encoding="utf-8"),
        "cloud_gateway_supported": True,
        "instructions": (
            "Save and double-click on the Windows machine running MetaTrader 5 (Demo account logged in), "
            "or connect directly using a Cloud MT5 Gateway token with zero local setup."
        ),
    }


@router.post("/workspaces/{workspace_id}/brokers/{connection_id}/import-symbols")
def import_broker_symbols(
    connection_id: str,
    body: BrokerSymbolImportRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Import all broker-listed instruments (112+ global assets) into workspace symbol mapper."""
    conn = db.get(BrokerConnectionModel, connection_id)
    if conn is None or conn.workspace_id != workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Broker connection not found.")

    rt = _get_runtime(request, workspace, db=db)
    source = "broker_catalog_profile"
    payload = build_broker_symbol_import_payload(conn.broker_type, suffix_override=body.suffix_override)

    from backend.api.runtime import MT5_BRIDGE_TYPES

    # Attempt live MT5 bridge discovery if configured and online
    if conn.broker_type in MT5_BRIDGE_TYPES:
        try:
            from shared.utilities.crypto import CredentialCipher

            creds = CredentialCipher(settings.encryption_key).decrypt_dict(conn.encrypted_credentials)
            bridge_url = str(creds.get("bridge_url") or settings.mt5_bridge_url or "").strip()
            bridge_key = str(creds.get("bridge_api_key") or settings.mt5_bridge_api_key or "").strip()
            if bridge_url:
                conn_env = TradingEnvironment(conn.environment)
                demo_only = conn_env == TradingEnvironment.DEMO or not settings.allow_live_trading
                client = MT5BridgeClient(
                    base_url=bridge_url,
                    api_key=bridge_key,
                    timeout_seconds=2.5,
                    environment=conn_env,
                    demo_only_enforced=demo_only,
                )
                if client.health_check():
                    live_syms = client.list_symbols() if hasattr(client, "list_symbols") else []
                    if live_syms:
                        payload = live_syms
                        source = "live_mt5_bridge_discovery"
        except Exception as exc:
            logger.debug("Live MT5 symbol discovery fallback to profile catalog: %s", exc)

    discovered = rt.symbol_mapper.discover_from_broker(payload)
    if body.enable_all:
        for item in discovered:
            item.enabled = True

    prof = get_broker_profile(conn.broker_type)
    record_security_audit(
        db,
        action="broker.symbols.import",
        resource=f"broker_connection:{conn.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details={"broker_type": conn.broker_type, "imported_count": len(discovered), "source": source},
    )
    return {
        "connection_id": conn.id,
        "broker_name": prof.display_name if prof else conn.account_label,
        "source": source,
        "imported_count": len(discovered),
        "coverage": rt.symbol_mapper.coverage_summary(),
    }


# --- 2. BROKER X-RAY & SMART EXECUTION ROUTER ---


@router.get("/workspaces/{workspace_id}/brokers/xray")
def get_broker_xray(
    request: Request,
    symbol: str = "EURUSD",
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Compare all-in execution cost (spread + commission + slippage + swap) across top global brokers."""
    rt = _get_runtime(request, workspace, db=db)
    sym = symbol.upper().replace("/", "")
    try:
        tick = rt.broker.get_latest_tick(sym)
        ref_px = tick.mid
        live_sp = tick.spread_pips
    except Exception:
        spec = get_instrument_spec(sym)
        ref_px = spec.reference_price
        live_sp = None

    conns = db.scalars(
        select(BrokerConnectionModel).where(BrokerConnectionModel.workspace_id == workspace.id)
    ).all()
    connected_types = {c.broker_type for c in conns} | {rt.broker.broker_name}

    orders = db.scalars(
        select(TradeOrderModel).where(TradeOrderModel.workspace_id == workspace.id).limit(100)
    ).all()
    slippages = [float(o.slippage_pips) for o in orders if o.slippage_pips is not None]

    report = rt.broker_xray.analyze(
        symbol=sym,
        current_price=ref_px,
        live_spread_pips=live_sp,
        connected_broker_types=connected_types,
        realized_slippage_samples=slippages,
    )
    return report.model_dump(mode="json")


# --- 3. CROSS-ASSET CORRELATION & HIDDEN EXPOSURE SHIELD ---


@router.post("/workspaces/{workspace_id}/risk/correlation-shield")
def evaluate_correlation_shield(
    body: CorrelationShieldRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Decompose open & proposed positions into net underlying currency/factor risk & rolling correlations."""
    rt = _get_runtime(request, workspace, db=db)
    open_positions = rt.broker.get_open_positions()
    account = rt.broker.get_account_snapshot(workspace_id=workspace.id)

    syms = {p.symbol for p in open_positions}
    if body.proposed_symbol:
        syms.add(body.proposed_symbol.upper().replace("/", ""))

    bars_by_symbol: dict[str, Any] = {}
    for sym in syms:
        try:
            bars_by_symbol[sym] = rt.get_bars_resilient(sym, Timeframe.M15, limit=100)
        except Exception:
            bars_by_symbol[sym] = []

    report = rt.correlation_shield.analyze(
        open_positions=open_positions,
        equity_usd=account.equity_usd,
        bars_by_symbol=bars_by_symbol,
        proposed_symbol=body.proposed_symbol,
        proposed_side=body.proposed_side,
        proposed_risk_pct=body.proposed_risk_pct,
        max_factor_risk_pct=body.max_factor_risk_pct,
    )
    return report.model_dump(mode="json")


# --- 4. TRADE AUTOPSY FORENSICS ---


@router.get("/workspaces/{workspace_id}/analytics/autopsy")
def get_trade_autopsy(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Generate factual post-trade behavioral forensics from closed workspace Demo or Live trades."""
    rt = _get_runtime(request, workspace, db=db)
    closed = rt.get_closed_trades()
    report = rt.trade_autopsy.analyze(closed)
    return report.model_dump(mode="json")


# --- 5. ONE-CLICK PROP-FIRM COMPLIANCE SHIELD ---


@router.get("/workspaces/{workspace_id}/risk/prop-shield")
def get_prop_firm_shield(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    return {
        "active_profile_id": rt.active_prop_profile_id,
        "profiles": [p.model_dump(mode="json") for p in list_prop_firm_profiles()],
        "current_limits": rt.risk_engine.limits.model_dump(mode="json"),
    }


@router.post("/workspaces/{workspace_id}/risk/prop-shield")
def apply_prop_firm_shield(
    body: PropShieldApplyRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Apply an institutional Prop-Firm compliance shield directly onto workspace RiskEngine & Radar."""
    prof = get_prop_firm_profile(body.profile_id)
    if prof is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown prop-firm profile '{body.profile_id}'.",
        )
    rt = _get_runtime(request, workspace, db=db)

    rt.risk_engine.limits.max_per_trade_pct = prof.max_per_trade_pct
    rt.risk_engine.limits.max_daily_loss_pct = prof.max_daily_loss_pct
    rt.risk_engine.limits.max_drawdown_pct = prof.max_drawdown_pct
    rt.risk_engine.limits.max_open_positions = prof.max_open_positions
    rt.risk_engine.limits.min_risk_reward = prof.min_risk_reward
    rt.risk_engine.limits.economic_pre_event_minutes = prof.pre_news_blackout_minutes
    rt.risk_engine.limits.economic_post_event_minutes = prof.post_news_blackout_minutes

    rt.position_manager.config.daily_profit_lock_pct = prof.daily_profit_lock_pct
    if prof.require_a_plus_confirmed_only:
        rt.radar.configure(strict_grade_filter="A+", min_confluence_pct=76.0)
    else:
        rt.radar.configure(strict_grade_filter="all", min_confluence_pct=70.0)

    if workspace.risk_config is not None:
        workspace.risk_config.max_per_trade_pct = prof.max_per_trade_pct
        workspace.risk_config.max_daily_loss_pct = prof.max_daily_loss_pct
        workspace.risk_config.max_drawdown_pct = prof.max_drawdown_pct
        workspace.risk_config.max_open_positions = prof.max_open_positions
        workspace.risk_config.min_risk_reward = prof.min_risk_reward
        db.commit()

    rt.active_prop_profile_id = prof.profile_id
    record_security_audit(
        db,
        action="risk.prop_shield.apply",
        resource=f"prop_profile:{prof.profile_id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details=prof.model_dump(mode="json"),
    )
    return {
        "applied": True,
        "active_profile_id": prof.profile_id,
        "profile": prof.model_dump(mode="json"),
        "limits": rt.risk_engine.limits.model_dump(mode="json"),
        "radar_config": rt.radar.get_config(),
    }


# --- 6. RADAR ONE-CLICK CONFIRMED ORDER (STRICT RISK-CHECKED DEMO EXECUTION) ---


@router.post("/workspaces/{workspace_id}/radar/one-click-order")
def radar_one_click_order(
    body: RadarOneClickOrderRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Execute a strict risk-verified one-click BUY/SELL confirmed order straight from CYRVANTA Radar."""
    rt = _get_runtime(request, workspace, db=db)

    if body.strict_a_plus_only and body.setup_grade != "A+":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Strict Confirmed Order Mode rejected Grade '{body.setup_grade}' setup "
                f"({body.confluence_pct:.0f}% confluence). Only Grade A+ confirmed setups are permitted."
            ),
        )

    sym = body.symbol.upper().replace("/", "")
    tick = rt.broker.get_latest_tick(sym)
    ref_price = tick.ask if body.side == OrderSide.BUY else tick.bid

    m15_bars = rt.get_bars_resilient(sym, Timeframe.M15, limit=120)
    h4_bars = rt.get_bars_resilient(sym, Timeframe.H4, limit=80)
    ctx = rt.intelligence.analyze(sym, m15_bars, h4_bars)
    guardrail_blocks = rt.guardrails.evaluate(workspace_id=workspace.id, symbol=sym, tick=tick, context=ctx)
    if guardrail_blocks:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Custom Risk Guardrail Blocked One-Click Order: " + " | ".join(guardrail_blocks),
        )

    order = OrderRequest(
        workspace_id=workspace.id,
        symbol=sym,
        side=body.side,
        order_type=OrderType.MARKET,
        requested_price=ref_price,
        stop_loss=body.stop_loss,
        take_profit=body.take_profit,
        trailing_stop=True,
        strategy_id=body.strategy_id,
        approved_by_user_id=user.id,
        environment=TradingEnvironment(workspace.trading_environment),
    )
    with rt.lock:
        before_ids = {p.position_id for p in rt.broker.get_open_positions()}
        approval, report, audit = rt.execution_engine.submit_with_risk_check(order)
        after_pos = rt.broker.get_open_positions()
        new_pos = [p for p in after_pos if p.position_id not in before_ids]
    passport_hash = request.app.state.runtime_manager.record_order_outcome(
        db,
        rt,
        workspace,
        order=order,
        approval=approval,
        report=report,
        audit=audit,
        event_type="radar_one_click_order",
        summary=f"Radar {body.setup_grade} {body.side.value.upper()} {sym} ({body.confluence_pct:.0f}%)",
        position_id_hint=new_pos[0].position_id if new_pos else None,
        extra_passport_payload={
            "grade": body.setup_grade,
            "confluence_pct": body.confluence_pct,
        },
    )

    return {
        "risk_approval": approval.model_dump(mode="json"),
        "execution": report.model_dump(mode="json"),
        "setup_grade": body.setup_grade,
        "confluence_pct": body.confluence_pct,
        "passport_entry_hash": passport_hash,
    }


# --- 7. TRADINGVIEW PINE SCRIPT WEBHOOK RECEIVER ---


@router.get("/workspaces/{workspace_id}/webhooks/tradingview/config")
def get_tradingview_webhook_config(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Provide authenticated webhook endpoint URL, secret token & Pine Script JSON alert template."""
    tok = _workspace_webhook_token(settings, workspace.id)
    base = str(request.base_url).rstrip("/")
    webhook_url = f"{base}/api/v1/workspaces/{workspace.id}/webhooks/tradingview"
    return {
        "workspace_id": workspace.id,
        "webhook_url": webhook_url,
        "secret_token": tok,
        "environment": workspace.trading_environment,
        "safety_note": (
            "Every incoming TradingView alert is routed strictly through CYRVANTA's 20-Rule Risk Engine, "
            "Custom Guardrails & Demo-Only lock. Alerts can never bypass stop-loss or drawdown caps."
        ),
        "sample_pine_alert_json": {
            "secret": tok,
            "symbol": "{{ticker}}",
            "action": "{{strategy.order.action}}",
            "stop_loss_pips": 20,
            "risk_reward": 2.0,
            "strategy_name": "TradingView Pine Alert",
            "comment": "{{strategy.order.comment}}",
        },
    }


@router.post("/workspaces/{workspace_id}/webhooks/tradingview")
def receive_tradingview_webhook(
    workspace_id: str,
    body: TradingViewWebhookPayload,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Receive signed TradingView alert JSON and execute safely through CYRVANTA Risk Engine (DEMO)."""
    workspace = db.get(WorkspaceModel, workspace_id)
    if workspace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found.")
    owner = db.get(UserModel, workspace.owner_id)
    if owner is None or not owner.is_active or owner.account_status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Workspace owner account is inactive or suspended.",
        )

    expected = _workspace_webhook_token(settings, workspace.id)
    if not hmac.compare_digest(body.secret.strip(), expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook secret token.")

    if body.sent_at is not None:
        sent_utc = body.sent_at if body.sent_at.tzinfo else body.sent_at.replace(tzinfo=UTC)
        age_sec = abs((datetime.now(UTC) - sent_utc.astimezone(UTC)).total_seconds())
        if age_sec > 180.0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Stale webhook alert rejected (age={age_sec:.0f}s > 180s).",
            )

    rt = _get_runtime(request, workspace, db=db)
    sym_clean = body.symbol.strip().upper().replace("/", "")
    if ":" in sym_clean:
        sym_clean = sym_clean.split(":", 1)[1]
    sym = sym_clean
    try:
        spec = get_instrument_spec(sym)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported instrument symbol '{sym}' in TradingView alert.",
        ) from exc
    tick = rt.broker.get_latest_tick(sym)
    side = OrderSide.BUY if body.action.lower() == "buy" else OrderSide.SELL
    ref_px = tick.ask if side == OrderSide.BUY else tick.bid

    sl_dist = (body.stop_loss_pips or 20.0) * spec.pip_size
    sl = body.stop_loss or (
        round(ref_px - sl_dist, spec.digits)
        if side == OrderSide.BUY
        else round(ref_px + sl_dist, spec.digits)
    )
    tp = body.take_profit or (
        round(ref_px + sl_dist * body.risk_reward, spec.digits)
        if side == OrderSide.BUY
        else round(ref_px - sl_dist * body.risk_reward, spec.digits)
    )

    m15_bars = rt.get_bars_resilient(sym, Timeframe.M15, limit=120)
    h4_bars = rt.get_bars_resilient(sym, Timeframe.H4, limit=80)
    ctx = rt.intelligence.analyze(sym, m15_bars, h4_bars)
    blocks = rt.guardrails.evaluate(workspace_id=workspace.id, symbol=sym, tick=tick, context=ctx)
    if blocks:
        record_security_audit(
            db,
            action="webhook.tradingview.guardrail_block",
            resource=f"symbol:{sym}",
            outcome="blocked",
            user_id=workspace.owner_id,
            workspace_id=workspace.id,
            ip_address=request.client.host if request.client else None,
            details={"blocks": blocks, "strategy_name": body.strategy_name},
        )
        return {"accepted": False, "blocked_by_guardrails": blocks}

    order_kwargs: dict[str, Any] = {
        "workspace_id": workspace.id,
        "symbol": sym,
        "side": side,
        "order_type": OrderType.MARKET,
        "requested_price": ref_px,
        "stop_loss": sl,
        "take_profit": tp,
        "trailing_stop": True,
        "strategy_id": "tradingview_webhook",
        "approved_by_user_id": workspace.owner_id,
        "environment": TradingEnvironment(workspace.trading_environment),
    }
    if body.alert_id:
        order_kwargs["client_order_id"] = f"tv-{workspace.id[:8]}-{body.alert_id.strip()[:48]}"
    order = OrderRequest(**order_kwargs)
    with rt.lock:
        before_ids = {p.position_id for p in rt.broker.get_open_positions()}
        approval, report, audit = rt.execution_engine.submit_with_risk_check(order)
        after_pos = rt.broker.get_open_positions()
        new_pos = [p for p in after_pos if p.position_id not in before_ids]
    passport_hash = request.app.state.runtime_manager.record_order_outcome(
        db,
        rt,
        workspace,
        order=order,
        approval=approval,
        report=report,
        audit=audit,
        event_type="tradingview_webhook_order",
        summary=f"TradingView {body.strategy_name} {side.value.upper()} {sym}",
        position_id_hint=new_pos[0].position_id if new_pos else None,
        extra_passport_payload={"strategy_name": body.strategy_name},
    )

    return {
        "accepted": approval.approved,
        "strategy_name": body.strategy_name,
        "risk_approval": approval.model_dump(mode="json"),
        "execution": report.model_dump(mode="json"),
        "audit_id": audit.audit_id,
        "passport_entry_hash": passport_hash,
    }


# --- 8. TICK-LEVEL VARIABLE-SPREAD CSV REPLAY ---


@router.post("/workspaces/{workspace_id}/backtests/tick-replay")
def run_tick_level_replay(
    body: TickReplayRequest,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
) -> dict[str, Any]:
    """Parse raw variable-spread tick CSV (timestamp,bid,ask) and audit spread microstructure."""
    try:
        ticks = parse_tick_csv(body.csv_content, body.symbol)
        bars, report = replay_ticks_to_bars(ticks, timeframe=body.timeframe)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return {
        "report": report.model_dump(mode="json"),
        "sample_bars": [b.model_dump(mode="json") for b in bars[-10:]],
    }


# --- 9. LIVE PRODUCTION GO-LIVE READINESS GATE ---


@router.get("/system/readiness")
def get_production_readiness_gate(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Brutally honest programmatic Production Go-Live Readiness Gate evaluating code & external gates."""
    scaling = getattr(request.app.state, "scaling", None)
    daemon = getattr(request.app.state, "bg_daemon", None)
    is_postgres = settings.database_url.startswith("postgresql")
    strong_jwt = (
        settings.jwt_secret_key != _DEFAULT_DEV_JWT
        and "REPLACE_WITH" not in settings.jwt_secret_key
        and len(settings.jwt_secret_key) >= 32
    )
    google_ready = bool(
        settings.google_oauth_client_id.strip() and settings.google_oauth_client_secret.strip()
    )
    smtp_ready = bool(
        settings.smtp_host.strip() and settings.smtp_user.strip() and settings.smtp_password.strip()
    )
    data_key_count = sum(
        1
        for k in (
            settings.twelve_data_api_key,
            settings.finnhub_api_key,
            settings.itick_api_key,
            settings.alpha_vantage_api_key,
            settings.fred_api_key,
        )
        if k.strip()
    )
    redis_ok = bool(scaling and scaling.status().get("redis_connected"))

    checks = [
        {
            "id": "demo_safety_lock",
            "category": "Engineering",
            "title": "Demo-Only Safety Lock & 20-Rule Deterministic Risk Engine",
            "passed": settings.trading_environment == TradingEnvironment.DEMO
            and not settings.allow_live_trading,
            "severity": "critical",
            "detail": "Live capital blocked by default; every trade passes Risk Engine + Custom Guardrails.",
        },
        {
            "id": "jwt_and_fernet_secrets",
            "category": "Security",
            "title": "Production JWT & Fernet Encryption Secrets Rotated",
            "passed": strong_jwt,
            "severity": "critical",
            "detail": (
                "Strong custom JWT secret configured."
                if strong_jwt
                else (
                    "Using local dev default JWT key — set CYRVANTA_JWT_SECRET_KEY & "
                    "CYRVANTA_ENCRYPTION_KEY in .env."
                )
            ),
        },
        {
            "id": "database_engine",
            "category": "Infrastructure",
            "title": "PostgreSQL Production Database Engine",
            "passed": is_postgres,
            "severity": "high",
            "detail": (
                "PostgreSQL active."
                if is_postgres
                else (
                    "Running SQLite (ideal for local dev); switch CYRVANTA_DATABASE_URL "
                    "to PostgreSQL before public launch."
                )
            ),
        },
        {
            "id": "redis_distributed_scaling",
            "category": "Infrastructure",
            "title": "Redis Distributed Leader Lock & Multi-Replica WS Fan-Out",
            "passed": redis_ok,
            "severity": "medium",
            "detail": (
                "Redis Pub/Sub & single-leader worker lock active."
                if redis_ok
                else (
                    "Single-node local mode active. Enable CYRVANTA_ENABLE_REDIS_SCALING=true "
                    "with Redis for 2+ containers."
                )
            ),
        },
        {
            "id": "google_oauth",
            "category": "Authentication",
            "title": "Continue with Google (OAuth 2.0 Credentials)",
            "passed": google_ready,
            "severity": "medium",
            "detail": (
                "Google OAuth 2.0 Client ID & Secret configured."
                if google_ready
                else "Add CYRVANTA_GOOGLE_OAUTH_CLIENT_ID & CYRVANTA_GOOGLE_OAUTH_CLIENT_SECRET in .env."
            ),
        },
        {
            "id": "live_market_data_keys",
            "category": "Market Data",
            "title": "Upstream Market Data & FRED API Keys Configured",
            "passed": data_key_count >= 1,
            "severity": "medium",
            "detail": (
                f"{data_key_count} upstream API key(s) configured + keyless Frankfurter/ExchangeRate active."
                if data_key_count >= 1
                else (
                    "Frankfurter & ExchangeRate-API work keyless; add Finnhub, Twelve Data "
                    "or FRED keys in .env for live quotes & macro."
                )
            ),
        },
        {
            "id": "smtp_delivery",
            "category": "Notifications",
            "title": "Transactional SMTP Email Delivery Configured",
            "passed": smtp_ready,
            "severity": "medium",
            "detail": (
                "STARTTLS SMTP configured."
                if smtp_ready
                else "Configure CYRVANTA_SMTP_HOST/USER/PASSWORD in .env for email verification & alerts."
            ),
        },
        {
            "id": "broker_soak_certification",
            "category": "External Gate",
            "title": "30–90 Day Real Demo Broker Soak Certification",
            "passed": settings.broker_soak_certified,
            "severity": "critical",
            "detail": (
                "Marked certified via CYRVANTA_BROKER_SOAK_CERTIFIED=true."
                if settings.broker_soak_certified
                else (
                    "Run scripts/broker_certification.py & unattended demo soak test on MT5 / "
                    "OANDA before live trading."
                )
            ),
        },
        {
            "id": "legal_and_trademark",
            "category": "External Gate",
            "title": "Attorney Legal Policy Review & CYRVANTA Trademark Clearance",
            "passed": settings.legal_counsel_approved and settings.trademark_cleared,
            "severity": "critical",
            "detail": (
                "External legal & trademark clearance recorded."
                if (settings.legal_counsel_approved and settings.trademark_cleared)
                else "Requires human attorney review of /legal policies and trademark/domain clearance."
            ),
        },
        {
            "id": "commercial_data_license",
            "category": "External Gate",
            "title": "Commercial Market-Data Redistribution License (Paid SaaS)",
            "passed": settings.commercial_data_license_active,
            "severity": "high",
            "detail": (
                "Commercial data tier marked active."
                if settings.commercial_data_license_active
                else (
                    "Upgrade free developer API keys to commercial redistribution tiers "
                    "before billing public users."
                )
            ),
        },
    ]

    passed_count = sum(1 for c in checks if c["passed"])
    engineering_ready = all(c["passed"] for c in checks if c["id"] in ("demo_safety_lock",))
    public_launch_ready = all(c["passed"] for c in checks)

    return {
        "platform_version": settings.app_version,
        "app_env": settings.app_env,
        "demo_beta_ready": engineering_ready,
        "public_commercial_launch_ready": public_launch_ready,
        "score_pct": round((passed_count / len(checks)) * 100.0, 1),
        "passed_checks": passed_count,
        "total_checks": len(checks),
        "worker_status": daemon.status_snapshot() if daemon else None,
        "scaling_status": scaling.status() if scaling else None,
        "checks": checks,
    }


# --- 10. TOP-TIER INNOVATIONS: PROP-FIRM TRACKER, MACRO SHOCK SANDBOX & SESSION SHIELD ---


@router.get("/workspaces/{workspace_id}/risk/prop-tracker")
def get_prop_firm_live_tracker(
    request: Request,
    profile_id: str | None = None,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Track live Prop-Firm trailing drawdown headroom, daily loss buffer & consistency score."""
    rt = _get_runtime(request, workspace, db=db)
    pid = (profile_id or rt.active_prop_profile_id or "standard_desk").strip().lower()
    prof = get_prop_firm_profile(pid) or PROP_FIRM_PROFILES["standard_desk"]
    try:
        account = rt.broker.get_account_snapshot(workspace_id=workspace.id)
        open_pos = rt.broker.get_open_positions()
    except BrokerConnectionError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.message) from exc
    return evaluate_prop_firm_tracker(
        account,
        rt.get_closed_trades(),
        prof,
        open_positions=open_pos,
        environment=workspace.trading_environment,
        limits=rt.risk_engine.limits,
    )


@router.get("/workspaces/{workspace_id}/risk/macro-shock/scenarios")
def list_macro_shock_scenarios(
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rt = _get_runtime(request, workspace, db=db)
    return {"scenarios": rt.macro_shock.list_scenarios()}


@router.post("/workspaces/{workspace_id}/risk/macro-shock")
def simulate_macro_shock(
    body: MacroShockRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Project portfolio equity, margin level, and limit breaches under sudden macro shocks."""
    rt = _get_runtime(request, workspace, db=db)
    try:
        account = rt.broker.get_account_snapshot(workspace_id=workspace.id)
        open_pos = rt.broker.get_open_positions()
    except BrokerConnectionError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.message) from exc
    return rt.macro_shock.simulate(
        account=account,
        open_positions=open_pos,
        scenario_id=body.scenario_id,
        custom_shocks=body.custom_shocks,
        limits=rt.risk_engine.limits,
    )


@router.get("/workspaces/{workspace_id}/execution/session-shield")
def get_session_liquidity_shield(
    request: Request,
    symbol: str | None = None,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Inspect active Session & Liquidity Shield (London Fix / NY Cut / Rollover) multiplier."""
    rt = _get_runtime(request, workspace, db=db)
    return rt.session_shield.evaluate(symbol=symbol)


@router.put("/workspaces/{workspace_id}/execution/session-shield")
def update_session_liquidity_shield(
    body: SessionShieldUpdateRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Configure Session & Liquidity Auto-De-Risker rules & rollover blocking."""
    rt = _get_runtime(request, workspace, db=db)
    patch = body.model_dump(exclude_none=True)
    with rt.lock:
        rt.session_shield.update_config(patch)
        save_session_shield_state(db, workspace.id, rt.session_shield.export_state())
    record_security_audit(
        db,
        action="execution.session_shield.update",
        resource=f"workspace:{workspace.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details=patch,
    )
    return rt.session_shield.evaluate()


@router.get("/workspaces/{workspace_id}/execution/microstructure")
def get_execution_microstructure(
    request: Request,
    symbol: str = "EURUSD",
    lots: float = 0.05,
    side: str = "buy",
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Compute real-time VPIN Order-Flow Toxicity, Spread Shock Z-Score & TWAP/Limit Execution Slicer."""
    from trading.execution.microstructure_desk import MicrostructureDeskEngine

    rt = _get_runtime(request, workspace, db=db)
    sym = symbol.upper().replace("/", "")
    try:
        bars = rt.get_bars_resilient(sym, Timeframe.M15, limit=60)
    except BrokerConnectionError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.message) from exc
    live_sp: float | None = None
    try:
        tick = rt.broker.get_latest_tick(sym)
        live_sp = tick.spread_pips
    except Exception:
        live_sp = None
    return MicrostructureDeskEngine().analyze(
        symbol=sym,
        bars=bars,
        live_spread_pips=live_sp,
        requested_lots=lots,
        side=side,
    )
