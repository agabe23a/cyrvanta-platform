"""Database persistence bridge for WorkspaceRuntime (Bot, Proposals, Alerts, Guardrails & Chain)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.database.models import (
    AdaptiveLearnerStateModel,
    AuditHashChainModel,
    BotStateModel,
    CustomGuardrailModel,
    HybridCopilotStateModel,
    PriceAlertModel,
    RiskWatermarkModel,
    ScalpBurstStateModel,
    ShadowPlaybookStateModel,
    SimulatedBrokerStateModel,
    SpecialistDeskStateModel,
    TradeAuditLogModel,
    TradeProposalModel,
)
from shared.constants.markets import OrderSide
from shared.models.trading import AccountSnapshot, ClosedTrade
from shared.utilities.logging import get_logger
from shared.utilities.time_utils import ensure_utc, utc_now
from trading.analytics.passport import HashChainEntry, VerifiedPassportLedger
from trading.execution.bot_runner import BotAutomationConfig, PendingTradeProposal
from trading.market_data.alerts import AlertCondition, PriceAlert
from trading.risk_engine.custom_guardrails import CustomGuardrailRule

logger = get_logger(__name__)


def save_bot_config(db: Session, workspace_id: str, config: BotAutomationConfig) -> None:
    row = db.scalar(select(BotStateModel).where(BotStateModel.workspace_id == workspace_id))
    payload = config.model_dump_json()
    if row is None:
        db.add(BotStateModel(workspace_id=workspace_id, config_json=payload))
    else:
        row.config_json = payload
    db.commit()


def load_bot_config(db: Session, workspace_id: str) -> BotAutomationConfig | None:
    row = db.scalar(select(BotStateModel).where(BotStateModel.workspace_id == workspace_id))
    if row is None:
        return None
    return BotAutomationConfig(**json.loads(row.config_json))


def upsert_proposal(db: Session, prop: PendingTradeProposal) -> None:
    row = db.get(TradeProposalModel, prop.proposal_id)
    if row is None:
        db.add(
            TradeProposalModel(
                id=prop.proposal_id,
                workspace_id=prop.workspace_id,
                symbol=prop.symbol,
                side=prop.side.value,
                timeframe=prop.timeframe,
                strategy_id=prop.strategy_id,
                strategy_version=prop.strategy_version,
                entry_price=prop.entry_price,
                stop_loss=prop.stop_loss,
                take_profit=prop.take_profit,
                risk_reward_ratio=prop.risk_reward_ratio,
                signal_quality_score=prop.signal_quality_score,
                rationale=prop.rationale,
                status=prop.status,
                resolution_note=prop.resolution_note,
                created_at=prop.created_at,
            )
        )
    else:
        row.status = prop.status
        row.resolution_note = prop.resolution_note
    db.commit()


def load_proposals(db: Session, workspace_id: str) -> list[PendingTradeProposal]:
    rows = db.scalars(select(TradeProposalModel).where(TradeProposalModel.workspace_id == workspace_id)).all()
    return [
        PendingTradeProposal(
            proposal_id=r.id,
            workspace_id=r.workspace_id,
            symbol=r.symbol,
            side=OrderSide(r.side),
            timeframe=r.timeframe,
            strategy_id=r.strategy_id,
            strategy_version=r.strategy_version,
            entry_price=r.entry_price,
            stop_loss=r.stop_loss,
            take_profit=r.take_profit,
            risk_reward_ratio=r.risk_reward_ratio,
            signal_quality_score=r.signal_quality_score,
            rationale=r.rationale,
            status=r.status,
            resolution_note=r.resolution_note,
            created_at=ensure_utc(r.created_at),
        )
        for r in rows
    ]


def upsert_price_alert(db: Session, alert: PriceAlert) -> None:
    row = db.get(PriceAlertModel, alert.alert_id)
    if row is None:
        db.add(
            PriceAlertModel(
                id=alert.alert_id,
                workspace_id=alert.workspace_id,
                symbol=alert.symbol,
                condition=alert.condition.value,
                threshold=alert.threshold,
                note=alert.note,
                active=alert.active,
                triggered=alert.triggered,
                triggered_at=alert.triggered_at,
                triggered_value=alert.triggered_value,
                created_at=alert.created_at,
            )
        )
    else:
        row.active = alert.active
        row.triggered = alert.triggered
        row.triggered_at = alert.triggered_at
        row.triggered_value = alert.triggered_value
    db.commit()


def delete_price_alert_row(
    db: Session, alert_id: str, *, workspace_id: str | None = None
) -> bool:
    row = db.get(PriceAlertModel, alert_id)
    if row is None:
        return False
    if workspace_id is not None and row.workspace_id != workspace_id:
        return False
    db.delete(row)
    db.commit()
    return True


def load_price_alerts(db: Session, workspace_id: str) -> list[PriceAlert]:
    rows = db.scalars(select(PriceAlertModel).where(PriceAlertModel.workspace_id == workspace_id)).all()
    return [
        PriceAlert(
            alert_id=r.id,
            workspace_id=r.workspace_id,
            symbol=r.symbol,
            condition=AlertCondition(r.condition),
            threshold=r.threshold,
            note=r.note,
            active=r.active,
            triggered=r.triggered,
            triggered_at=ensure_utc(r.triggered_at) if r.triggered_at else None,
            triggered_value=r.triggered_value,
            created_at=ensure_utc(r.created_at),
        )
        for r in rows
    ]


def save_guardrail_row(db: Session, rule: CustomGuardrailRule) -> None:
    row = db.get(CustomGuardrailModel, rule.rule_id)
    if row is None:
        db.add(
            CustomGuardrailModel(
                id=rule.rule_id,
                workspace_id=rule.workspace_id,
                raw_text=rule.raw_text,
                rule_json=rule.model_dump_json(),
                enabled=rule.enabled,
                created_at=rule.created_at,
            )
        )
    else:
        row.rule_json = rule.model_dump_json()
        row.enabled = rule.enabled
    db.commit()


def delete_guardrail_row(
    db: Session, rule_id: str, *, workspace_id: str | None = None
) -> bool:
    row = db.get(CustomGuardrailModel, rule_id)
    if row is None:
        return False
    if workspace_id is not None and row.workspace_id != workspace_id:
        return False
    db.delete(row)
    db.commit()
    return True


def load_guardrail_rows(db: Session, workspace_id: str) -> list[CustomGuardrailRule]:
    rows = db.scalars(
        select(CustomGuardrailModel).where(CustomGuardrailModel.workspace_id == workspace_id)
    ).all()
    return [CustomGuardrailRule(**json.loads(r.rule_json)) for r in rows]


def append_hash_chain_row(db: Session, entry: HashChainEntry) -> None:
    db.add(
        AuditHashChainModel(
            workspace_id=entry.workspace_id,
            seq=entry.seq,
            event_type=entry.event_type,
            payload_hash=entry.payload_hash,
            prev_hash=entry.prev_hash,
            entry_hash=entry.entry_hash,
            summary=entry.summary[:255],
            created_at=entry.timestamp,
        )
    )
    db.commit()


def hydrate_passport_ledger(db: Session, workspace_id: str, ledger: VerifiedPassportLedger) -> None:
    rows = db.scalars(
        select(AuditHashChainModel)
        .where(AuditHashChainModel.workspace_id == workspace_id)
        .order_by(AuditHashChainModel.seq.asc())
    ).all()
    if not rows:
        return
    ledger._entries = [
        HashChainEntry(
            seq=r.seq,
            timestamp=ensure_utc(r.created_at),
            workspace_id=r.workspace_id,
            event_type=r.event_type,
            payload_hash=r.payload_hash,
            prev_hash=r.prev_hash,
            entry_hash=r.entry_hash,
            summary=r.summary,
        )
        for r in rows
    ]


def save_simulated_broker_state(db: Session, workspace_id: str, state: dict[str, Any]) -> None:
    """Persist Simulated Demo Broker balance, open positions & closed trades across restarts."""
    row = db.scalar(
        select(SimulatedBrokerStateModel).where(SimulatedBrokerStateModel.workspace_id == workspace_id)
    )
    payload = json.dumps(state, default=str)
    if row is None:
        db.add(SimulatedBrokerStateModel(workspace_id=workspace_id, state_json=payload))
    else:
        row.state_json = payload
    db.commit()


def load_simulated_broker_state(db: Session, workspace_id: str) -> dict[str, Any] | None:
    row = db.scalar(
        select(SimulatedBrokerStateModel).where(SimulatedBrokerStateModel.workspace_id == workspace_id)
    )
    if row is None or not row.state_json:
        return None
    try:
        return dict(json.loads(row.state_json))
    except Exception:
        return None


def save_adaptive_learner_state(db: Session, workspace_id: str, state: dict[str, Any]) -> None:
    row = db.scalar(
        select(AdaptiveLearnerStateModel).where(AdaptiveLearnerStateModel.workspace_id == workspace_id)
    )
    payload = json.dumps(state, default=str)
    if row is None:
        db.add(AdaptiveLearnerStateModel(workspace_id=workspace_id, state_json=payload))
    else:
        row.state_json = payload
    db.commit()


def load_adaptive_learner_state(db: Session, workspace_id: str) -> dict[str, Any] | None:
    row = db.scalar(
        select(AdaptiveLearnerStateModel).where(AdaptiveLearnerStateModel.workspace_id == workspace_id)
    )
    if row is None or not row.state_json:
        return None
    try:
        return dict(json.loads(row.state_json))
    except Exception:
        return None


def save_specialist_desks_state(db: Session, workspace_id: str, state: dict[str, Any]) -> None:
    row = db.scalar(
        select(SpecialistDeskStateModel).where(SpecialistDeskStateModel.workspace_id == workspace_id)
    )
    payload = json.dumps(state, default=str)
    if row is None:
        db.add(SpecialistDeskStateModel(workspace_id=workspace_id, state_json=payload))
    else:
        row.state_json = payload
    db.commit()


def load_specialist_desks_state(db: Session, workspace_id: str) -> dict[str, Any] | None:
    row = db.scalar(
        select(SpecialistDeskStateModel).where(SpecialistDeskStateModel.workspace_id == workspace_id)
    )
    if row is None or not row.state_json:
        return None
    try:
        return dict(json.loads(row.state_json))
    except Exception:
        return None


def save_shadow_playbook_state(db: Session, workspace_id: str, state: dict[str, Any]) -> None:
    row = db.scalar(
        select(ShadowPlaybookStateModel).where(ShadowPlaybookStateModel.workspace_id == workspace_id)
    )
    payload = json.dumps(state, default=str)
    if row is None:
        db.add(ShadowPlaybookStateModel(workspace_id=workspace_id, state_json=payload))
    else:
        row.state_json = payload
    db.commit()


def load_shadow_playbook_state(db: Session, workspace_id: str) -> dict[str, Any] | None:
    row = db.scalar(
        select(ShadowPlaybookStateModel).where(ShadowPlaybookStateModel.workspace_id == workspace_id)
    )
    if row is None or not row.state_json:
        return None
    try:
        return dict(json.loads(row.state_json))
    except Exception:
        return None


def save_hybrid_copilot_state(db: Session, workspace_id: str, state: dict[str, Any]) -> None:
    row = db.scalar(
        select(HybridCopilotStateModel).where(HybridCopilotStateModel.workspace_id == workspace_id)
    )
    payload = json.dumps(state, default=str)
    if row is None:
        db.add(HybridCopilotStateModel(workspace_id=workspace_id, state_json=payload))
    else:
        row.state_json = payload
    db.commit()


def load_hybrid_copilot_state(db: Session, workspace_id: str) -> dict[str, Any] | None:
    row = db.scalar(
        select(HybridCopilotStateModel).where(HybridCopilotStateModel.workspace_id == workspace_id)
    )
    if row is None or not row.state_json:
        return None
    try:
        return dict(json.loads(row.state_json))
    except Exception:
        return None


def save_session_shield_state(db: Session, workspace_id: str, state: dict[str, Any]) -> None:
    row = db.scalar(
        select(HybridCopilotStateModel).where(HybridCopilotStateModel.workspace_id == workspace_id)
    )
    payload = json.dumps(state, default=str)
    if row is None:
        db.add(HybridCopilotStateModel(workspace_id=workspace_id, session_shield_json=payload))
    else:
        row.session_shield_json = payload
    db.commit()


def load_session_shield_state(db: Session, workspace_id: str) -> dict[str, Any] | None:
    row = db.scalar(
        select(HybridCopilotStateModel).where(HybridCopilotStateModel.workspace_id == workspace_id)
    )
    if row is None or not getattr(row, "session_shield_json", None):
        return None
    try:
        return dict(json.loads(row.session_shield_json))
    except Exception:
        return None


def save_scalp_burst_state(db: Session, workspace_id: str, state: dict[str, Any]) -> None:
    row = db.scalar(select(ScalpBurstStateModel).where(ScalpBurstStateModel.workspace_id == workspace_id))
    payload = json.dumps(state, default=str)
    if row is None:
        db.add(ScalpBurstStateModel(workspace_id=workspace_id, state_json=payload))
    else:
        row.state_json = payload
    db.commit()


def load_scalp_burst_state(db: Session, workspace_id: str) -> dict[str, Any] | None:
    row = db.scalar(select(ScalpBurstStateModel).where(ScalpBurstStateModel.workspace_id == workspace_id))
    if row is None or not row.state_json:
        return None
    try:
        return dict(json.loads(row.state_json))
    except Exception:
        return None


def save_live_closed_trade(db: Session, workspace_id: str, trade: ClosedTrade) -> None:
    """Persist closed trade telemetry idempotently across external broker polls."""
    raw_key = (
        f"{trade.client_order_id}:{trade.symbol}:"
        f"{int(trade.closed_at.timestamp())}:{round(trade.exit_price, 6)}"
    )
    fingerprint = hashlib.sha256(raw_key.encode()).hexdigest()[:20]
    marker_id = f"live_closed:{fingerprint}"
    existing = db.scalar(
        select(TradeAuditLogModel).where(
            TradeAuditLogModel.workspace_id == workspace_id,
            TradeAuditLogModel.client_order_id == marker_id,
        )
    )
    if existing is None:
        db.add(
            TradeAuditLogModel(
                workspace_id=workspace_id,
                client_order_id=marker_id,
                strategy_id="live_closed_trade",
                strategy_version=trade.strategy_version,
                accepted=True,
                record_json=trade.model_dump_json(),
                created_at=trade.closed_at,
            )
        )
        db.commit()


def load_live_closed_trades(db: Session, workspace_id: str) -> list[ClosedTrade]:
    rows = db.scalars(
        select(TradeAuditLogModel)
        .where(
            TradeAuditLogModel.workspace_id == workspace_id,
            TradeAuditLogModel.strategy_id == "live_closed_trade",
        )
        .order_by(TradeAuditLogModel.created_at.asc())
    ).all()
    out: list[ClosedTrade] = []
    for r in rows:
        try:
            out.append(ClosedTrade(**json.loads(r.record_json)))
        except Exception as exc:
            logger.debug("Skipping unreadable live closed trade record %s: %s", r.id, exc)
    return out


def sync_risk_watermark(
    db: Session,
    workspace_id: str,
    account: AccountSnapshot,
) -> AccountSnapshot:
    """Persist and enrich HWM, daily & weekly equity watermarks across restarts."""
    now = utc_now()
    day_str = now.strftime("%Y-%m-%d")
    iso = now.isocalendar()
    week_str = f"{iso.year}-W{iso.week:02d}"
    env_key = account.environment.value
    row = db.scalar(
        select(RiskWatermarkModel).where(
            RiskWatermarkModel.workspace_id == workspace_id,
            RiskWatermarkModel.environment == env_key,
        )
    )
    eq = max(0.01, float(account.equity_usd))
    hwm_cand = max(eq, float(account.high_water_mark_equity_usd))
    sod_cand = max(0.01, float(account.start_of_day_equity_usd or eq))
    if row is None:
        row = RiskWatermarkModel(
            workspace_id=workspace_id,
            environment=env_key,
            trading_day_utc=day_str,
            week_key_utc=week_str,
            start_of_day_equity_usd=round(sod_cand, 2),
            high_water_mark_equity_usd=round(hwm_cand, 2),
            weekly_start_equity_usd=round(sod_cand, 2),
            daily_realized_pnl_usd=round(float(account.daily_realized_pnl_usd), 2),
            weekly_realized_pnl_usd=round(float(account.weekly_realized_pnl_usd), 2),
        )
        db.add(row)
        db.commit()
        return account

    changed = False
    if row.trading_day_utc != day_str:
        row.trading_day_utc = day_str
        row.start_of_day_equity_usd = round(eq, 2)
        row.daily_realized_pnl_usd = round(float(account.daily_realized_pnl_usd), 2)
        changed = True
    elif abs(float(account.daily_realized_pnl_usd)) > abs(float(row.daily_realized_pnl_usd)):
        row.daily_realized_pnl_usd = round(float(account.daily_realized_pnl_usd), 2)
        changed = True

    if row.week_key_utc != week_str:
        row.week_key_utc = week_str
        row.weekly_start_equity_usd = round(eq, 2)
        row.weekly_realized_pnl_usd = round(float(account.weekly_realized_pnl_usd), 2)
        changed = True
    elif abs(float(account.weekly_realized_pnl_usd)) > abs(float(row.weekly_realized_pnl_usd)):
        row.weekly_realized_pnl_usd = round(float(account.weekly_realized_pnl_usd), 2)
        changed = True

    if hwm_cand > row.high_water_mark_equity_usd + 1e-6:
        row.high_water_mark_equity_usd = round(hwm_cand, 2)
        changed = True

    if changed:
        db.commit()

    return account.model_copy(
        update={
            "high_water_mark_equity_usd": max(
                float(account.high_water_mark_equity_usd), float(row.high_water_mark_equity_usd), eq
            ),
            "start_of_day_equity_usd": float(row.start_of_day_equity_usd),
            "daily_realized_pnl_usd": float(row.daily_realized_pnl_usd),
            "weekly_realized_pnl_usd": float(row.weekly_realized_pnl_usd),
        }
    )


def record_risk_watermark_close(
    db: Session,
    workspace_id: str,
    environment: str,
    net_pnl_usd: float,
    equity_usd: float,
) -> None:
    """Update persistent daily/weekly PnL & HWM watermarks when any trade closes."""
    now = utc_now()
    day_str = now.strftime("%Y-%m-%d")
    iso = now.isocalendar()
    week_str = f"{iso.year}-W{iso.week:02d}"
    row = db.scalar(
        select(RiskWatermarkModel).where(
            RiskWatermarkModel.workspace_id == workspace_id,
            RiskWatermarkModel.environment == environment,
        )
    )
    eq = max(0.01, float(equity_usd))
    if row is None:
        row = RiskWatermarkModel(
            workspace_id=workspace_id,
            environment=environment,
            trading_day_utc=day_str,
            week_key_utc=week_str,
            start_of_day_equity_usd=round(max(0.01, eq - net_pnl_usd), 2),
            high_water_mark_equity_usd=round(eq, 2),
            weekly_start_equity_usd=round(max(0.01, eq - net_pnl_usd), 2),
            daily_realized_pnl_usd=round(net_pnl_usd, 2),
            weekly_realized_pnl_usd=round(net_pnl_usd, 2),
        )
        db.add(row)
    else:
        if row.trading_day_utc != day_str:
            row.trading_day_utc = day_str
            row.start_of_day_equity_usd = round(max(0.01, eq - net_pnl_usd), 2)
            row.daily_realized_pnl_usd = round(net_pnl_usd, 2)
        else:
            row.daily_realized_pnl_usd = round(float(row.daily_realized_pnl_usd) + net_pnl_usd, 2)
        if row.week_key_utc != week_str:
            row.week_key_utc = week_str
            row.weekly_start_equity_usd = round(max(0.01, eq - net_pnl_usd), 2)
            row.weekly_realized_pnl_usd = round(net_pnl_usd, 2)
        else:
            row.weekly_realized_pnl_usd = round(float(row.weekly_realized_pnl_usd) + net_pnl_usd, 2)
        if eq > row.high_water_mark_equity_usd:
            row.high_water_mark_equity_usd = round(eq, 2)
    db.commit()


def persistence_summary(db: Session, workspace_id: str) -> dict[str, Any]:
    return {
        "bot_state_persisted": db.scalar(
            select(BotStateModel.id).where(BotStateModel.workspace_id == workspace_id).limit(1)
        )
        is not None,
        "demo_broker_state_persisted": db.scalar(
            select(SimulatedBrokerStateModel.id)
            .where(SimulatedBrokerStateModel.workspace_id == workspace_id)
            .limit(1)
        )
        is not None,
        "persisted_proposals": int(
            db.scalar(
                select(func.count(TradeProposalModel.id)).where(
                    TradeProposalModel.workspace_id == workspace_id
                )
            )
            or 0
        ),
        "persisted_alerts": int(
            db.scalar(
                select(func.count(PriceAlertModel.id)).where(PriceAlertModel.workspace_id == workspace_id)
            )
            or 0
        ),
        "persisted_guardrails": int(
            db.scalar(
                select(func.count(CustomGuardrailModel.id)).where(
                    CustomGuardrailModel.workspace_id == workspace_id
                )
            )
            or 0
        ),
    }
