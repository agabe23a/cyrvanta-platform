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


class OperatingMode(StrEnum):
    """Explicit business & regulatory operating model separation (Foundation 12)."""

    PAPER_DEMO = "paper_demo"
    PROPRIETARY_INTERNAL = "proprietary_internal"
    EXTERNAL_CLIENT_MANAGED = "external_client_managed"


class ExecutionSource(StrEnum):
    """Explicit separation of performance & trade provenance (Foundation 4 & 9)."""

    LIVE_BROKER = "live_broker"
    PAPER_BROKER = "paper_broker"
    SIMULATED_DEMO = "simulated_demo"
    BACKTEST_HISTORICAL = "backtest_historical"
    BACKTEST_SYNTHETIC = "backtest_synthetic"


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
    PENDING = "pending"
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

    def notional_usd_per_standard_lot(
        self,
        reference_price: float,
        quote_to_usd_rate: float | None = None,
    ) -> float:
        """Compute USD notional value of 1.0 standard lot across FX pairs, metals, indices & crypto."""
        if reference_price <= 0:
            raise ValueError("reference_price must be positive")
        if self.base_currency == "USD":
            return self.contract_size
        if self.quote_currency == "USD":
            return self.contract_size * reference_price
        q_usd = (
            quote_to_usd_rate
            if quote_to_usd_rate is not None and quote_to_usd_rate > 0
            else _APPROX_QUOTE_TO_USD.get(self.quote_currency, 1.0)
        )
        return self.contract_size * reference_price * q_usd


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
    "CZK": 1.0 / 23.6,
    "HUF": 1.0 / 382.0,
    "ILS": 1.0 / 3.72,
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

# Extended High-Volume Forex Crosses (+19 pairs -> 62 Total Forex Pairs)
EXTENDED_FOREX_PAIRS: tuple[str, ...] = (
    "EURSEK",
    "EURNOK",
    "EURDKK",
    "EURHUF",
    "USDHUF",
    "EURSGD",
    "EURHKD",
    "EURMXN",
    "GBPSEK",
    "GBPNOK",
    "GBPSGD",
    "GBPPLN",
    "GBPMXN",
    "AUDHKD",
    "AUDSGD",
    "SGDJPY",
    "TRYJPY",
    "ZARJPY",
    "MXNJPY",
)

ALL_FOREX_PAIRS: tuple[str, ...] = ALL_CANONICAL_FOREX_PAIRS + EXTENDED_FOREX_PAIRS

# 14 Most-Traded Precious Metals, Energy & Agricultural Commodities
COMMODITY_INSTRUMENTS: tuple[str, ...] = (
    "XAUUSD",
    "XAGUSD",
    "XPTUSD",
    "XPDUSD",
    "XAUEUR",
    "XAUGBP",
    "USOIL",
    "UKOIL",
    "NGAS",
    "COPPER",
    "WHEAT",
    "CORN",
    "COFFEE",
    "SUGAR",
)

# 16 Most-Traded Global Equity Indices
INDEX_INSTRUMENTS: tuple[str, ...] = (
    "US500",
    "US100",
    "US30",
    "US2000",
    "DE40",
    "UK100",
    "FR40",
    "EU50",
    "JP225",
    "HK50",
    "AU200",
    "CH20",
    "ES35",
    "IT40",
    "CN50",
    "VIX",
)

# 20 Most-Traded Digital Assets (Spot / CFD)
DIGITAL_ASSET_INSTRUMENTS: tuple[str, ...] = (
    "BTCUSD",
    "ETHUSD",
    "SOLUSD",
    "XRPUSD",
    "BNBUSD",
    "ADAUSD",
    "AVAXUSD",
    "LINKUSD",
    "DOTUSD",
    "LTCUSD",
    "DOGEUSD",
    "TONUSD",
    "SUIUSD",
    "NEARUSD",
    "APTUSD",
    "ARBUSD",
    "OPUSD",
    "MATICUSD",
    "BCHUSD",
    "XLMUSD",
)

# 112 Total Most-Traded Institutional Global Instruments
ALL_GLOBAL_INSTRUMENTS: tuple[str, ...] = (
    ALL_FOREX_PAIRS + COMMODITY_INSTRUMENTS + INDEX_INSTRUMENTS + DIGITAL_ASSET_INSTRUMENTS
)


