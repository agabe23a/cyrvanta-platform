"""SQLAlchemy 2.0 ORM models for CYRVANTA multi-tenant SaaS, IAM, policies, and trading persistence."""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database.session import Base
from shared.utilities.time_utils import utc_now


def _uuid_str() -> str:
    return str(uuid4())


class UserModel(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="demo_trader", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    account_status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    country_code: Mapped[str] = mapped_column(String(8), default="US", nullable=False)
    declared_age: Mapped[int] = mapped_column(Integer, default=21, nullable=False)
    kyc_status: Mapped[str] = mapped_column(String(32), default="not_required_demo", nullable=False)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    mfa_secret_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    workspaces: Mapped[list[WorkspaceModel]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )
    sessions: Mapped[list[UserSessionModel]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    consents: Mapped[list[UserConsentModel]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class UserSessionModel(Base):
    """Server-tracked JWT sessions supporting logout, expiry, and device revocation."""

    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    device_label: Mapped[str] = mapped_column(String(160), default="Web Client", nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    user: Mapped[UserModel] = relationship(back_populates="sessions")


class AuthActionTokenModel(Base):
    """Hashed single-use timed tokens for email verification and password reset."""

    __tablename__ = "auth_action_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    purpose: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class UserConsentModel(Base):
    """Immutable legal agreement consent version tracking."""

    __tablename__ = "user_consents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    policy_type: Mapped[str] = mapped_column(String(64), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    user: Mapped[UserModel] = relationship(back_populates="consents")


class WorkspaceModel(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    autonomy_mode: Mapped[str] = mapped_column(String(32), default="assisted", nullable=False)
    trading_environment: Mapped[str] = mapped_column(String(16), default="demo", nullable=False)
    operating_mode: Mapped[str] = mapped_column(String(32), default="paper_demo", nullable=False)
    subscription_tier: Mapped[str] = mapped_column(String(32), default="explorer", nullable=False)
    subscription_status: Mapped[str] = mapped_column(String(32), default="trialing", nullable=False)
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    owner: Mapped[UserModel] = relationship(back_populates="workspaces")
    broker_connections: Mapped[list[BrokerConnectionModel]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan"
    )
    risk_config: Mapped[RiskConfigModel | None] = relationship(
        back_populates="workspace", uselist=False, cascade="all, delete-orphan"
    )


class SubscriptionHistoryModel(Base):
    __tablename__ = "subscription_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    tier_id: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    details_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BrokerConnectionModel(Base):
    __tablename__ = "broker_connections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    broker_type: Mapped[str] = mapped_column(String(32), nullable=False)
    account_label: Mapped[str] = mapped_column(String(120), nullable=False)
    server_name: Mapped[str] = mapped_column(String(120), default="demo-server", nullable=False)
    environment: Mapped[str] = mapped_column(String(16), default="demo", nullable=False)
    encrypted_credentials: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    workspace: Mapped[WorkspaceModel] = relationship(back_populates="broker_connections")


class RiskConfigModel(Base):
    __tablename__ = "risk_configs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    max_per_trade_pct: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    max_daily_loss_pct: Mapped[float] = mapped_column(Float, default=3.0, nullable=False)
    max_weekly_loss_pct: Mapped[float] = mapped_column(Float, default=6.0, nullable=False)
    max_drawdown_pct: Mapped[float] = mapped_column(Float, default=10.0, nullable=False)
    max_exposure_pct: Mapped[float] = mapped_column(Float, default=30.0, nullable=False)
    max_single_instrument_exposure_pct: Mapped[float] = mapped_column(Float, default=15.0, nullable=False)
    max_currency_concentration_pct: Mapped[float] = mapped_column(Float, default=25.0, nullable=False)
    max_strategy_exposure_pct: Mapped[float] = mapped_column(Float, default=25.0, nullable=False)
    max_correlation_threshold: Mapped[float] = mapped_column(Float, default=0.80, nullable=False)
    leverage: Mapped[float] = mapped_column(Float, default=30.0, nullable=False)
    max_open_positions: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    max_position_lots: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    min_risk_reward: Mapped[float] = mapped_column(Float, default=1.5, nullable=False)
    max_spread_pips: Mapped[float] = mapped_column(Float, default=3.0, nullable=False)
    max_data_age_seconds: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    account_currency: Mapped[str] = mapped_column(String(8), default="USD", nullable=False)
    account_lot_mode: Mapped[str] = mapped_column(String(16), default="standard", nullable=False)
    adaptive_micro_sizing: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    duplicate_cooldown_seconds: Mapped[int] = mapped_column(Integer, default=300, nullable=False)
    drawdown_throttle_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    drawdown_throttle_trigger_pct: Mapped[float] = mapped_column(Float, default=2.0, nullable=False)
    drawdown_throttle_min_scale_pct: Mapped[float] = mapped_column(Float, default=40.0, nullable=False)
    max_total_open_risk_pct: Mapped[float] = mapped_column(Float, default=4.0, nullable=False)
    max_consecutive_losses: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    loss_streak_pause_minutes: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    economic_blackout_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    economic_pre_event_minutes: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    economic_post_event_minutes: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    max_spread_to_sl_ratio: Mapped[float] = mapped_column(Float, default=0.45, nullable=False)
    rollover_guard_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    market_hours_guard_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    volatility_scaling_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    enforce_margin_sufficiency: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    max_slippage_warning_pips: Mapped[float] = mapped_column(Float, default=2.0, nullable=False)
    emergency_stop_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    emergency_stop_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    new_trades_disabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    workspace: Mapped[WorkspaceModel] = relationship(back_populates="risk_config")


class StrategyConfigModel(Base):
    __tablename__ = "strategy_configs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    strategy_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    symbol: Mapped[str] = mapped_column(String(16), default="EURUSD", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    parameters_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class TradeOrderModel(Base):
    __tablename__ = "trade_orders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    client_order_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    broker_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    risk_approval_id: Mapped[str] = mapped_column(String(64), nullable=False)
    symbol: Mapped[str] = mapped_column(String(16), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    order_type: Mapped[str] = mapped_column(String(16), default="market", nullable=False)
    requested_lots: Mapped[float] = mapped_column(Float, nullable=False)
    filled_lots: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    requested_price: Mapped[float] = mapped_column(Float, nullable=False)
    fill_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    take_profit: Mapped[float | None] = mapped_column(Float, nullable=True)
    slippage_pips: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    commission_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    strategy_id: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    desk_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    environment: Mapped[str] = mapped_column(String(16), default="demo", index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class TradeAuditLogModel(Base):
    __tablename__ = "trade_audit_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    client_order_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    strategy_id: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    accepted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    record_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BacktestRunModel(Base):
    __tablename__ = "backtest_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    strategy_id: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    symbol: Mapped[str] = mapped_column(String(16), nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    dataset_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    report_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class SecurityAuditLogModel(Base):
    __tablename__ = "security_audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    workspace_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    action: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    resource: Mapped[str] = mapped_column(String(128), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BotStateModel(Base):
    """Persists per-workspace Automation Bot & Live Position Management config across restarts."""

    __tablename__ = "bot_states"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    config_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class TradeProposalModel(Base):
    """Persists Assisted-mode pending/approved/rejected trade proposals across restarts."""

    __tablename__ = "trade_proposals"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    symbol: Mapped[str] = mapped_column(String(16), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(8), default="M15", nullable=False)
    strategy_id: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    entry_price: Mapped[float] = mapped_column(Float, nullable=False)
    stop_loss: Mapped[float] = mapped_column(Float, nullable=False)
    take_profit: Mapped[float] = mapped_column(Float, nullable=False)
    risk_reward_ratio: Mapped[float] = mapped_column(Float, default=1.5, nullable=False)
    signal_quality_score: Mapped[float] = mapped_column(Float, default=65.0, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True, nullable=False)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class PriceAlertModel(Base):
    """Persists workspace Price & Spread alerts across restarts."""

    __tablename__ = "price_alerts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    symbol: Mapped[str] = mapped_column(String(16), nullable=False)
    condition: Mapped[str] = mapped_column(String(24), nullable=False)
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    note: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    triggered: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    triggered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    triggered_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class CustomGuardrailModel(Base):
    """Persists plain-English compiled Custom Risk Guardrails across restarts."""

    __tablename__ = "custom_guardrails"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    raw_text: Mapped[str] = mapped_column(String(255), nullable=False)
    rule_json: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class NotificationChannelModel(Base):
    """Persists encrypted Telegram, Discord & SMTP notification channels."""

    __tablename__ = "notification_channels"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    channel_type: Mapped[str] = mapped_column(String(24), nullable=False)  # telegram | discord | email_smtp
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    encrypted_config: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class AuditHashChainModel(Base):
    """Persists append-only SHA-256/HMAC hash-chained Strategy Passport entries."""

    __tablename__ = "audit_hash_chain"
    __table_args__ = (
        UniqueConstraint("workspace_id", "seq", name="uq_audit_hash_chain_ws_seq"),
        Index("ix_audit_hash_chain_ws_created", "workspace_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    summary: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class SimulatedBrokerStateModel(Base):
    """Persists Simulated Demo Broker balance, open positions & closed trades across restarts."""

    __tablename__ = "simulated_broker_states"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    state_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class AdaptiveLearnerStateModel(Base):
    """Persists opt-in Adaptive Learner weights & benching state (environment-isolated JSON)."""

    __tablename__ = "adaptive_learner_states"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    state_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class SpecialistDeskStateModel(Base):
    """Persists per-desk P&L, streaks & auto-rest state (strictly isolated by Demo vs Live)."""

    __tablename__ = "specialist_desk_states"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    state_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class ShadowPlaybookStateModel(Base):
    """Persists Shadow Playbook counterfactual twins & MAE/MFE records (Demo/Live isolated)."""

    __tablename__ = "shadow_playbook_states"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    state_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class HybridCopilotStateModel(Base):
    """Persists Hybrid Copilot hygiene config & Prop-Shield Multi-Account Copier followers."""

    __tablename__ = "hybrid_copilot_states"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    state_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    session_shield_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class RiskWatermarkModel(Base):
    """Persists per-workspace/environment HWM, daily & weekly PnL watermarks across restarts."""

    __tablename__ = "risk_watermarks"
    __table_args__ = (UniqueConstraint("workspace_id", "environment", name="uq_risk_watermarks_ws_env"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    environment: Mapped[str] = mapped_column(String(16), default="demo", nullable=False)
    trading_day_utc: Mapped[str] = mapped_column(String(16), nullable=False)
    week_key_utc: Mapped[str] = mapped_column(String(16), nullable=False)
    start_of_day_equity_usd: Mapped[float] = mapped_column(Float, nullable=False)
    high_water_mark_equity_usd: Mapped[float] = mapped_column(Float, nullable=False)
    weekly_start_equity_usd: Mapped[float] = mapped_column(Float, nullable=False)
    daily_realized_pnl_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    weekly_realized_pnl_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class ScalpBurstStateModel(Base):
    """Persists active & historical A+ 4-Leg Scalp Bursts for Immediate-Cut safety across restarts."""

    __tablename__ = "scalp_burst_states"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    state_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
