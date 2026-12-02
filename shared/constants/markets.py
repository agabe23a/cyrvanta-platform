"""Market constants, enumerations, and instrument specifications for CYRVANTA."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class AssetClass(StrEnum):
    FOREX = "forex"
    COMMODITIES = "commodities"
    INDICES = "indices"
    DIGITAL_ASSETS = "digital_assets"


class TradingEnvironment(StrEnum):
    DEMO = "demo"
    LIVE = "live"


class AutonomyMode(StrEnum):
    MANUAL = "manual"
    ASSISTED = "assisted"
    AUTONOMOUS = "autonomous"


class Timeframe(StrEnum):
    M1 = "M1"
    M5 = "M5"
    M15 = "M15"
    M30 = "M30"
    H1 = "H1"
    H4 = "H4"
    D1 = "D1"

    @property
    def minutes(self) -> int:
        return {
            Timeframe.M1: 1,
            Timeframe.M5: 5,
            Timeframe.M15: 15,
            Timeframe.M30: 30,
            Timeframe.H1: 60,
            Timeframe.H4: 240,
            Timeframe.D1: 1440,
        }[self]


class OrderSide(StrEnum):
    BUY = "buy"
    SELL = "sell"


class OrderType(StrEnum):
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"


class OrderStatus(StrEnum):
    CREATED = "created"
    PENDING_APPROVAL = "pending_approval"
    RISK_APPROVED = "risk_approved"
    RISK_REJECTED = "risk_rejected"
    SUBMITTED = "submitted"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CLOSED = "closed"
    CANCELLED = "cancelled"
    REJECTED_BY_BROKER = "rejected_by_broker"
    FAILED = "failed"


class MarketRegime(StrEnum):
    TRENDING_BULLISH = "trending_bullish"
    TRENDING_BEARISH = "trending_bearish"
    RANGING = "ranging"
    HIGH_VOLATILITY = "high_volatility"
    INSUFFICIENT_DATA = "insufficient_data"


class RiskStatus(StrEnum):
    SAFE = "safe"
    ELEVATED = "elevated"
    BREACHED = "breached"
    HALTED = "halted"


class UserRole(StrEnum):
    USER = "user"
    TRADER = "trader"
    ADMIN = "admin"


@dataclass(frozen=True)
class InstrumentSpec:
    """Normalized specification for a tradable financial instrument."""

    symbol: str
    asset_class: AssetClass
    base_currency: str
    quote_currency: str
    pip_size: float
    digits: int
    contract_size: float
    min_lot: float
    max_lot: float
    lot_step: float
    default_max_spread_pips: float
    enabled_in_milestone_1: bool = False

    def pip_value_per_standard_lot(self, reference_price: float) -> float:
        """Compute USD value of 1 pip for 1.0 standard lot.

        For XXX/USD pairs (e.g., EURUSD), 1 pip = contract_size * pip_size = $10.00.
        For USD/XXX pairs (e.g., USDJPY), 1 pip = (contract_size * pip_size) / price.
        """
        if reference_price <= 0:
            raise ValueError("reference_price must be positive")
        if self.quote_currency == "USD":
            return self.contract_size * self.pip_size
        if self.base_currency == "USD":
            return (self.contract_size * self.pip_size) / reference_price
        # Cross pair approximation fallback until quote->USD conversion is added in Phase 7
        return self.contract_size * self.pip_size


INSTRUMENT_REGISTRY: dict[str, InstrumentSpec] = {
    "EURUSD": InstrumentSpec(
        symbol="EURUSD",
        asset_class=AssetClass.FOREX,
        base_currency="EUR",
        quote_currency="USD",
        pip_size=0.0001,
        digits=5,
        contract_size=100_000.0,
        min_lot=0.01,
        max_lot=50.0,
        lot_step=0.01,
        default_max_spread_pips=3.0,
        enabled_in_milestone_1=True,
    ),
    "GBPUSD": InstrumentSpec(
        symbol="GBPUSD",
        asset_class=AssetClass.FOREX,
        base_currency="GBP",
        quote_currency="USD",
        pip_size=0.0001,
        digits=5,
        contract_size=100_000.0,
        min_lot=0.01,
        max_lot=50.0,
        lot_step=0.01,
        default_max_spread_pips=3.5,
        enabled_in_milestone_1=False,
    ),
    "XAUUSD": InstrumentSpec(
        symbol="XAUUSD",
        asset_class=AssetClass.COMMODITIES,
        base_currency="XAU",
        quote_currency="USD",
        pip_size=0.1,
        digits=2,
        contract_size=100.0,
        min_lot=0.01,
        max_lot=20.0,
        lot_step=0.01,
        default_max_spread_pips=5.0,
        enabled_in_milestone_1=False,
    ),
    "US500": InstrumentSpec(
        symbol="US500",
        asset_class=AssetClass.INDICES,
        base_currency="US500",
        quote_currency="USD",
        pip_size=1.0,
        digits=2,
        contract_size=1.0,
        min_lot=0.1,
        max_lot=100.0,
        lot_step=0.1,
        default_max_spread_pips=3.0,
        enabled_in_milestone_1=False,
    ),
}


def get_instrument_spec(symbol: str) -> InstrumentSpec:
    normalized = symbol.upper().replace("/", "")
    if normalized not in INSTRUMENT_REGISTRY:
        raise KeyError(f"Unsupported instrument symbol: {symbol}")
    return INSTRUMENT_REGISTRY[normalized]
