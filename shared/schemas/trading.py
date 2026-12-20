"""Trading, risk, radar, analyst, competition, simulation & analytics API request schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from shared.constants.markets import AccountLotMode, AutonomyMode, OrderSide, OrderType, Timeframe


class OrderSubmitRequest(BaseModel):
    symbol: str = Field(default="EURUSD", min_length=3, max_length=16)
    side: OrderSide
    order_type: OrderType = OrderType.MARKET
    requested_price: float | None = Field(default=None, gt=0)
    stop_loss: float = Field(gt=0)
    take_profit: float = Field(gt=0)
    requested_lots: float | None = Field(default=None, gt=0, le=10.0)
    trailing_stop: bool = False
    client_order_id: str | None = Field(default=None, max_length=64)
    strategy_id: str = Field(default="manual", max_length=64)


class DemoCapitalUpdateRequest(BaseModel):
    balance_usd: float = Field(ge=10.0, le=10_000_000.0)
    account_lot_mode: AccountLotMode | None = None
    adaptive_micro_sizing: bool = True


class AutonomyModeUpdateRequest(BaseModel):
    autonomy_mode: AutonomyMode
    authorized_strategies: list[str] = Field(default_factory=list)


class EmergencyStopRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=255)
    # Safe default: never liquidate open positions automatically unless explicitly requested
    flatten_positions: bool = False
    scope: Literal["workspace", "symbol", "strategy", "desk"] = "workspace"
    scope_target: str | None = Field(default=None, max_length=64)


class ResetHaltRequest(BaseModel):
    reenable_new_trades: bool = False
    acknowledgment: str = Field(min_length=3, max_length=255)


class DisableNewTradesRequest(BaseModel):
    disabled: bool
    reason: str = Field(default="Operator action", max_length=255)


class RiskLimitsUpdateRequest(BaseModel):
    max_per_trade_pct: float | None = Field(default=None, gt=0.0, le=5.0)
    max_daily_loss_pct: float | None = Field(default=None, gt=0.0, le=15.0)
    max_weekly_loss_pct: float | None = Field(default=None, gt=0.0, le=25.0)
    max_drawdown_pct: float | None = Field(default=None, gt=0.0, le=30.0)
    max_exposure_pct: float | None = Field(default=None, gt=0.0, le=100.0)
    max_single_instrument_exposure_pct: float | None = Field(default=None, gt=0.0, le=50.0)
    max_currency_concentration_pct: float | None = Field(default=None, gt=0.0, le=100.0)
    max_strategy_exposure_pct: float | None = Field(default=None, gt=0.0, le=100.0)
    max_correlation_threshold: float | None = Field(default=None, ge=0.30, le=1.0)
    max_open_positions: int | None = Field(default=None, ge=1, le=20)
    max_position_lots: float | None = Field(default=None, gt=0.0, le=10.0)
    min_risk_reward: float | None = Field(default=None, ge=1.0, le=10.0)
    max_spread_pips: float | None = Field(default=None, gt=0.0, le=100.0)
    max_data_age_seconds: int | None = Field(default=None, ge=5, le=600)
    duplicate_cooldown_seconds: int | None = Field(default=None, ge=0, le=86400)
    account_lot_mode: AccountLotMode | None = None
    adaptive_micro_sizing: bool | None = None
    economic_blackout_enabled: bool | None = None
    economic_pre_event_minutes: int | None = Field(default=None, ge=0, le=120)
    economic_post_event_minutes: int | None = Field(default=None, ge=0, le=120)
    account_currency: str | None = Field(default=None, min_length=3, max_length=3)
    drawdown_throttle_enabled: bool | None = None
    drawdown_throttle_trigger_pct: float | None = Field(default=None, gt=0.2, le=10.0)
    drawdown_throttle_min_scale_pct: float | None = Field(default=None, ge=20.0, le=100.0)
    max_total_open_risk_pct: float | None = Field(default=None, gt=0.5, le=20.0)
    max_consecutive_losses: int | None = Field(default=None, ge=2, le=15)
    loss_streak_pause_minutes: int | None = Field(default=None, ge=0, le=1440)
    max_spread_to_sl_ratio: float | None = Field(default=None, ge=0.05, le=1.0)
    rollover_guard_enabled: bool | None = None
    market_hours_guard_enabled: bool | None = None
    volatility_scaling_enabled: bool | None = None
    enforce_margin_sufficiency: bool | None = None
    max_slippage_warning_pips: float | None = Field(default=None, gt=0.1, le=20.0)


class StrategyToggleRequest(BaseModel):
    enabled: bool


class BacktestRunRequest(BaseModel):
    strategy_id: str = "eurusd_trend_following"
    symbol: str = "EURUSD"
    num_bars: int = Field(default=2400, ge=600, le=10000)
    seed: int = Field(default=42, ge=0, le=999999)
    initial_capital_usd: float = Field(default=10_000.0, ge=10.0, le=10_000_000.0)
    spread_pips: float = Field(default=1.2, ge=0.0, le=20.0)
    commission_per_lot_usd: float = Field(default=7.0, ge=0.0, le=50.0)
    slippage_pips: float = Field(default=0.3, ge=0.0, le=5.0)
    split_ratio: float = Field(default=0.70, ge=0.50, le=0.85)
    data_source: Literal["auto", "broker_or_live", "synthetic_reference"] = "auto"


class ArenaRunRequest(BaseModel):
    symbol: str = "EURUSD"
    num_bars: int = Field(default=2400, ge=600, le=6000)
    seed: int = Field(default=42, ge=0, le=999999)
    initial_capital_usd: float = Field(default=10_000.0, ge=10.0, le=10_000_000.0)
    spread_pips: float = Field(default=1.2, ge=0.0, le=20.0)
    commission_per_lot_usd: float = Field(default=7.0, ge=0.0, le=50.0)
    slippage_pips: float = Field(default=0.3, ge=0.0, le=5.0)
    split_ratio: float = Field(default=0.70, ge=0.50, le=0.85)
    data_source: Literal["auto", "broker_or_live", "synthetic_reference"] = "auto"


class SimulationLabRequest(BaseModel):
    strategy_id: str = "eurusd_trend_following"
    symbol: str = "EURUSD"
    num_bars: int = Field(default=1800, ge=600, le=6000)
    seed: int = Field(default=42, ge=0, le=999999)
    initial_capital_usd: float = Field(default=10_000.0, ge=10.0, le=10_000_000.0)
    base_risk_pct: float = Field(default=1.0, gt=0.0, le=5.0)
    data_source: Literal["auto", "broker_or_live", "synthetic_reference"] = "auto"


class MacroShockRequest(BaseModel):
    scenario_id: str | None = "usd_surge"
    custom_shocks: dict[str, float] | None = None


class SessionShieldUpdateRequest(BaseModel):
    enabled: bool | None = None
    avoid_rollover_window: bool | None = None
    scale_london_fix: bool | None = None
    scale_ny_cut: bool | None = None
    sunday_open_cooldown_minutes: int | None = Field(default=None, ge=0, le=120)
    friday_late_cutoff_enabled: bool | None = None
    quiet_hour_scale: float | None = Field(default=None, ge=0.25, le=1.0)
    fix_window_scale: float | None = Field(default=None, ge=0.25, le=1.0)


class RadarConfigRequest(BaseModel):
    instrument_group: str | None = Field(
        default=None,
        pattern="^(all|all_global|forex|majors|minors|exotics|extended_fx|commodities|indices|crypto|watchlist)$",
    )
    watchlist_name: str | None = None
    timeframes: list[Timeframe] | None = None
    strategies: list[str] | None = None
    market_condition_filter: str | None = None
    scan_interval_seconds: int | None = Field(default=None, ge=5, le=300)
    min_confluence_pct: float | None = Field(default=None, ge=50.0, le=95.0)
    strict_grade_filter: str | None = Field(default=None, pattern="^(A\\+|A|all)$")


class WatchlistUpdateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=64)
    symbols: list[str] = Field(default_factory=list)


class InstrumentToggleRequest(BaseModel):
    enabled: bool


class AnalystQueryRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    symbol: str = Field(default="EURUSD", min_length=3, max_length=16)


class BlackoutConfigRequest(BaseModel):
    enabled: bool = True
    pre_event_minutes: int = Field(default=15, ge=0, le=120)
    post_event_minutes: int = Field(default=15, ge=0, le=120)


class PositionModifyRequest(BaseModel):
    stop_loss: float | None = Field(default=None, gt=0)
    take_profit: float | None = Field(default=None, gt=0)
    trailing_stop: bool | None = None


class BotConfigUpdateRequest(BaseModel):
    enabled: bool | None = None
    cycle_interval_seconds: int | None = Field(default=None, ge=15, le=3600)
    allowed_sessions: list[str] | None = None
    respect_session_filter: bool | None = None
    respect_economic_blackout: bool | None = None
    min_signal_quality: float | None = Field(default=None, ge=40.0, le=95.0)
    trading_style: str | None = Field(default=None, pattern="^(normal_trading|realistic_scalper)$")
    scalping_mode_enabled: bool | None = None
    strict_a_plus_only: bool | None = None
    max_trades_per_day: int | None = Field(default=None, ge=1, le=50)
    auto_scalp_burst_on_a_plus: bool | None = None
    magic_number: int | None = Field(default=None, ge=1, le=99999999)
    max_slippage_pips: float | None = Field(default=None, ge=0.1, le=15.0)
    position_management: dict[str, Any] | None = None


class TradingStylePresetRequest(BaseModel):
    style: str = Field(pattern="^(normal_trading|realistic_scalper)$")
    account_balance_hint_usd: float | None = Field(default=None, ge=10.0, le=10_000_000.0)


class ProposalRejectRequest(BaseModel):
    reason: str = Field(default="Rejected by trader", min_length=2, max_length=255)


class PositionCalculatorRequest(BaseModel):
    symbol: str = Field(default="EURUSD", min_length=3, max_length=16)
    equity_usd: float = Field(default=100.0, ge=10.0, le=10_000_000.0)
    risk_pct: float = Field(default=1.0, gt=0.0, le=5.0)
    stop_loss_pips: float = Field(default=20.0, gt=0.5, le=1000.0)
    take_profit_pips: float = Field(default=40.0, gt=0.5, le=3000.0)
    account_lot_mode: AccountLotMode = AccountLotMode.MINI
    adaptive_micro_sizing: bool = True
    leverage: float = Field(default=30.0, ge=1.0, le=500.0)


class PriceAlertCreateRequest(BaseModel):
    symbol: str = Field(default="EURUSD", min_length=3, max_length=16)
    condition: str = Field(pattern="^(price_above|price_below|spread_above)$")
    threshold: float = Field(gt=0)
    note: str = Field(default="", max_length=200)