def _commodity(
    symbol: str,
    base: str,
    quote: str,
    ref_price: float,
    pip_size: float,
    digits: int,
    contract_size: float,
    max_spread: float,
) -> InstrumentSpec:
    return InstrumentSpec(
        symbol=symbol,
        asset_class=AssetClass.COMMODITIES,
        base_currency=base,
        quote_currency=quote,
        pip_size=pip_size,
        digits=digits,
        contract_size=contract_size,
        min_lot=0.01,
        max_lot=25.0,
        lot_step=0.01,
        default_max_spread_pips=max_spread,
        forex_category=ForexCategory.NON_FOREX,
        tick_size=round(pip_size / 10.0, max(digits, 5)),
        reference_price=ref_price,
    )


def _index(
    symbol: str,
    quote: str,
    ref_price: float,
    max_spread: float,
    sessions: tuple[str, ...] = ("London", "New York"),
) -> InstrumentSpec:
    return InstrumentSpec(
        symbol=symbol,
        asset_class=AssetClass.INDICES,
        base_currency=symbol,
        quote_currency=quote,
        pip_size=1.0,
        digits=2,
        contract_size=1.0,
        min_lot=0.1,
        max_lot=100.0,
        lot_step=0.1,
        default_max_spread_pips=max_spread,
        forex_category=ForexCategory.NON_FOREX,
        tick_size=0.1,
        sessions=sessions,
        reference_price=ref_price,
    )


def _crypto(
    symbol: str,
    base: str,
    ref_price: float,
    pip_size: float,
    digits: int,
    max_spread: float,
) -> InstrumentSpec:
    return InstrumentSpec(
        symbol=symbol,
        asset_class=AssetClass.DIGITAL_ASSETS,
        base_currency=base,
        quote_currency="USD",
        pip_size=pip_size,
        digits=digits,
        contract_size=1.0,
        min_lot=0.01,
        max_lot=25.0,
        lot_step=0.01,
        default_max_spread_pips=max_spread,
        forex_category=ForexCategory.NON_FOREX,
        tick_size=round(pip_size / 10.0, max(digits, 5)),
        sessions=("24/7 Digital Markets",),
        reference_price=ref_price,
    )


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
    # --- 19 EXTENDED HIGH-VOLUME CROSSES (62 FX TOTAL) ---
    _fx("EURSEK", ForexCategory.EXOTIC, 11.790, 35.0),
    _fx("EURNOK", ForexCategory.EXOTIC, 12.010, 35.0),
    _fx("EURDKK", ForexCategory.EXOTIC, 7.4600, 14.0),
    _fx("EURHUF", ForexCategory.EXOTIC, 415.20, 55.0),
    _fx("USDHUF", ForexCategory.EXOTIC, 382.40, 45.0),
    _fx("EURSGD", ForexCategory.EXOTIC, 1.4580, 16.0),
    _fx("EURHKD", ForexCategory.EXOTIC, 8.4620, 15.0),
    _fx("EURMXN", ForexCategory.EXOTIC, 21.950, 48.0),
    _fx("GBPSEK", ForexCategory.EXOTIC, 13.820, 40.0),
    _fx("GBPNOK", ForexCategory.EXOTIC, 14.070, 40.0),
    _fx("GBPSGD", ForexCategory.EXOTIC, 1.7080, 18.0),
    _fx("GBPPLN", ForexCategory.EXOTIC, 5.1250, 35.0),
    _fx("GBPMXN", ForexCategory.EXOTIC, 25.700, 55.0),
    _fx("AUDHKD", ForexCategory.EXOTIC, 5.0880, 16.0),
    _fx("AUDSGD", ForexCategory.EXOTIC, 0.8770, 14.0),
    _fx("SGDJPY", ForexCategory.EXOTIC, 112.78, 16.0),
    _fx("TRYJPY", ForexCategory.EXOTIC, 4.3760, 45.0),
    _fx("ZARJPY", ForexCategory.EXOTIC, 8.3450, 35.0),
    _fx("MXNJPY", ForexCategory.EXOTIC, 7.4920, 32.0),
]

