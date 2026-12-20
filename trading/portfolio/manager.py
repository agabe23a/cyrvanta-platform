"""Portfolio management: internal position ledger, gross/net exposure, open risk & attribution."""

from __future__ import annotations

from shared.constants.markets import AssetClass, OrderSide, get_instrument_spec
from shared.models.trading import AccountSnapshot, Position


class PortfolioManager:
    """Maintains internal position state, gross/net exposure, open SL risk & risk contribution."""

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

    def _gross_notional(self, pos: Position) -> float:
        spec = get_instrument_spec(pos.symbol)
        return pos.volume_lots * spec.notional_usd_per_standard_lot(pos.current_price)

    def _margin_notional(self, pos: Position) -> float:
        return self._gross_notional(pos) / max(1.0, self._leverage)

    def _position_sl_risk_usd(self, pos: Position) -> float:
        spec = get_instrument_spec(pos.symbol)
        if pos.stop_loss and pos.stop_loss > 0:
            sl_pips = abs(pos.entry_price - pos.stop_loss) / max(spec.pip_size, 1e-9)
            return sl_pips * spec.pip_value_per_standard_lot(pos.current_price) * pos.volume_lots
        # Conservative fallback if broker reports an unprotected position without SL: 2% of gross notional
        return self._gross_notional(pos) * 0.02

    def gross_notional_exposure_usd(self) -> float:
        return round(sum(self._gross_notional(p) for p in self._positions.values()), 2)

    def net_notional_exposure_usd(self) -> float:
        signed = 0.0
        for p in self._positions.values():
            sign = 1.0 if p.side == OrderSide.BUY else -1.0
            signed += sign * self._gross_notional(p)
        return round(signed, 2)

    def total_open_risk_usd(self) -> float:
        return round(sum(self._position_sl_risk_usd(p) for p in self._positions.values()), 2)

    def total_open_risk_pct(self, equity_usd: float) -> float:
        if equity_usd <= 0:
            return 0.0
        return round((self.total_open_risk_usd() / equity_usd) * 100.0, 3)

    def risk_contribution_by_strategy_pct(self, equity_usd: float) -> dict[str, float]:
        if equity_usd <= 0:
            return {}
        by_strat: dict[str, float] = {}
        for pos in self._positions.values():
            r_usd = self._position_sl_risk_usd(pos)
            by_strat[pos.strategy_id] = by_strat.get(pos.strategy_id, 0.0) + r_usd
        return {
            sid: round((usd / equity_usd) * 100.0, 3)
            for sid, usd in sorted(by_strat.items(), key=lambda kv: kv[1], reverse=True)
        }

    def risk_contribution_by_instrument_pct(self, equity_usd: float) -> dict[str, float]:
        if equity_usd <= 0:
            return {}
        by_sym: dict[str, float] = {}
        for pos in self._positions.values():
            r_usd = self._position_sl_risk_usd(pos)
            by_sym[pos.symbol] = by_sym.get(pos.symbol, 0.0) + r_usd
        return {
            sym: round((usd / equity_usd) * 100.0, 3)
            for sym, usd in sorted(by_sym.items(), key=lambda kv: kv[1], reverse=True)
        }

    def capital_utilization_pct(self, snapshot: AccountSnapshot) -> float:
        if snapshot.equity_usd <= 0:
            return 0.0
        used = snapshot.margin_used_usd if snapshot.margin_used_usd > 0 else sum(
            self._margin_notional(p) for p in self._positions.values()
        )
        return round((used / snapshot.equity_usd) * 100.0, 2)

    def exposure_by_asset_class(self) -> dict[str, float]:
        """Compute margin-adjusted exposure grouped by asset class."""
        totals: dict[str, float] = {ac.value: 0.0 for ac in AssetClass}
        for pos in self._positions.values():
            spec = get_instrument_spec(pos.symbol)
            notional = self._margin_notional(pos)
            totals[spec.asset_class.value] = round(totals[spec.asset_class.value] + notional, 2)
        return totals

    def exposure_by_strategy_usd(self) -> dict[str, float]:
        """Compute margin-adjusted exposure grouped by strategy_id."""
        totals: dict[str, float] = {}
        for pos in self._positions.values():
            notional = self._margin_notional(pos)
            totals[pos.strategy_id] = round(totals.get(pos.strategy_id, 0.0) + notional, 2)
        return totals

    def currency_concentration_pct(self, snapshot: AccountSnapshot) -> dict[str, float]:
        """Decompose open positions into NET directional single-currency exposure % of equity."""
        if snapshot.equity_usd <= 0:
            return {}
        net_ccy_usd: dict[str, float] = {}
        for pos in self._positions.values():
            spec = get_instrument_spec(pos.symbol)
            margin_usd = self._margin_notional(pos)
            sign = 1.0 if pos.side == OrderSide.BUY else -1.0
            net_ccy_usd[spec.base_currency] = net_ccy_usd.get(spec.base_currency, 0.0) + (sign * margin_usd)
            net_ccy_usd[spec.quote_currency] = net_ccy_usd.get(spec.quote_currency, 0.0) - (sign * margin_usd)
        return {
            ccy: round((abs(usd) / snapshot.equity_usd) * 100.0, 2)
            for ccy, usd in sorted(net_ccy_usd.items(), key=lambda item: abs(item[1]), reverse=True)
            if abs(usd) > 1e-6
        }

    def gross_currency_concentration_pct(self, snapshot: AccountSnapshot) -> dict[str, float]:
        """Decompose open positions into GROSS unsigned currency exposure % of equity."""
        if snapshot.equity_usd <= 0:
            return {}
        ccy_usd: dict[str, float] = {}
        for pos in self._positions.values():
            spec = get_instrument_spec(pos.symbol)
            margin_usd = self._margin_notional(pos)
            ccy_usd[spec.base_currency] = ccy_usd.get(spec.base_currency, 0.0) + margin_usd
            ccy_usd[spec.quote_currency] = ccy_usd.get(spec.quote_currency, 0.0) + margin_usd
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
