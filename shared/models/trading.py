"""Core domain models shared across trading, risk, execution, backtesting, and API layers."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from shared.constants.markets import (
    AutonomyMode,
    MarketRegime,
    OrderSide,
    OrderStatus,
    OrderType,
    RiskStatus,
    Timeframe,
    TradingEnvironment,
)
from shared.utilities.time_utils import ensure_utc, utc_now


class OHLCVBar(BaseModel):
    """Normalized OHLCV candlestick bar."""

    model_config = ConfigDict(frozen=True)

    symbol: str
    timeframe: Timeframe
    timestamp: datetime  # Bar close timestamp in UTC
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    volume: float = Field(ge=0, default=0.0)
    spread_pips: float = Field(ge=0, default=1.0)

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, v: str) -> str:
        return v.upper().replace("/", "")

    @field_validator("timestamp")
    @classmethod
    def normalize_timestamp(cls, v: datetime) -> datetime:
        return ensure_utc(v)

    @model_validator(mode="after")
    def validate_ohlc_bounds(self) -> OHLCVBar:
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("high must be >= open, close, and low")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("low must be <= open, close, and high")
        return self


class Tick(BaseModel):
    """Normalized real-time or simulated market quote."""

    model_config = ConfigDict(frozen=True)

    symbol: str
    timestamp: datetime
    bid: float = Field(gt=0)
    ask: float = Field(gt=0)
    pip_size: float = Field(gt=0, default=0.0001)

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, v: str) -> str:
        return v.upper().replace("/", "")

    @field_validator("timestamp")
    @classmethod
    def normalize_timestamp(cls, v: datetime) -> datetime:
        return ensure_utc(v)

    @model_validator(mode="after")
    def validate_bid_ask(self) -> Tick:
        if self.ask < self.bid:
            raise ValueError("ask must be >= bid")
        return self

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2.0

    @property
    def spread_pips(self) -> float:
        return (self.ask - self.bid) / self.pip_size


class MarketContext(BaseModel):
    """Quantitative snapshot of detected market structure and regime."""

    model_config = ConfigDict(frozen=True)

    symbol: str
    timestamp: datetime
    regime: MarketRegime
    h4_bias: str  # "bullish" | "bearish" | "neutral"
    h4_ema_fast: float
    h4_ema_slow: float
    h4_adx: float
    m15_ema_fast: float
    m15_ema_slow: float
    m15_atr: float
    m15_rsi: float
    current_spread_pips: float
    volatility_regime: str = "normal"  # "low" | "normal" | "high"
    momentum_regime: str = "neutral"  # strong_bullish|bullish|neutral|bearish|strong_bearish
    liquidity_regime: str = "normal"  # "high" | "normal" | "thin" | "stressed"
    stress_score: float = 0.0  # 0.0 (calm) .. 1.0 (crisis/stress)
    atr_to_median_ratio: float = 1.0
    previous_regime: MarketRegime | None = None
    regime_changed: bool = False
    notes: str = ""


class AIInsight(BaseModel):
    """Advisory market intelligence summary — NEVER authorizes execution directly."""

    model_config = ConfigDict(frozen=True)

    insight_id: str = Field(default_factory=lambda: str(uuid4()))
    symbol: str
    timestamp: datetime = Field(default_factory=utc_now)
    headline: str
    summary: str
    regime: MarketRegime
    confidence: float = Field(ge=0.0, le=1.0)
    advisory_only: bool = True
    metrics: dict[str, Any] = Field(default_factory=dict)


class TradeSignal(BaseModel):
    """Immutable directional trading signal emitted by a versioned strategy."""

    model_config = ConfigDict(frozen=True)

    signal_id: str = Field(default_factory=lambda: str(uuid4()))
    strategy_id: str
    strategy_version: str
    symbol: str
    timeframe: Timeframe
    side: OrderSide
    timestamp: datetime
    entry_price: float = Field(gt=0)
    stop_loss: float = Field(gt=0)
    take_profit: float = Field(gt=0)
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str
    market_context: MarketContext
    strategy_parameters: dict[str, Any] = Field(default_factory=dict)

    @property
    def risk_distance(self) -> float:
        return abs(self.entry_price - self.stop_loss)

    @property
    def reward_distance(self) -> float:
        return abs(self.take_profit - self.entry_price)

    @property
    def risk_reward_ratio(self) -> float:
        if self.risk_distance <= 0:
            return 0.0
        return self.reward_distance / self.risk_distance


class OrderRequest(BaseModel):
    """Order intent submitted for independent Risk Engine validation."""

    client_order_id: str = Field(default_factory=lambda: f"cyr-{uuid4().hex[:16]}")
    workspace_id: str = "default"
    symbol: str
    side: OrderSide
    order_type: OrderType = OrderType.MARKET
    requested_price: float = Field(gt=0)
    stop_loss: float | None = Field(default=None, gt=0)
    take_profit: float | None = Field(default=None, gt=0)
    requested_lots: float | None = Field(default=None, gt=0)
    trailing_stop: bool = False
    strategy_id: str = "manual"
    strategy_version: str = "1.0.0"
    signal_id: str | None = None
    approved_by_user_id: str | None = None
    environment: TradingEnvironment = TradingEnvironment.DEMO
    timestamp: datetime = Field(default_factory=utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, v: str) -> str:
        return v.upper().replace("/", "")


class RiskRuleCheck(BaseModel):
    """Single deterministic rule evaluation result inside the Risk Engine."""

    model_config = ConfigDict(frozen=True)

    rule_code: str
    passed: bool
    message: str
    observed_value: Any = None
    threshold_value: Any = None


class RiskApproval(BaseModel):
    """Authoritative verdict emitted exclusively by RiskEngine.evaluate()."""

    model_config = ConfigDict(frozen=True)

    approval_id: str = Field(default_factory=lambda: str(uuid4()))
    client_order_id: str
    approved: bool
    approved_lots: float = Field(ge=0.0)
    estimated_risk_usd: float = Field(ge=0.0)
    estimated_risk_pct: float = Field(ge=0.0)
    projected_exposure_pct: float = Field(ge=0.0)
    stop_loss_pips: float = Field(ge=0.0)
    risk_reward_ratio: float = Field(ge=0.0)
    risk_status: RiskStatus
    autonomy_mode: AutonomyMode
    environment: TradingEnvironment
    rule_checks: list[RiskRuleCheck] = Field(default_factory=list)
    rejection_reasons: list[str] = Field(default_factory=list)
    evaluated_at: datetime = Field(default_factory=utc_now)
    issued_by: str = "cyrvanta.risk_engine"


class Position(BaseModel):
    """Open trading position tracked by portfolio and broker."""

    position_id: str
    client_order_id: str
    symbol: str
    side: OrderSide
    volume_lots: float = Field(gt=0)
    entry_price: float = Field(gt=0)
    current_price: float = Field(gt=0)
    stop_loss: float | None = None
    take_profit: float | None = None
    trailing_stop: bool = False
    opened_at: datetime
    strategy_id: str = "manual"
    strategy_version: str = "1.0.0"
    unrealized_pnl_usd: float = 0.0
    commission_usd: float = 0.0


class ExecutionReport(BaseModel):
    """Result of executing a Risk-Approved order through a broker adapter."""

    client_order_id: str
    broker_order_id: str | None = None
    position_id: str | None = None
    symbol: str
    side: OrderSide
    status: OrderStatus
    requested_lots: float
    filled_lots: float = 0.0
    requested_price: float
    fill_price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    slippage_pips: float = 0.0
    commission_usd: float = 0.0
    retry_count: int = 0
    error_message: str | None = None
    executed_at: datetime = Field(default_factory=utc_now)


class ClosedTrade(BaseModel):
    """Completed round-turn trade used for analytics, journal, and backtest reports."""

    trade_id: str = Field(default_factory=lambda: str(uuid4()))
    client_order_id: str
    symbol: str
    side: OrderSide
    strategy_id: str
    strategy_version: str
    volume_lots: float = Field(gt=0)
    entry_price: float = Field(gt=0)
    exit_price: float = Field(gt=0)
    stop_loss: float | None = None
    take_profit: float | None = None
    opened_at: datetime
    closed_at: datetime
    close_reason: str  # "stop_loss" | "take_profit" | "manual" | "emergency_stop" | "end_of_test"
    gross_pnl_usd: float
    spread_cost_usd: float = 0.0
    commission_usd: float = 0.0
    slippage_cost_usd: float = 0.0
    swap_cost_usd: float = 0.0
    net_pnl_usd: float
    slippage_pips: float = 0.0
    r_multiple: float = 0.0
    environment: str = "demo"
    execution_source: str = "simulated_demo"
    cost_basis: str = "estimated_model"  # "observed_broker" | "estimated_model"


class AccountSnapshot(BaseModel):
    """Point-in-time account valuation and risk utilization snapshot."""

    workspace_id: str = "default"
    environment: TradingEnvironment = TradingEnvironment.DEMO
    balance_usd: float
    equity_usd: float
    margin_used_usd: float = 0.0
    free_margin_usd: float = 0.0
    start_of_day_equity_usd: float
    high_water_mark_equity_usd: float
    daily_realized_pnl_usd: float = 0.0
    daily_unrealized_pnl_usd: float = 0.0
    weekly_realized_pnl_usd: float = 0.0
    start_of_week_equity_usd: float | None = None
    open_positions_count: int = 0
    total_exposure_usd: float = 0.0
    exposure_by_symbol_usd: dict[str, float] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=utc_now)

    @property
    def daily_pnl_usd(self) -> float:
        return self.daily_realized_pnl_usd + self.daily_unrealized_pnl_usd

    @property
    def daily_loss_pct(self) -> float:
        if self.start_of_day_equity_usd <= 0:
            return 0.0
        loss = max(0.0, -self.daily_pnl_usd)
        return (loss / self.start_of_day_equity_usd) * 100.0

    @property
    def weekly_loss_pct(self) -> float:
        base = (
            self.start_of_week_equity_usd
            if self.start_of_week_equity_usd is not None and self.start_of_week_equity_usd > 0
            else self.start_of_day_equity_usd
        )
        if base <= 0:
            return 0.0
        weekly_pnl = self.weekly_realized_pnl_usd + self.daily_unrealized_pnl_usd
        loss = max(0.0, -weekly_pnl)
        return (loss / base) * 100.0

    @property
    def drawdown_pct(self) -> float:
        if self.high_water_mark_equity_usd <= 0:
            return 0.0
        dd = max(0.0, self.high_water_mark_equity_usd - self.equity_usd)
        return (dd / self.high_water_mark_equity_usd) * 100.0

    @property
    def exposure_pct(self) -> float:
        if self.equity_usd <= 0:
            return 0.0
        return (self.total_exposure_usd / self.equity_usd) * 100.0


class ReconciliationDiscrepancy(BaseModel):
    """Detected mismatch between internal position ledger and broker state."""

    discrepancy_type: str  # "missing_at_broker" | "orphan_at_broker" | "volume_mismatch" | "side_mismatch"
    symbol: str
    position_id: str
    internal_value: Any = None
    broker_value: Any = None
    details: str


class ReconciliationReport(BaseModel):
    """Result of comparing internal positions, pending orders & account state against broker."""

    checked_at: datetime = Field(default_factory=utc_now)
    matched_count: int
    internal_count: int
    broker_count: int
    discrepancies: list[ReconciliationDiscrepancy] = Field(default_factory=list)
    account_discrepancies: list[str] = Field(default_factory=list)

    @property
    def is_clean(self) -> bool:
        return len(self.discrepancies) == 0 and len(self.account_discrepancies) == 0


class TradeAuditRecord(BaseModel):
    """Mandatory 7-point traceable audit record for every trade decision."""

    audit_id: str = Field(default_factory=lambda: str(uuid4()))
    workspace_id: str = "default"
    client_order_id: str
    created_at: datetime = Field(default_factory=utc_now)
    # 1. What generated the signal
    signal_summary: dict[str, Any]
    # 2. Which strategy was involved
    strategy_id: str
    strategy_version: str
    # 3. What market conditions were detected
    market_conditions: dict[str, Any]
    # 4. What risk calculation was applied
    risk_calculation: dict[str, Any]
    # 5. Why the order was accepted or rejected
    accepted: bool
    decision_reasons: list[str]
    # 6. What happened during execution
    execution_outcome: dict[str, Any] = Field(default_factory=dict)
    # 7. How the position was closed
    close_outcome: dict[str, Any] | None = None


class BacktestCostModel(BaseModel):
    """Realistic transaction cost specification for backtesting (Foundation 3)."""

    spread_pips: float = Field(default=1.2, ge=0.0)
    commission_per_lot_round_turn_usd: float = Field(default=7.0, ge=0.0)
    slippage_pips: float = Field(default=0.3, ge=0.0)
    use_bar_spread_when_available: bool = True
    enable_overnight_swap: bool = True
    swap_long_usd_per_lot_day: float | None = None  # Defaults to InstrumentSpec.swap_long
    swap_short_usd_per_lot_day: float | None = None  # Defaults to InstrumentSpec.swap_short
    wednesday_triple_swap: bool = True
    market_impact_bps_per_lot: float = Field(default=0.0, ge=0.0, le=50.0)
    currency_conversion_bps: float = Field(default=0.0, ge=0.0, le=100.0)
    volatility_slippage_multiplier: float = Field(default=0.0, ge=0.0, le=5.0)
    latency_adverse_pips: float = Field(default=0.0, ge=0.0, le=5.0)
    cost_basis: str = "estimated_model"  # "estimated_model" | "observed_broker"
