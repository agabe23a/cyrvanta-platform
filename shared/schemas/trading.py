"""Trading, risk, strategy, and analytics API request schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field

from shared.constants.markets import AutonomyMode, OrderSide, OrderType


class OrderSubmitRequest(BaseModel):
    symbol: str = Field(default="EURUSD", min_length=3, max_length=16)
    side: OrderSide
    order_type: OrderType = OrderType.MARKET
    stop_loss: float = Field(gt=0)
    take_profit: float = Field(gt=0)
    requested_lots: float | None = Field(default=None, gt=0, le=10.0)
    trailing_stop: bool = False
    client_order_id: str | None = Field(default=None, max_length=64)
    strategy_id: str = Field(default="manual", max_length=64)


class AutonomyModeUpdateRequest(BaseModel):
    autonomy_mode: AutonomyMode
    authorized_strategies: list[str] = Field(default_factory=list)


class EmergencyStopRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=255)
    flatten_positions: bool = True


class ResetHaltRequest(BaseModel):
    reenable_new_trades: bool = False
    acknowledgment: str = Field(min_length=3, max_length=255)


class DisableNewTradesRequest(BaseModel):
    disabled: bool
    reason: str = Field(default="Operator action", max_length=255)


class RiskLimitsUpdateRequest(BaseModel):
    max_per_trade_pct: float | None = Field(default=None, gt=0.0, le=5.0)
    max_daily_loss_pct: float | None = Field(default=None, gt=0.0, le=15.0)
    max_drawdown_pct: float | None = Field(default=None, gt=0.0, le=30.0)
    max_exposure_pct: float | None = Field(default=None, gt=0.0, le=100.0)
    max_single_instrument_exposure_pct: float | None = Field(default=None, gt=0.0, le=50.0)
    max_open_positions: int | None = Field(default=None, ge=1, le=20)
    max_position_lots: float | None = Field(default=None, gt=0.0, le=10.0)
    min_risk_reward: float | None = Field(default=None, ge=1.0, le=10.0)
    max_spread_pips: float | None = Field(default=None, gt=0.0, le=20.0)
    max_data_age_seconds: int | None = Field(default=None, ge=5, le=600)


class StrategyToggleRequest(BaseModel):
    enabled: bool


class BacktestRunRequest(BaseModel):
    strategy_id: str = "eurusd_trend_following"
    symbol: str = "EURUSD"
    num_bars: int = Field(default=2400, ge=600, le=10000)
    seed: int = Field(default=42, ge=0, le=999999)
    initial_capital_usd: float = Field(default=10_000.0, gt=100.0, le=10_000_000.0)
    spread_pips: float = Field(default=1.2, ge=0.0, le=10.0)
    commission_per_lot_usd: float = Field(default=7.0, ge=0.0, le=50.0)
    slippage_pips: float = Field(default=0.3, ge=0.0, le=5.0)
    split_ratio: float = Field(default=0.70, ge=0.50, le=0.85)
