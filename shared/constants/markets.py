"""Market constants, enumerations, complete 43-pair Forex universe, and instrument specifications."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class AssetClass(StrEnum):
    FOREX = "forex"
    COMMODITIES = "commodities"
    INDICES = "indices"
    DIGITAL_ASSETS = "digital_assets"


class ForexCategory(StrEnum):
    MAJOR = "major"
    MINOR = "minor"
    EXOTIC = "exotic"
    NON_FOREX = "non_forex"


class AccountLotMode(StrEnum):
    """Account unit/lot scaling mode enabling safe trading from $10 to institutional capital."""

    STANDARD = "standard"  # 100,000 units/lot, min 0.01 (1,000 units)
    MINI = "mini"  # 10,000 units/lot, min 0.01 (100 units)
    MICRO = "micro"  # 1,000 units/lot, min 0.01 (10 units)
    CENT = "cent"  # 1,000 units/lot (cent account), min 0.01 (10 units)
    NANO = "nano"  # 100 units/lot, min 0.01 (1 unit)

    @property
    def min_standard_lot_equivalent(self) -> float:
        return {
            AccountLotMode.STANDARD: 0.01,
            AccountLotMode.MINI: 0.001,
            AccountLotMode.MICRO: 0.0001,
            AccountLotMode.CENT: 0.0001,
            AccountLotMode.NANO: 0.00001,
        }[self]

    @property
    def standard_lot_step_equivalent(self) -> float:
        return self.min_standard_lot_equivalent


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
    """7-tier RBAC hierarchy preserving v0.1.0 'user' and 'trader' aliases."""

    VISITOR = "visitor"
    REGISTERED_USER = "registered_user"
    DEMO_TRADER = "demo_trader"
    SUBSCRIBER = "subscriber"
    SUPPORT = "support"
    ADMIN = "admin"
    SUPER_ADMIN = "super_admin"
    # Backward-compatible v0.1.0 aliases
    USER = "user"
    TRADER = "trader"


TRADING_ROLES: frozenset[str] = frozenset(
    {
        UserRole.DEMO_TRADER.value,
        UserRole.SUBSCRIBER.value,
        UserRole.TRADER.value,
        UserRole.ADMIN.value,
        UserRole.SUPER_ADMIN.value,
    }
)

ADMIN_ROLES: frozenset[str] = frozenset(
    {
        UserRole.ADMIN.value,
        UserRole.SUPER_ADMIN.value,
    }
)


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
    forex_category: ForexCategory = ForexCategory.NON_FOREX
    tick_size: float = 0.00001
    swap_long: float = -2.5
    swap_short: float = -1.5
    sessions: tuple[str, ...] = ("Sydney", "Tokyo", "London", "New York")
    reference_price: float = 1.0

    def pip_value_per_standard_lot(
        self,
        reference_price: float,
        quote_to_usd_rate: float | None = None,
    ) -> float:
        """Compute USD value of 1 pip for 1.0 standard lot."""
        if reference_price <= 0:
            raise ValueError("reference_price must be positive")
        if self.quote_currency == "USD":
            return self.contract_size * self.pip_size
        if self.base_currency == "USD":
            return (self.contract_size * self.pip_size) / reference_price
        if quote_to_usd_rate is not None and quote_to_usd_rate > 0:
            return self.contract_size * self.pip_size * quote_to_usd_rate
        # Deterministic quote-currency approximation for non-USD crosses
        quote_usd_approx = _APPROX_QUOTE_TO_USD.get(self.quote_currency, 1.0)
        return self.contract_size * self.pip_size * quote_usd_approx


_APPROX_QUOTE_TO_USD: dict[str, float] = {
    "USD": 1.0,
    "EUR": 1.087,
    "GBP": 1.273,
    "JPY": 1.0 / 151.2,
    "CHF": 1.0 / 0.882,
    "CAD": 1.0 / 1.385,
    "AUD": 0.654,
    "NZD": 0.598,
    "TRY": 1.0 / 34.5,
    "ZAR": 1.0 / 18.1,
    "MXN": 1.0 / 20.2,
    "SGD": 1.0 / 1.34,
    "HKD": 1.0 / 7.78,
    "PLN": 1.0 / 4.02,
    "SEK": 1.0 / 10.85,
    "NOK": 1.0 / 11.05,
    "THB": 1.0 / 34.8,
    "CNH": 1.0 / 7.25,
    "DKK": 1.0 / 6.86,
}

SUPPORTED_ISO_CURRENCIES: frozenset[str] = frozenset(
    {
        "USD",
        "EUR",
        "GBP",
        "JPY",
        "CHF",
        "CAD",
        "AUD",
        "NZD",
        "TRY",
        "ZAR",
        "MXN",
        "SGD",
        "HKD",
        "PLN",
        "SEK",
        "NOK",
        "THB",
        "CNH",
        "DKK",
        "CZK",
        "HUF",
        "ILS",
    }
)


def _fx(
    symbol: str,
    category: ForexCategory,
    ref_price: float,
    max_spread: float,
    *,
    enabled_m1: bool = False,
) -> InstrumentSpec:
    base, quote = symbol[:3], symbol[3:]
    is_jpy = quote == "JPY"
    pip_size = 0.01 if is_jpy else 0.0001
    digits = 3 if is_jpy else 5
    tick_size = 0.001 if is_jpy else 0.00001
    return InstrumentSpec(
        symbol=symbol,
        asset_class=AssetClass.FOREX,
        base_currency=base,
        quote_currency=quote,
        pip_size=pip_size,
        digits=digits,
        contract_size=100_000.0,
        min_lot=0.01,
        max_lot=50.0,
        lot_step=0.01,
        default_max_spread_pips=max_spread,
        enabled_in_milestone_1=enabled_m1,
        forex_category=category,
        tick_size=tick_size,
        reference_price=ref_price,
    )


# Complete 43-pair Canonical Forex Universe
MAJOR_PAIRS: tuple[str, ...] = (
    "EURUSD",
    "GBPUSD",
    "USDJPY",
    "USDCHF",
    "USDCAD",
    "AUDUSD",
    "NZDUSD",
)

MINOR_PAIRS: tuple[str, ...] = (
    "EURGBP",
    "EURJPY",
    "EURCHF",
    "EURAUD",
    "EURCAD",
    "EURNZD",
    "GBPJPY",
    "GBPCHF",
    "GBPAUD",
    "GBPCAD",
    "GBPNZD",
    "AUDJPY",
    "AUDCAD",
    "AUDCHF",
    "AUDNZD",
    "NZDJPY",
    "NZDCAD",
    "NZDCHF",
    "CADJPY",
    "CADCHF",
    "CHFJPY",
)

EXOTIC_PAIRS: tuple[str, ...] = (
    "USDTRY",
    "USDZAR",
    "USDMXN",
    "USDSGD",
    "USDHKD",
    "USDPLN",
    "USDSEK",
    "USDNOK",
    "USDTHB",
    "EURTRY",
    "EURZAR",
    "EURPLN",
    "GBPZAR",
    "USDCNH",
    "USDDKK",
)

ALL_CANONICAL_FOREX_PAIRS: tuple[str, ...] = MAJOR_PAIRS + MINOR_PAIRS + EXOTIC_PAIRS

_FOREX_SPECS: list[InstrumentSpec] = [
    # --- 7 MAJORS ---
    _fx("EURUSD", ForexCategory.MAJOR, 1.0875, 3.0, enabled_m1=True),
    _fx("GBPUSD", ForexCategory.MAJOR, 1.2734, 3.5),
    _fx("USDJPY", ForexCategory.MAJOR, 151.24, 3.5),
    _fx("USDCHF", ForexCategory.MAJOR, 0.8820, 3.5),
    _fx("USDCAD", ForexCategory.MAJOR, 1.3850, 3.5),
    _fx("AUDUSD", ForexCategory.MAJOR, 0.6540, 3.5),
    _fx("NZDUSD", ForexCategory.MAJOR, 0.5980, 4.0),
    # --- 21 MINORS / CROSSES ---
    _fx("EURGBP", ForexCategory.MINOR, 0.8540, 4.0),
    _fx("EURJPY", ForexCategory.MINOR, 164.47, 4.5),
    _fx("EURCHF", ForexCategory.MINOR, 0.9592, 4.5),
    _fx("EURAUD", ForexCategory.MINOR, 1.6628, 5.5),
    _fx("EURCAD", ForexCategory.MINOR, 1.5062, 5.0),
    _fx("EURNZD", ForexCategory.MINOR, 1.8185, 6.0),
    _fx("GBPJPY", ForexCategory.MINOR, 192.59, 5.5),
    _fx("GBPCHF", ForexCategory.MINOR, 1.1231, 5.5),
    _fx("GBPAUD", ForexCategory.MINOR, 1.9471, 6.5),
    _fx("GBPCAD", ForexCategory.MINOR, 1.7636, 6.0),
    _fx("GBPNZD", ForexCategory.MINOR, 2.1294, 7.0),
    _fx("AUDJPY", ForexCategory.MINOR, 98.91, 4.5),
    _fx("AUDCAD", ForexCategory.MINOR, 0.9058, 5.0),
    _fx("AUDCHF", ForexCategory.MINOR, 0.5768, 5.0),
    _fx("AUDNZD", ForexCategory.MINOR, 1.0936, 5.0),
    _fx("NZDJPY", ForexCategory.MINOR, 90.44, 5.0),
    _fx("NZDCAD", ForexCategory.MINOR, 0.8282, 5.5),
    _fx("NZDCHF", ForexCategory.MINOR, 0.5274, 5.5),
    _fx("CADJPY", ForexCategory.MINOR, 109.20, 5.0),
    _fx("CADCHF", ForexCategory.MINOR, 0.6368, 5.0),
    _fx("CHFJPY", ForexCategory.MINOR, 171.47, 5.5),
    # --- 15 EXOTICS ---
    _fx("USDTRY", ForexCategory.EXOTIC, 34.550, 60.0),
    _fx("USDZAR", ForexCategory.EXOTIC, 18.120, 45.0),
    _fx("USDMXN", ForexCategory.EXOTIC, 20.180, 40.0),
    _fx("USDSGD", ForexCategory.EXOTIC, 1.3410, 12.0),
    _fx("USDHKD", ForexCategory.EXOTIC, 7.7810, 10.0),
    _fx("USDPLN", ForexCategory.EXOTIC, 4.0250, 25.0),
    _fx("USDSEK", ForexCategory.EXOTIC, 10.850, 30.0),
    _fx("USDNOK", ForexCategory.EXOTIC, 11.050, 30.0),
    _fx("USDTHB", ForexCategory.EXOTIC, 34.800, 40.0),
    _fx("EURTRY", ForexCategory.EXOTIC, 37.570, 75.0),
    _fx("EURZAR", ForexCategory.EXOTIC, 19.705, 55.0),
    _fx("EURPLN", ForexCategory.EXOTIC, 4.3770, 28.0),
    _fx("GBPZAR", ForexCategory.EXOTIC, 23.074, 65.0),
    _fx("USDCNH", ForexCategory.EXOTIC, 7.2520, 18.0),
    _fx("USDDKK", ForexCategory.EXOTIC, 6.8620, 15.0),
]

INSTRUMENT_REGISTRY: dict[str, InstrumentSpec] = {spec.symbol: spec for spec in _FOREX_SPECS}
INSTRUMENT_REGISTRY.update(
    {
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
            forex_category=ForexCategory.NON_FOREX,
            tick_size=0.01,
            reference_price=2640.0,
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
            forex_category=ForexCategory.NON_FOREX,
            tick_size=0.25,
            reference_price=6020.0,
        ),
        "BTCUSD": InstrumentSpec(
            symbol="BTCUSD",
            asset_class=AssetClass.DIGITAL_ASSETS,
            base_currency="BTC",
            quote_currency="USD",
            pip_size=1.0,
            digits=2,
            contract_size=1.0,
            min_lot=0.01,
            max_lot=10.0,
            lot_step=0.01,
            default_max_spread_pips=50.0,
            enabled_in_milestone_1=False,
            forex_category=ForexCategory.NON_FOREX,
            tick_size=0.1,
            reference_price=95000.0,
        ),
    }
)


def get_instrument_spec(symbol: str) -> InstrumentSpec:
    normalized = symbol.upper().replace("/", "")
    if normalized in INSTRUMENT_REGISTRY:
        return INSTRUMENT_REGISTRY[normalized]
    # Dynamically construct spec for broker-discovered valid 6-char ISO FX cross
    if len(normalized) == 6:
        base, quote = normalized[:3], normalized[3:]
        if base in SUPPORTED_ISO_CURRENCIES and quote in SUPPORTED_ISO_CURRENCIES and base != quote:
            return _fx(normalized, ForexCategory.EXOTIC, 1.0, 50.0)
    raise KeyError(f"Unsupported instrument symbol: {symbol}")


def list_forex_specs(category: ForexCategory | None = None) -> list[InstrumentSpec]:
    specs = [s for s in INSTRUMENT_REGISTRY.values() if s.asset_class == AssetClass.FOREX]
    if category is not None:
        specs = [s for s in specs if s.forex_category == category]
    return specs
