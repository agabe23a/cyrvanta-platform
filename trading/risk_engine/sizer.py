"""Deterministic fixed-fractional position sizer with adaptive micro-capital ($10+) support."""

from __future__ import annotations

import math
from dataclasses import dataclass

from shared.constants.markets import AccountLotMode, get_instrument_spec


@dataclass(frozen=True)
class PositionSizeResult:
    lots: float  # Standard-lot equivalent (1.0 = 100,000 FX units)
    units: float  # Exact currency/contract units (e.g., 50 units on a $10 nano/cent account)
    risk_usd: float
    risk_pct: float
    stop_loss_pips: float
    notional_exposure_usd: float
    effective_lot_mode: AccountLotMode = AccountLotMode.STANDARD
    guidance: str = ""


class PositionSizer:
    """Calculates safe position sizes so stop-loss risk never exceeds equity risk percentage.

    Adapts seamlessly to any account equity from $10 to institutional balances:
    - On standard equity ($500+), uses standard 0.01 lot increments (1,000 units).
    - On small accounts (e.g. $10–$250) when `adaptive_micro_sizing=True` or in
      `micro`/`cent`/`nano` mode, scales smoothly down to 1-unit (0.00001 standard-lot eq.)
      precision while strictly honoring the exact percentage risk ceiling.
    - When `adaptive_micro_sizing=False` and `account_lot_mode=STANDARD`, strictly enforces
      `spec.min_lot` (0.01) and reports minimum required capital honestly.
    """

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
        account_lot_mode: AccountLotMode = AccountLotMode.STANDARD,
        adaptive_micro_sizing: bool = True,
        account_currency: str = "USD",
        account_to_usd_rate: float = 1.0,
    ) -> PositionSizeResult:
        if equity_usd <= 0:
            return PositionSizeResult(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, account_lot_mode)

        # Normalize non-USD account balances cleanly into USD risk budget via account_to_usd_rate
        fx_rate = float(account_to_usd_rate) if account_to_usd_rate > 0 else 1.0
        eff_equity_usd = equity_usd if account_currency.upper() == "USD" else (equity_usd * fx_rate)

        spec = get_instrument_spec(symbol)
        sl_distance = abs(entry_price - stop_loss)
        sl_pips = sl_distance / spec.pip_size
        if sl_pips <= 0:
            return PositionSizeResult(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, account_lot_mode)

        pip_val_per_lot = spec.pip_value_per_standard_lot(entry_price)
        max_risk_usd = eff_equity_usd * (risk_pct / 100.0)
        risk_per_lot = sl_pips * pip_val_per_lot
        if risk_per_lot <= 0:
            return PositionSizeResult(0.0, 0.0, 0.0, 0.0, round(sl_pips, 2), 0.0, account_lot_mode)

        notional_per_lot_usd = spec.notional_usd_per_standard_lot(entry_price)
        computed_lots = max_risk_usd / risk_per_lot
        if requested_lots is not None:
            computed_lots = min(requested_lots, computed_lots)
        elif max_additional_exposure_usd is not None:
            margin_per_lot = notional_per_lot_usd / leverage
            if margin_per_lot > 0:
                exposure_capped_lots = max(0.0, max_additional_exposure_usd) / margin_per_lot
                computed_lots = min(computed_lots, exposure_capped_lots)

        capped_lots = min(computed_lots, max_position_lots, spec.max_lot)

        # Resolve effective minimum lot & step according to account lot mode / adaptive scaling
        effective_mode = account_lot_mode
        eff_min_lot = min(spec.min_lot, account_lot_mode.min_standard_lot_equivalent)
        eff_step = min(spec.lot_step, account_lot_mode.standard_lot_step_equivalent)
        guidance = ""

        if capped_lots < eff_min_lot and adaptive_micro_sizing and equity_usd >= 1.0:
            # Automatically step down through mini -> cent/micro -> nano (1-unit precision)
            for candidate_mode in (
                AccountLotMode.MINI,
                AccountLotMode.CENT,
                AccountLotMode.NANO,
            ):
                if capped_lots >= candidate_mode.min_standard_lot_equivalent:
                    effective_mode = candidate_mode
                    eff_min_lot = candidate_mode.min_standard_lot_equivalent
                    eff_step = candidate_mode.standard_lot_step_equivalent
                    guidance = (
                        f"Adaptive micro-capital sizing engaged ({candidate_mode.value} mode) "
                        f"for ${equity_usd:.2f} equity; requires cent/nano/unit broker support."
                    )
                    break

        stepped_lots = math.floor((capped_lots / eff_step) + 1e-9) * eff_step
        stepped_lots = round(stepped_lots, 5)

        if stepped_lots < eff_min_lot:
            min_cap_needed = round((eff_min_lot * risk_per_lot) / (risk_pct / 100.0), 2)
            return PositionSizeResult(
                lots=0.0,
                units=0.0,
                risk_usd=0.0,
                risk_pct=0.0,
                stop_loss_pips=round(sl_pips, 2),
                notional_exposure_usd=0.0,
                effective_lot_mode=effective_mode,
                guidance=(
                    f"Account equity ${equity_usd:.2f} below safe minimum (${min_cap_needed:.2f}) "
                    f"for {eff_min_lot} lot at {risk_pct:.2f}% risk and {sl_pips:.1f} pip SL."
                ),
            )

        units = round(stepped_lots * spec.contract_size, 2)
        actual_risk_usd = round(stepped_lots * risk_per_lot, 4)
        actual_risk_pct = round((actual_risk_usd / eff_equity_usd) * 100.0, 4)
        notional_exposure_usd = round((stepped_lots * notional_per_lot_usd) / leverage, 4)

        return PositionSizeResult(
            lots=stepped_lots,
            units=units,
            risk_usd=actual_risk_usd,
            risk_pct=actual_risk_pct,
            stop_loss_pips=round(sl_pips, 2),
            notional_exposure_usd=notional_exposure_usd,
            effective_lot_mode=effective_mode,
            guidance=guidance,
        )
