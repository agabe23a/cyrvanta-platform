"""Portfolio management: internal position ledger, exposure, and asset-class allocation."""

from __future__ import annotations

from shared.constants.markets import AssetClass, get_instrument_spec
from shared.models.trading import AccountSnapshot, Position


class PortfolioManager:
    """Maintains internal position state, exposure breakdown, and asset allocation."""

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

    def exposure_by_asset_class(self) -> dict[str, float]:
        """Compute leveraged notional exposure grouped by asset class."""
        totals: dict[str, float] = {ac.value: 0.0 for ac in AssetClass}
        for pos in self._positions.values():
            spec = get_instrument_spec(pos.symbol)
            notional = (pos.volume_lots * spec.contract_size * pos.current_price) / self._leverage
            totals[spec.asset_class.value] = round(totals[spec.asset_class.value] + notional, 2)
        return totals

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
