"""Portfolio management: internal position ledger, exposure, currency concentration & allocation."""

from __future__ import annotations

from shared.constants.markets import AssetClass, get_instrument_spec
from shared.models.trading import AccountSnapshot, Position


class PortfolioManager:
    """Maintains internal position state, exposure breakdown, currency concentration & allocation."""

    def __init__(self, leverage: float = 30.0) -> None:
        self._leverage = leverage
        self._positions: dict[str, Position] = {}

    def record_open_position(self, position: Position) -> None:
        self._positions[position.position_id] = position

    def remove_position(self, position_id: str) -> Position | None:
        return self._positions.pop(position_id, None)

    def get_positions(self, symbol: str | None = None) -> list[Position]:
        items = list(self._positions.values())
        if symbol is not None:
            sym = symbol.upper().replace("/", "")
            items = [p for p in items if p.symbol == sym]
        return items

    def sync_from_broker(self, broker_positions: list[Position]) -> None:
        """Synchronize internal position mirror after verified reconciliation."""
        self._positions = {p.position_id: p for p in broker_positions}

    def _margin_notional(self, pos: Position) -> float:
        spec = get_instrument_spec(pos.symbol)
        return (pos.volume_lots * spec.notional_usd_per_standard_lot(pos.current_price)) / self._leverage

    def exposure_by_asset_class(self) -> dict[str, float]:
        """Compute leveraged notional exposure grouped by asset class."""
        totals: dict[str, float] = {ac.value: 0.0 for ac in AssetClass}
        for pos in self._positions.values():
            spec = get_instrument_spec(pos.symbol)
            notional = self._margin_notional(pos)
            totals[spec.asset_class.value] = round(totals[spec.asset_class.value] + notional, 2)
        return totals

    def exposure_by_strategy_usd(self) -> dict[str, float]:
        """Compute leveraged notional exposure grouped by strategy_id."""
        totals: dict[str, float] = {}
        for pos in self._positions.values():
            notional = self._margin_notional(pos)
            totals[pos.strategy_id] = round(totals.get(pos.strategy_id, 0.0) + notional, 2)
        return totals

    def currency_concentration_pct(self, snapshot: AccountSnapshot) -> dict[str, float]:
        """Decompose open FX positions into single-currency exposure % of equity."""
        if snapshot.equity_usd <= 0:
            return {}
        ccy_usd: dict[str, float] = {}
        for pos in self._positions.values():
            spec = get_instrument_spec(pos.symbol)
            notional = self._margin_notional(pos)
            ccy_usd[spec.base_currency] = ccy_usd.get(spec.base_currency, 0.0) + notional
            ccy_usd[spec.quote_currency] = ccy_usd.get(spec.quote_currency, 0.0) + notional
        return {
            ccy: round((usd / snapshot.equity_usd) * 100.0, 2)
            for ccy, usd in sorted(ccy_usd.items(), key=lambda item: item[1], reverse=True)
        }

    def allocation_percentages(self, snapshot: AccountSnapshot) -> dict[str, float]:
        """Compute portfolio allocation percentages across asset classes and unallocated cash."""
        if snapshot.equity_usd <= 0:
            return {"cash": 100.0}
        by_class = self.exposure_by_asset_class()
        alloc: dict[str, float] = {}
        allocated_pct = 0.0
        for ac, usd in by_class.items():
            if usd > 0:
                pct = round((usd / snapshot.equity_usd) * 100.0, 2)
                alloc[ac] = pct
                allocated_pct += pct
        alloc["unallocated_cash"] = round(max(0.0, 100.0 - allocated_pct), 2)
        return alloc