INSTRUMENT_REGISTRY: dict[str, InstrumentSpec] = {spec.symbol: spec for spec in _FOREX_SPECS}
INSTRUMENT_REGISTRY.update(
    {
        spec.symbol: spec
        for spec in [
            # --- 14 METALS, ENERGY & COMMODITIES ---
            _commodity("XAUUSD", "XAU", "USD", 2640.0, 0.1, 2, 100.0, 5.0),
            _commodity("XAGUSD", "XAG", "USD", 31.40, 0.01, 3, 5000.0, 4.5),
            _commodity("XPTUSD", "XPT", "USD", 965.0, 0.1, 2, 100.0, 8.0),
            _commodity("XPDUSD", "XPD", "USD", 1015.0, 0.1, 2, 100.0, 10.0),
            _commodity("XAUEUR", "XAU", "EUR", 2428.0, 0.1, 2, 100.0, 6.5),
            _commodity("XAUGBP", "XAU", "GBP", 2073.0, 0.1, 2, 100.0, 7.0),
            _commodity("USOIL", "WTI", "USD", 70.40, 0.01, 2, 1000.0, 5.0),
            _commodity("UKOIL", "BRN", "USD", 74.10, 0.01, 2, 1000.0, 5.5),
            _commodity("NGAS", "NGAS", "USD", 2.95, 0.001, 3, 10000.0, 12.0),
            _commodity("COPPER", "XCU", "USD", 4.22, 0.001, 3, 25000.0, 8.0),
            _commodity("WHEAT", "WHT", "USD", 568.0, 0.1, 2, 100.0, 12.0),
            _commodity("CORN", "CRN", "USD", 432.0, 0.1, 2, 100.0, 10.0),
            _commodity("COFFEE", "COF", "USD", 295.0, 0.1, 2, 100.0, 14.0),
            _commodity("SUGAR", "SGR", "USD", 21.40, 0.01, 2, 1000.0, 10.0),
            # --- 16 GLOBAL EQUITY INDICES ---
            _index("US500", "USD", 6020.0, 3.0),
            _index("US100", "USD", 21180.0, 4.5),
            _index("US30", "USD", 44250.0, 6.0),
            _index("US2000", "USD", 2385.0, 4.0),
            _index("DE40", "EUR", 19850.0, 4.5, ("London", "Frankfurt")),
            _index("UK100", "GBP", 8310.0, 4.0, ("London",)),
            _index("FR40", "EUR", 7340.0, 4.0, ("London", "Paris")),
            _index("EU50", "EUR", 4910.0, 4.0, ("London", "Frankfurt")),
            _index("JP225", "JPY", 39250.0, 15.0, ("Tokyo", "London")),
            _index("HK50", "HKD", 19650.0, 18.0, ("Hong Kong", "Tokyo")),
            _index("AU200", "AUD", 8420.0, 5.0, ("Sydney", "Tokyo")),
            _index("CH20", "CHF", 11840.0, 5.5, ("Zurich", "London")),
            _index("ES35", "EUR", 11720.0, 6.0, ("London", "Madrid")),
            _index("IT40", "EUR", 33950.0, 14.0, ("London", "Milan")),
            _index("CN50", "USD", 13280.0, 16.0, ("Hong Kong", "Singapore")),
            _index("VIX", "USD", 15.40, 1.5, ("New York",)),
            # --- 20 DIGITAL ASSETS (SPOT / CFD) ---
            _crypto("BTCUSD", "BTC", 95400.0, 1.0, 2, 55.0),
            _crypto("ETHUSD", "ETH", 3420.0, 0.1, 2, 22.0),
            _crypto("SOLUSD", "SOL", 228.0, 0.01, 2, 18.0),
            _crypto("XRPUSD", "XRP", 2.15, 0.0001, 4, 24.0),
            _crypto("BNBUSD", "BNB", 655.0, 0.1, 2, 18.0),
            _crypto("ADAUSD", "ADA", 1.04, 0.0001, 4, 25.0),
            _crypto("AVAXUSD", "AVAX", 44.50, 0.01, 2, 16.0),
            _crypto("LINKUSD", "LINK", 23.40, 0.01, 2, 16.0),
            _crypto("DOTUSD", "DOT", 8.85, 0.001, 3, 20.0),
            _crypto("LTCUSD", "LTC", 118.0, 0.01, 2, 16.0),
            _crypto("DOGEUSD", "DOGE", 0.415, 0.0001, 4, 24.0),
            _crypto("TONUSD", "TON", 6.45, 0.001, 3, 20.0),
            _crypto("SUIUSD", "SUI", 3.65, 0.001, 3, 22.0),
            _crypto("NEARUSD", "NEAR", 6.90, 0.001, 3, 22.0),
            _crypto("APTUSD", "APT", 12.80, 0.01, 2, 18.0),
            _crypto("ARBUSD", "ARB", 0.96, 0.0001, 4, 25.0),
            _crypto("OPUSD", "OP", 2.38, 0.001, 3, 22.0),
            _crypto("MATICUSD", "MATIC", 0.62, 0.0001, 4, 25.0),
            _crypto("BCHUSD", "BCH", 545.0, 0.1, 2, 18.0),
            _crypto("XLMUSD", "XLM", 0.485, 0.0001, 4, 26.0),
        ]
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
