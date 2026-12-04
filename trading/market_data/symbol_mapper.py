"""Broker symbol discovery, canonical normalization, prefix/suffix mapping & watchlists."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

from shared.constants.markets import (
    ALL_CANONICAL_FOREX_PAIRS,
    ALL_FOREX_PAIRS,
    ALL_GLOBAL_INSTRUMENTS,
    COMMODITY_INSTRUMENTS,
    DIGITAL_ASSET_INSTRUMENTS,
    EXTENDED_FOREX_PAIRS,
    INDEX_INSTRUMENTS,
    INSTRUMENT_REGISTRY,
    SUPPORTED_ISO_CURRENCIES,
    AssetClass,
    ForexCategory,
    get_instrument_spec,
)

_KNOWN_PREFIXES = ("FX:", "FOREX:", "M.", "PRO.", "RAW.", "#", "_")
_KNOWN_SUFFIXES = (
    ".DEMO",
    ".RAW",
    ".PRO",
    ".ECN",
    ".MICRO",
    ".CENT",
    ".STD",
    "-ECN",
    "-PRO",
    "_I",
    "_SB",
    ".A",
    ".B",
    ".R",
    ".Z",
    "MICRO",
    "CENT",
    "M",
    "C",
    "+",
)


class BrokerSymbolMapping(BaseModel):
    """Maps a canonical CYRVANTA instrument to its broker-specific symbol & availability."""

    canonical_symbol: str
    broker_symbol: str | None = None
    prefix: str = ""
    suffix: str = ""
    asset_class: AssetClass = AssetClass.FOREX
    forex_category: ForexCategory = ForexCategory.NON_FOREX
    base_currency: str
    quote_currency: str
    contract_size: float = 100_000.0
    min_lot: float = 0.01
    max_lot: float = 50.0
    lot_step: float = 0.01
    tick_size: float = 0.00001
    pip_size: float = 0.0001
    digits: int = 5
    typical_spread_pips: float = 1.2
    swap_long: float = -2.5
    swap_short: float = -1.5
    sessions: list[str] = Field(default_factory=lambda: ["Sydney", "Tokyo", "London", "New York"])
    broker_available: bool = False
    enabled: bool = False
    discovered_dynamically: bool = False


def canonicalize_broker_symbol(raw_symbol: str) -> tuple[str | None, str, str]:
    """Normalize a broker symbol (e.g. 'FX:EURUSD.raw' or 'GBPUSDm') to (canonical, prefix, suffix)."""
    raw = raw_symbol.strip()
    upper = raw.upper()
    prefix = ""
    suffix = ""

    cleaned = upper
    for pref in _KNOWN_PREFIXES:
        if cleaned.startswith(pref):
            prefix = raw[: len(pref)]
            cleaned = cleaned[len(pref) :]
            break

    cleaned = cleaned.replace("/", "")

    # Exact canonical match before stripping suffixes
    if cleaned in INSTRUMENT_REGISTRY:
        return cleaned, prefix, suffix

    # Dot-delimited broker suffix match for multi-asset symbols (e.g. US500.demo, USOIL.raw, DOGEUSD.pro)
    if "." in cleaned:
        stem, dot_suf = cleaned.split(".", 1)
        if stem in INSTRUMENT_REGISTRY:
            return stem, prefix, f".{raw.split('.', 1)[1]}" if "." in raw else f".{dot_suf}"

    # Strip known suffixes iteratively
    candidate = cleaned
    for suf in sorted(_KNOWN_SUFFIXES, key=len, reverse=True):
        if candidate.endswith(suf) and len(candidate) - len(suf) >= 3:
            suffix = raw[len(raw) - len(suf) :]
            candidate = candidate[: -len(suf)]
            break

    # Clean trailing punctuation
    m = re.match(r"^([A-Z]{6})([^A-Z].*)?$", candidate)
    if m:
        core = m.group(1)
        if m.group(2) and not suffix:
            suffix = m.group(2)
        base, quote = core[:3], core[3:]
        if core in INSTRUMENT_REGISTRY:
            return core, prefix, suffix
        if base in SUPPORTED_ISO_CURRENCIES and quote in SUPPORTED_ISO_CURRENCIES and base != quote:
            return core, prefix, suffix

    if candidate in INSTRUMENT_REGISTRY:
        return candidate, prefix, suffix

    return None, prefix, suffix


class BrokerSymbolMapper:
    """Maintains canonical universe, broker availability discovery, enable flags, and watchlists."""

    def __init__(self, *, available_symbols: list[str] | None = None) -> None:
        self._mappings: dict[str, BrokerSymbolMapping] = {}
        self._watchlists: dict[str, list[str]] = {
            "core_majors": ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD", "AUDUSD", "NZDUSD"],
            "active_focus": ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "US100", "BTCUSD"],
            "institutional_metals_indices": ["XAUUSD", "XAGUSD", "USOIL", "US500", "US100", "DE40", "JP225"],
        }

        for sym, spec in INSTRUMENT_REGISTRY.items():
            self._mappings[sym] = BrokerSymbolMapping(
                canonical_symbol=sym,
                broker_symbol=None,
                asset_class=spec.asset_class,
                forex_category=spec.forex_category,
                base_currency=spec.base_currency,
                quote_currency=spec.quote_currency,
                contract_size=spec.contract_size,
                min_lot=spec.min_lot,
                max_lot=spec.max_lot,
                lot_step=spec.lot_step,
                tick_size=spec.tick_size,
                pip_size=spec.pip_size,
                digits=spec.digits,
                typical_spread_pips=spec.default_max_spread_pips * 0.4,
                swap_long=spec.swap_long,
                swap_short=spec.swap_short,
                sessions=list(spec.sessions),
                broker_available=False,
                enabled=True,
            )

        if available_symbols is not None:
            self.discover_from_broker([{"symbol": s} for s in available_symbols])

    def discover_from_broker(
        self,
        broker_symbols: list[dict[str, Any]],
    ) -> list[BrokerSymbolMapping]:
        """Discover and map broker-reported instruments without conflating with canonical universe."""
        # Reset availability first so removed broker symbols are accurately reflected
        for mapping in self._mappings.values():
            mapping.broker_available = False
            mapping.broker_symbol = None

        discovered: list[BrokerSymbolMapping] = []
        for entry in broker_symbols:
            raw_sym = str(entry.get("symbol", "")).strip()
            if not raw_sym:
                continue
            canonical, prefix, suffix = canonicalize_broker_symbol(raw_sym)
            if canonical is None:
                continue

            if canonical not in self._mappings:
                spec = get_instrument_spec(canonical)
                self._mappings[canonical] = BrokerSymbolMapping(
                    canonical_symbol=canonical,
                    asset_class=spec.asset_class,
                    forex_category=spec.forex_category,
                    base_currency=spec.base_currency,
                    quote_currency=spec.quote_currency,
                    contract_size=spec.contract_size,
                    min_lot=spec.min_lot,
                    max_lot=spec.max_lot,
                    lot_step=spec.lot_step,
                    tick_size=spec.tick_size,
                    pip_size=spec.pip_size,
                    digits=spec.digits,
                    discovered_dynamically=True,
                    enabled=True,
                )

            m = self._mappings[canonical]
            m.broker_symbol = raw_sym
            m.prefix = prefix
            m.suffix = suffix
            m.broker_available = True
            if "contract_size" in entry:
                m.contract_size = float(entry["contract_size"])
            if "min_lot" in entry:
                m.min_lot = float(entry["min_lot"])
            if "max_lot" in entry:
                m.max_lot = float(entry["max_lot"])
            if "lot_step" in entry:
                m.lot_step = float(entry["lot_step"])
            if "spread_pips" in entry:
                m.typical_spread_pips = float(entry["spread_pips"])
            if "swap_long" in entry:
                m.swap_long = float(entry["swap_long"])
            if "swap_short" in entry:
                m.swap_short = float(entry["swap_short"])
            discovered.append(m)

        return discovered

    def get(self, canonical_symbol: str) -> BrokerSymbolMapping | None:
        return self._mappings.get(canonical_symbol.upper().replace("/", ""))

    def to_broker_symbol(self, canonical_symbol: str) -> str:
        m = self.get(canonical_symbol)
        if m is None or not m.broker_available or not m.broker_symbol:
            raise KeyError(
                f"Instrument '{canonical_symbol}' is not currently available from the connected broker."
            )
        return m.broker_symbol

    def set_enabled(self, canonical_symbol: str, enabled: bool) -> BrokerSymbolMapping:
        m = self.get(canonical_symbol)
        if m is None:
            raise KeyError(f"Unknown canonical instrument: {canonical_symbol}")
        m.enabled = enabled
        return m

    def list_instruments(
        self,
        *,
        category: ForexCategory | None = None,
        only_available: bool = False,
        only_enabled: bool = False,
        asset_class: AssetClass | None = None,
    ) -> list[BrokerSymbolMapping]:
        items = list(self._mappings.values())
        if asset_class is not None:
            items = [i for i in items if i.asset_class == asset_class]
        if category is not None:
            items = [i for i in items if i.forex_category == category]
        if only_available:
            items = [i for i in items if i.broker_available]
        if only_enabled:
            items = [i for i in items if i.enabled]
        return items

    def resolve_scan_group(self, group: str, watchlist_name: str | None = None) -> list[str]:
        """Resolve a scanner filter group to enabled AND broker-available canonical symbols."""
        normalized = group.lower()
        if normalized == "watchlist" and watchlist_name:
            candidates = self._watchlists.get(watchlist_name, [])
            return [
                sym
                for sym in candidates
                if (m := self._mappings.get(sym)) is not None and m.enabled and m.broker_available
            ]
        if normalized == "extended_fx":
            return [
                sym
                for sym in EXTENDED_FOREX_PAIRS
                if (m := self._mappings.get(sym)) is not None and m.enabled and m.broker_available
            ]
        asset_map = {
            "commodities": AssetClass.COMMODITIES,
            "metals": AssetClass.COMMODITIES,
            "indices": AssetClass.INDICES,
            "crypto": AssetClass.DIGITAL_ASSETS,
            "digital_assets": AssetClass.DIGITAL_ASSETS,
            "forex": AssetClass.FOREX,
        }
        if normalized in asset_map:
            items = self.list_instruments(
                asset_class=asset_map[normalized],
                only_available=True,
                only_enabled=True,
            )
            return [i.canonical_symbol for i in items]
        cat_map = {
            "majors": ForexCategory.MAJOR,
            "minors": ForexCategory.MINOR,
            "exotics": ForexCategory.EXOTIC,
        }
        cat = cat_map.get(normalized)
        if cat is not None:
            items = self.list_instruments(
                asset_class=AssetClass.FOREX,
                category=cat,
                only_available=True,
                only_enabled=True,
            )
            return [i.canonical_symbol for i in items]
        # "all" or "all_global" or "all_assets" scans the complete 112-instrument global universe
        items = self.list_instruments(
            asset_class=None,
            only_available=True,
            only_enabled=True,
        )
        return [i.canonical_symbol for i in items]

    def get_watchlists(self) -> dict[str, list[str]]:
        return {k: list(v) for k, v in self._watchlists.items()}

    def upsert_watchlist(self, name: str, symbols: list[str]) -> list[str]:
        cleaned = []
        for s in symbols:
            norm = s.upper().replace("/", "")
            if norm in self._mappings and norm not in cleaned:
                cleaned.append(norm)
        self._watchlists[name] = cleaned
        return cleaned

    def add_to_watchlist(self, name: str, symbol: str) -> list[str]:
        norm = symbol.upper().replace("/", "")
        if norm not in self._mappings:
            raise KeyError(f"Unknown symbol: {symbol}")
        wl = self._watchlists.setdefault(name, [])
        if norm not in wl:
            wl.append(norm)
        return list(wl)

    def coverage_summary(self) -> dict[str, Any]:
        fx = [i for i in self._mappings.values() if i.asset_class == AssetClass.FOREX]
        comm = [i for i in self._mappings.values() if i.asset_class == AssetClass.COMMODITIES]
        idx = [i for i in self._mappings.values() if i.asset_class == AssetClass.INDICES]
        cryp = [i for i in self._mappings.values() if i.asset_class == AssetClass.DIGITAL_ASSETS]
        return {
            "canonical_forex_total": len(ALL_CANONICAL_FOREX_PAIRS),
            "total_forex": len(ALL_FOREX_PAIRS),
            "global_instruments_total": len(ALL_GLOBAL_INSTRUMENTS),
            "registered_total": len(self._mappings),
            "broker_available_total": sum(1 for i in self._mappings.values() if i.broker_available),
            "broker_available_forex": sum(1 for i in fx if i.broker_available),
            "enabled_forex": sum(1 for i in fx if i.enabled),
            "by_asset_class": {
                "forex": {
                    "total": len(ALL_FOREX_PAIRS),
                    "available": sum(1 for i in fx if i.broker_available),
                },
                "commodities": {
                    "total": len(COMMODITY_INSTRUMENTS),
                    "available": sum(1 for i in comm if i.broker_available),
                },
                "indices": {
                    "total": len(INDEX_INSTRUMENTS),
                    "available": sum(1 for i in idx if i.broker_available),
                },
                "digital_assets": {
                    "total": len(DIGITAL_ASSET_INSTRUMENTS),
                    "available": sum(1 for i in cryp if i.broker_available),
                },
            },
            "by_category": {
                cat.value: {
                    "total": sum(1 for i in fx if i.forex_category == cat),
                    "available": sum(1 for i in fx if i.forex_category == cat and i.broker_available),
                    "enabled": sum(1 for i in fx if i.forex_category == cat and i.enabled),
                }
                for cat in (ForexCategory.MAJOR, ForexCategory.MINOR, ForexCategory.EXOTIC)
            },
        }
