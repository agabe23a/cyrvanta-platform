"""Deterministic fixed-fractional position sizer."""

from __future__ import annotations

import math
from dataclasses import dataclass

from shared.constants.markets import get_instrument_spec


@dataclass(frozen=True)
class PositionSizeResult:
    lots: float
    risk_usd: float
    risk_pct: float
    stop_loss_pips: float
    notional_exposure_usd: float


class PositionSizer:
    """Calculates lot sizes so stop-loss risk never exceeds the configured equity percentage."""

    def calculate(
        self,
        *,
        symbol: str,
        equity_usd: float,
        entry_price: float,
        stop_loss: float,
        risk_pct: float,
        max_position_lots: float,
        leverage: float = 30.0,
        requested_lots: float | None = None,
        max_additional_exposure_usd: float | None = None,
    ) -> PositionSizeResult:
        if equity_usd <= 0:
            return PositionSizeResult(0.0, 0.0, 0.0, 0.0, 0.0)

        spec = get_instrument_spec(symbol)
        sl_distance = abs(entry_price - stop_loss)
        sl_pips = sl_distance / spec.pip_size
        if sl_pips <= 0:
            return PositionSizeResult(0.0, 0.0, 0.0, 0.0, 0.0)

        pip_val_per_lot = spec.pip_value_per_standard_lot(entry_price)
        max_risk_usd = equity_usd * (risk_pct / 100.0)
        risk_per_lot = sl_pips * pip_val_per_lot
        if risk_per_lot <= 0:
            return PositionSizeResult(0.0, 0.0, 0.0, sl_pips, 0.0)

        computed_lots = max_risk_usd / risk_per_lot
        if requested_lots is not None:
            # Explicit requested lots: keep requested size so downstream risk/exposure checks
            # deterministically reject oversized manual inputs rather than silently altering them.
            computed_lots = min(requested_lots, computed_lots)
        elif max_additional_exposure_usd is not None:
            # Auto-sizing: cap lots to fit cleanly inside remaining exposure headroom.
            margin_per_lot = (spec.contract_size * entry_price) / leverage
            if margin_per_lot > 0:
                exposure_capped_lots = max(0.0, max_additional_exposure_usd) / margin_per_lot
                computed_lots = min(computed_lots, exposure_capped_lots)

        capped_lots = min(computed_lots, max_position_lots, spec.max_lot)
        # Always round DOWN to lot_step so realized risk never exceeds risk_pct
        stepped_lots = math.floor(capped_lots / spec.lot_step) * spec.lot_step
        stepped_lots = round(stepped_lots, 4)

        if stepped_lots < spec.min_lot:
            return PositionSizeResult(0.0, 0.0, 0.0, round(sl_pips, 2), 0.0)

        actual_risk_usd = round(stepped_lots * risk_per_lot, 2)
        actual_risk_pct = round((actual_risk_usd / equity_usd) * 100.0, 4)
        notional_exposure_usd = round((stepped_lots * spec.contract_size * entry_price) / leverage, 2)

        return PositionSizeResult(
            lots=stepped_lots,
            risk_usd=actual_risk_usd,
            risk_pct=actual_risk_pct,
            stop_loss_pips=round(sl_pips, 2),
            notional_exposure_usd=notional_exposure_usd,
        )
