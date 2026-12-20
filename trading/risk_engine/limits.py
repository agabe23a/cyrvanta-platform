"""Deterministic risk limit configuration, adaptive $10+ lot modes, and kill-switch state."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from shared.constants.markets import AccountLotMode, AutonomyMode


class RiskLimits(BaseModel):
    """Account-level risk boundaries enforced deterministically by RiskEngine."""

    max_per_trade_pct: float = Field(default=1.0, gt=0.0, le=5.0)
    max_daily_loss_pct: float = Field(default=3.0, gt=0.0, le=15.0)
    max_weekly_loss_pct: float = Field(default=6.0, gt=0.0, le=25.0)
    max_drawdown_pct: float = Field(default=10.0, gt=0.0, le=30.0)
    max_exposure_pct: float = Field(default=30.0, gt=0.0, le=100.0)
    max_single_instrument_exposure_pct: float = Field(default=15.0, gt=0.0, le=50.0)
    max_currency_concentration_pct: float = Field(default=25.0, gt=0.0, le=100.0)
    max_strategy_exposure_pct: float = Field(default=25.0, gt=0.0, le=100.0)
    max_correlation_threshold: float = Field(default=0.80, ge=0.30, le=1.0)
    max_open_positions: int = Field(default=3, ge=1, le=20)
    max_position_lots: float = Field(default=1.0, gt=0.0, le=10.0)
    min_risk_reward: float = Field(default=1.5, ge=1.0, le=10.0)
    max_spread_pips: float = Field(default=3.0, gt=0.0, le=100.0)
    max_data_age_seconds: int = Field(default=60, ge=5, le=600)
    duplicate_cooldown_seconds: int = Field(default=300, ge=0, le=86400)
    leverage: float = Field(default=30.0, gt=1.0, le=500.0)
    # Adaptive micro-capital support (allows safe percentage risk down to $10 equity)
    account_lot_mode: AccountLotMode = AccountLotMode.STANDARD
    adaptive_micro_sizing: bool = True
    account_currency: str = Field(default="USD", min_length=3, max_length=3)
    # Enhanced Risk Guardrails & Automatic Drawdown Throttle (Additive)
    drawdown_throttle_enabled: bool = True
    drawdown_throttle_trigger_pct: float = Field(default=2.0, gt=0.2, le=10.0)
    drawdown_throttle_min_scale_pct: float = Field(default=40.0, ge=20.0, le=100.0)
    max_total_open_risk_pct: float = Field(default=4.0, gt=0.5, le=20.0)
    max_consecutive_losses: int = Field(default=3, ge=2, le=15)
    loss_streak_pause_minutes: int = Field(default=60, ge=0, le=1440)
    # Economic calendar blackout gates
    economic_blackout_enabled: bool = True
    economic_pre_event_minutes: int = Field(default=15, ge=0, le=120)
    economic_post_event_minutes: int = Field(default=15, ge=0, le=120)
    # Execution microstructure, rollover, volatility scaling & market-hours guardrails
    max_spread_to_sl_ratio: float = Field(default=0.45, ge=0.05, le=1.0)
    rollover_guard_enabled: bool = False
    market_hours_guard_enabled: bool = False
    volatility_scaling_enabled: bool = False
    volatility_target_atr_ratio: float = Field(default=1.5, gt=0.5, le=5.0)
    enforce_margin_sufficiency: bool = True
    max_slippage_warning_pips: float = Field(default=2.0, gt=0.1, le=20.0)
    allow_live_trading: bool = False

    @model_validator(mode="after")
    def validate_hierarchy(self) -> RiskLimits:
        if self.max_single_instrument_exposure_pct > self.max_exposure_pct:
            raise ValueError("max_single_instrument_exposure_pct cannot exceed max_exposure_pct")
        return self


class KillSwitchState(BaseModel):
    """Safety halt and autonomy state for a trading workspace."""

    emergency_stop_active: bool = False
    emergency_stop_reason: str | None = None
    emergency_stop_triggered_at: datetime | None = None
    emergency_stop_triggered_by: str | None = None
    new_trades_disabled: bool = False
    autonomy_mode: AutonomyMode = AutonomyMode.ASSISTED
    authorized_autonomous_strategies: set[str] = Field(default_factory=set)
    halted_symbols: set[str] = Field(default_factory=set)
    halted_strategies: set[str] = Field(default_factory=set)
    halted_desks: set[str] = Field(default_factory=set)
