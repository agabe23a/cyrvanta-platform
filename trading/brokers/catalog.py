"""Institutional Top Global Brokers Directory (XM, HFM, Pepperstone, IC Markets, FP Markets, Tickmill)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from shared.constants.markets import ALL_GLOBAL_INSTRUMENTS, get_instrument_spec


class BrokerProfile(BaseModel):
    """Structured institutional metadata & Demo onboarding presets for a supported broker."""

    broker_type: str
    display_name: str
    short_name: str
    tier: str  # "Tier-1 ECN / Raw" | "Global Multi-Asset" | "Direct API" | "Built-in Sandbox"
    connection_protocol: str  # MT5 Bridge | cTrader Open API | REST v20 | Client Portal | In-Process
    demo_servers: list[str]
    live_servers: list[str] = Field(default_factory=list)
    account_types: list[str]
    typical_eurusd_spread_pips: float
    typical_xauusd_spread_pips: float
    commission_per_lot_round_turn_usd: float
    min_lot: float
    max_leverage_demo: str
    symbol_suffix_examples: list[str]
    supported_assets: list[str]
    estimated_instruments_count: int
    regulators: list[str]
    demo_only_locked: bool = False
    execution_supported: bool = True
    notes: str = ""
    default_endpoint_hint: str = ""


TOP_BROKER_DIRECTORY: list[BrokerProfile] = [
    BrokerProfile(
        broker_type="ic_markets_demo",
        display_name="IC Markets (Raw Spread Demo)",
        short_name="IC Markets",
        tier="Tier-1 ECN / Raw",
        connection_protocol="MT5 Bridge / cTrader Open API",
        demo_servers=["ICMarketsSC-Demo", "ICMarketsEU-Demo", "ICMarketsAU-Demo01"],
        live_servers=["ICMarketsSC-MT5", "ICMarketsSC-MT5-2", "ICMarketsEU-MT5", "ICMarketsAU-MT5"],
        account_types=["Raw Spread MT5", "Raw Spread cTrader", "Standard MT5"],
        typical_eurusd_spread_pips=0.1,
        typical_xauusd_spread_pips=0.8,
        commission_per_lot_round_turn_usd=7.0,
        min_lot=0.01,
        max_leverage_demo="1:500",
        symbol_suffix_examples=["", ".a", ".raw"],
        supported_assets=["Forex (62+)", "Metals & Energy", "Global Indices", "Crypto CFDs"],
        estimated_instruments_count=112,
        regulators=["ASIC", "CySEC", "FSA Seychelles"],
        default_endpoint_hint="http://127.0.0.1:8700",
        notes="Ultra-tight institutional raw spreads with Equinix NY4/LD5 low-latency execution.",
    ),
    BrokerProfile(
        broker_type="pepperstone_demo",
        display_name="Pepperstone (Razor Demo)",
        short_name="Pepperstone",
        tier="Tier-1 ECN / Raw",
        connection_protocol="MT5 Bridge / cTrader Open API",
        demo_servers=["Pepperstone-Demo", "PepperstoneUK-Demo", "PepperstoneEU-Demo"],
        live_servers=["Pepperstone-MT5-Live01", "PepperstoneUK-Live", "PepperstoneEU-Live"],
        account_types=["Razor MT5", "Razor cTrader", "Standard MT5"],
        typical_eurusd_spread_pips=0.15,
        typical_xauusd_spread_pips=1.0,
        commission_per_lot_round_turn_usd=7.0,
        min_lot=0.01,
        max_leverage_demo="1:500",
        symbol_suffix_examples=["", ".a", ".pro"],
        supported_assets=["Forex (62+)", "Commodities", "Global Indices", "Crypto CFDs"],
        estimated_instruments_count=112,
        regulators=["FCA", "ASIC", "BaFin", "CySEC", "DFSA"],
        default_endpoint_hint="http://127.0.0.1:8700",
        notes="Deep multi-venue liquidity; supports both Windows MT5 Bridge and native cTrader Open API.",
    ),
    BrokerProfile(
        broker_type="fp_markets_demo",
        display_name="FP Markets (Raw ECN Demo)",
        short_name="FP Markets",
        tier="Tier-1 ECN / Raw",
        connection_protocol="MT5 Bridge / cTrader Open API",
        demo_servers=["FPMarkets-Demo", "FPMarketsLLC-Demo", "FPMarketsEU-Demo"],
        live_servers=["FPMarkets-Live", "FPMarketsLLC-Live", "FPMarketsEU-Live"],
        account_types=["Raw ECN MT5", "Raw cTrader", "Standard MT5"],
        typical_eurusd_spread_pips=0.15,
        typical_xauusd_spread_pips=1.1,
        commission_per_lot_round_turn_usd=6.0,
        min_lot=0.01,
        max_leverage_demo="1:500",
        symbol_suffix_examples=["", ".r", ".raw"],
        supported_assets=["Forex (62+)", "Metals & Energy", "Global Indices", "Crypto CFDs"],
        estimated_instruments_count=112,
        regulators=["ASIC", "CySEC", "FSCA"],
        default_endpoint_hint="http://127.0.0.1:8700",
        notes="Low $6 round-turn raw commission with strong global multi-asset CFD coverage.",
    ),
    BrokerProfile(
        broker_type="tickmill_demo",
        display_name="Tickmill (Raw MT5 Demo)",
        short_name="Tickmill",
        tier="Tier-1 ECN / Raw",
        connection_protocol="MT5 Bridge",
        demo_servers=["Tickmill-Demo", "TickmillUK-Demo", "TickmillEU-Demo"],
        live_servers=["Tickmill-Live", "TickmillUK-Live", "TickmillEU-Live"],
        account_types=["Raw MT5", "Classic MT5", "VIP Raw"],
        typical_eurusd_spread_pips=0.15,
        typical_xauusd_spread_pips=1.1,
        commission_per_lot_round_turn_usd=6.0,
        min_lot=0.01,
        max_leverage_demo="1:500",
        symbol_suffix_examples=["", ".pro"],
        supported_assets=["Forex (62+)", "Precious Metals", "Global Indices", "Crypto CFDs"],
        estimated_instruments_count=110,
        regulators=["FCA", "CySEC", "FSCA", "FSA Seychelles"],
        default_endpoint_hint="http://127.0.0.1:8700",
        notes="Highly competitive Raw pricing ($3/side) ideal for algorithmic trend & intraday engines.",
    ),
    BrokerProfile(
        broker_type="xm_mt5_demo",
        display_name="XM Global (Ultra Low / Standard MT5 Demo)",
        short_name="XM",
        tier="Global Multi-Asset",
        connection_protocol="MT5 Bridge",
        demo_servers=["XMGlobal-MT5", "XMGlobal-MT5 2", "XMGlobal-MT5 3", "XMTrading-MT5"],
        live_servers=["XMGlobal-MT5 4", "XMGlobal-MT5 6", "XMGlobal-MT5 7", "XMTrading-MT5 2"],
        account_types=["Ultra Low Micro", "Ultra Low Standard", "Standard MT5", "Micro MT5"],
        typical_eurusd_spread_pips=0.8,
        typical_xauusd_spread_pips=1.8,
        commission_per_lot_round_turn_usd=0.0,
        min_lot=0.01,
        max_leverage_demo="1:1000",
        symbol_suffix_examples=["", "#", "micro", ".ul"],
        supported_assets=["Forex (55+)", "Metals & Commodities", "Global Indices", "Crypto CFDs"],
        estimated_instruments_count=112,
        regulators=["CySEC", "ASIC", "DFSA", "FSC Belize"],
        default_endpoint_hint="http://127.0.0.1:8700",
        notes="Zero-commission Ultra Low & Micro accounts ideal for small $10–$500 demo capital testing.",
    ),
    BrokerProfile(
        broker_type="hfm_mt5_demo",
        display_name="HFM / HotForex (Zero & Pro MT5 Demo)",
        short_name="HFM",
        tier="Global Multi-Asset",
        connection_protocol="MT5 Bridge",
        demo_servers=["HFMarketsGlobal-Demo", "HFMarketsSV-Demo", "HFMarketsEU-Demo"],
        live_servers=["HFMarketsGlobal-Live", "HFMarketsSV-Live", "HFMarketsEU-Live"],
        account_types=["Zero Spread MT5", "Pro MT5", "Cent MT5", "Premium MT5"],
        typical_eurusd_spread_pips=0.2,
        typical_xauusd_spread_pips=1.4,
        commission_per_lot_round_turn_usd=6.0,
        min_lot=0.01,
        max_leverage_demo="1:1000",
        symbol_suffix_examples=["", ".z", "c", ".pro"],
        supported_assets=["Forex (55+)", "Metals & Energy", "Global Indices", "Crypto CFDs"],
        estimated_instruments_count=112,
        regulators=["FCA", "CySEC", "DFSA", "FSCA", "CMA"],
        default_endpoint_hint="http://127.0.0.1:8700",
        notes="Supports Cent accounts for micro-risk validation alongside institutional Zero Spread rails.",
    ),
    BrokerProfile(
        broker_type="oanda_demo",
        display_name="OANDA v20 (fxTrade Practice REST API)",
        short_name="OANDA",
        tier="Direct API",
        connection_protocol="REST v20",
        demo_servers=["api-fxpractice.oanda.com"],
        live_servers=["api-fxtrade.oanda.com"],
        account_types=["v20 Practice (Zero Minimum Units)"],
        typical_eurusd_spread_pips=1.1,
        typical_xauusd_spread_pips=2.4,
        commission_per_lot_round_turn_usd=0.0,
        min_lot=0.00001,
        max_leverage_demo="1:50",
        symbol_suffix_examples=["_"],
        supported_assets=["Forex (60+)", "Metals", "Global Indices"],
        estimated_instruments_count=92,
        regulators=["CFTC/NFA", "FCA", "ASIC", "MAS"],
        default_endpoint_hint="https://api-fxpractice.oanda.com/v3",
        notes=(
            "Native Linux-friendly REST execution supporting exact 1-unit sizing (ideal for $10+ accounts)."
        ),
    ),
    BrokerProfile(
        broker_type="ctrader_demo",
        display_name="cTrader Open API (Multi-Broker Demo)",
        short_name="cTrader",
        tier="Direct API",
        connection_protocol="cTrader Open API",
        demo_servers=["demo.ctraderapi.com:5035"],
        account_types=["cTrader Raw Demo (Pepperstone / IC Markets / FP Markets)"],
        typical_eurusd_spread_pips=0.1,
        typical_xauusd_spread_pips=0.9,
        commission_per_lot_round_turn_usd=7.0,
        min_lot=0.01,
        max_leverage_demo="1:500",
        symbol_suffix_examples=[""],
        supported_assets=["Forex", "Metals", "Indices", "Crypto CFDs"],
        estimated_instruments_count=112,
        regulators=["Broker-Dependent (FCA/ASIC/CySEC)"],
        execution_supported=False,
        demo_only_locked=True,
        default_endpoint_hint="https://openapi.ctrader.com",
        notes=(
            "OAuth2/gateway connectivity & reachability probe. For automated order execution, "
            "connect via Windows MT5 Bridge, Cloud MT5 Gateway, or OANDA v20."
        ),
    ),
    BrokerProfile(
        broker_type="ibkr_paper",
        display_name="Interactive Brokers (Client Portal Paper)",
        short_name="IBKR",
        tier="Direct API",
        connection_protocol="Client Portal API",
        demo_servers=["localhost:5000 (Client Portal Paper Gateway)"],
        account_types=["IBKR Pro Paper Trading"],
        typical_eurusd_spread_pips=0.2,
        typical_xauusd_spread_pips=1.2,
        commission_per_lot_round_turn_usd=4.0,
        min_lot=0.2,
        max_leverage_demo="1:50",
        symbol_suffix_examples=[""],
        supported_assets=["Institutional FX", "Futures/Indices", "Metals", "Equities"],
        estimated_instruments_count=112,
        regulators=["SEC/FINRA", "FCA", "MAS", "ASIC"],
        execution_supported=False,
        demo_only_locked=True,
        default_endpoint_hint="https://127.0.0.1:5000/v1/api",
        notes=(
            "Client Portal authentication probe. Automated CYRVANTA execution currently routes "
            "via MT5 Bridge, Cloud MT5 Gateway, or OANDA v20."
        ),
    ),
    BrokerProfile(
        broker_type="mt5_bridge",
        display_name="Custom MetaTrader 5 Bridge (Any MT5 Broker)",
        short_name="MT5 Bridge",
        tier="Global Multi-Asset",
        connection_protocol="MT5 Bridge",
        demo_servers=["Any Broker MT5 Demo Server"],
        live_servers=["Any Broker MT5 Live Server"],
        account_types=["Any MT5 Demo or Live Account"],
        typical_eurusd_spread_pips=0.6,
        typical_xauusd_spread_pips=1.6,
        commission_per_lot_round_turn_usd=5.0,
        min_lot=0.01,
        max_leverage_demo="1:500",
        symbol_suffix_examples=["", ".raw", ".pro", "m", "#"],
        supported_assets=["All Broker-Listed MT5 Instruments"],
        estimated_instruments_count=112,
        regulators=["Broker-Dependent"],
        default_endpoint_hint="http://127.0.0.1:8700",
        notes="Connects CYRVANTA to any Windows MetaTrader 5 terminal via our isolated FastAPI worker.",
    ),
    BrokerProfile(
        broker_type="cloud_mt5_demo",
        display_name="Cloud MT5 Gateway (Zero-Local-Worker Demo)",
        short_name="Cloud MT5",
        tier="Cloud API",
        connection_protocol="MetaAPI REST",
        demo_servers=["mt-client-api-v1.new-york.agiliumtrade.ai"],
        live_servers=["mt-client-api-v1.new-york.agiliumtrade.ai"],
        account_types=["Any Broker MT5 Demo or Live (Cloud Hosted — Zero Local Setup)"],
        typical_eurusd_spread_pips=0.5,
        typical_xauusd_spread_pips=1.5,
        commission_per_lot_round_turn_usd=5.0,
        min_lot=0.01,
        max_leverage_demo="1:500",
        symbol_suffix_examples=["", ".raw", "m"],
        supported_assets=["Forex (62+)", "Metals", "Global Indices", "Crypto"],
        estimated_instruments_count=112,
        regulators=["Broker-Dependent"],
        default_endpoint_hint="https://mt-client-api-v1.new-york.agiliumtrade.ai",
        notes=(
            "Connects any MT5 Demo account from macOS, Linux, or mobile using only Account ID + "
            "Cloud Gateway Token without launching a local Windows Python worker."
        ),
    ),
    BrokerProfile(
        broker_type="simulated_demo",
        display_name="CYRVANTA Institutional Demo Simulator",
        short_name="CYRVANTA Demo",
        tier="Built-in Sandbox",
        connection_protocol="In-Process",
        demo_servers=["CYRVANTA-Demo-Engine"],
        account_types=["Adaptive Nano/Micro/Standard Demo ($10–$10M)"],
        typical_eurusd_spread_pips=1.0,
        typical_xauusd_spread_pips=1.9,
        commission_per_lot_round_turn_usd=7.0,
        min_lot=0.00001,
        max_leverage_demo="1:30",
        symbol_suffix_examples=[".demo"],
        supported_assets=["All 112 Global Instruments (FX, Metals, Indices, Crypto)"],
        estimated_instruments_count=112,
        regulators=["Internal Demo Sandbox (Non-Custodial)"],
        demo_only_locked=True,
        default_endpoint_hint="in-process",
        notes="Zero-setup deterministic demo engine persisted in SQLAlchemy across restarts.",
    ),
]

BROKER_PROFILE_MAP: dict[str, BrokerProfile] = {b.broker_type: b for b in TOP_BROKER_DIRECTORY}

SUPPORTED_BROKER_TYPES: frozenset[str] = frozenset(BROKER_PROFILE_MAP.keys())


def get_broker_profile(broker_type: str) -> BrokerProfile | None:
    return BROKER_PROFILE_MAP.get(broker_type.strip().lower())


def build_broker_symbol_import_payload(
    broker_type: str, suffix_override: str | None = None
) -> list[dict[str, Any]]:
    """Build normalized broker symbol payload for importing a broker's full 112-instrument catalog."""
    prof = get_broker_profile(broker_type)
    suffix = (
        suffix_override if suffix_override is not None else (prof.symbol_suffix_examples[0] if prof else "")
    )
    if suffix == "_":
        suffix = ""
    spread_scale = (
        (prof.typical_eurusd_spread_pips / 1.0) if prof and prof.typical_eurusd_spread_pips > 0 else 1.0
    )
    spread_scale = max(0.2, min(1.8, spread_scale))
    min_lot = prof.min_lot if prof else 0.01

    rows: list[dict[str, Any]] = []
    for sym in ALL_GLOBAL_INSTRUMENTS:
        spec = get_instrument_spec(sym)
        raw_sym = f"{sym}{suffix}"
        rows.append(
            {
                "symbol": raw_sym,
                "contract_size": spec.contract_size,
                "min_lot": min(min_lot, spec.min_lot) if min_lot < 0.01 else spec.min_lot,
                "max_lot": spec.max_lot,
                "lot_step": min(min_lot, spec.lot_step) if min_lot < 0.01 else spec.lot_step,
                "spread_pips": round(max(0.1, spec.default_max_spread_pips * 0.28 * spread_scale), 2),
                "swap_long": spec.swap_long,
                "swap_short": spec.swap_short,
            }
        )
    return rows
