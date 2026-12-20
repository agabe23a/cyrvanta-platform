"""Cross-Asset Currency Correlation & Hidden Exposure Shield ("Net Risk Matrix").

Decomposes open positions and any prospective order into net underlying factor/currency risks
(USD, EUR, GBP, JPY, XAU, US_INDICES, CRYPTO, etc.) using real rolling Pearson correlations from
historical OHLCV bars, preventing accidental 3x–4x hidden correlated bets that blow daily limits.
"""

from __future__ import annotations

import numpy as np
from pydantic import BaseModel, Field

from shared.constants.markets import AssetClass, OrderSide, get_instrument_spec
from shared.models.trading import OHLCVBar, Position


class FactorExposureItem(BaseModel):
    factor: str
    net_direction: str  # "LONG" | "SHORT" | "FLAT"
    exposure_pct_of_equity: float
    contributing_symbols: list[str] = Field(default_factory=list)
    concentration_alert: bool = False


class CorrelationPairWarning(BaseModel):
    symbol_a: str
    symbol_b: str
    rolling_correlation: float
    effective_alignment: str  # "SAME_RISK_STACKED" | "PARTIAL_HEDGE" | "INDEPENDENT"
    note: str


class CorrelationShieldReport(BaseModel):
    proposed_symbol: str | None = None
    proposed_side: str | None = None
    open_positions_count: int
    raw_nominal_risk_pct: float
    effective_correlated_risk_pct: float
    recommended_lot_scaling_factor: float = Field(ge=0.25, le=1.0)
    shield_status: str  # "CLEAR" | "ELEVATED_CORRELATION" | "STACKED_RISK_WARNING"
    summary: str
    factor_exposures: list[FactorExposureItem] = Field(default_factory=list)
    pair_warnings: list[CorrelationPairWarning] = Field(default_factory=list)


def _symbol_factor_weights(symbol: str, side: OrderSide) -> dict[str, float]:
    spec = get_instrument_spec(symbol)
    sign = 1.0 if side == OrderSide.BUY else -1.0
    if spec.asset_class == AssetClass.FOREX:
        return {spec.base_currency: sign, spec.quote_currency: -sign}
    if spec.asset_class == AssetClass.COMMODITIES:
        factor = "METALS" if spec.base_currency in ("XAU", "XAG", "XPT", "XPD") else "ENERGY_COMMODITY"
        return {factor: sign, spec.quote_currency: -0.75 * sign}
    if spec.asset_class == AssetClass.INDICES:
        inv = -1.0 if spec.symbol == "VIX" else 1.0
        return {"GLOBAL_EQUITIES": sign * inv}
    return {"DIGITAL_ASSETS": sign, "USD": -0.5 * sign}


def _rolling_corr(bars_a: list[OHLCVBar], bars_b: list[OHLCVBar], lookback: int = 80) -> float:
    """Compute timestamp-aligned rolling Pearson correlation on overlapping returns."""
    if len(bars_a) < 20 or len(bars_b) < 20:
        return 0.0
    map_a = {b.timestamp: b.close for b in bars_a}
    map_b = {b.timestamp: b.close for b in bars_b}
    common_ts = sorted(set(map_a.keys()) & set(map_b.keys()))
    if len(common_ts) >= 20:
        aligned = common_ts[-lookback:]
        a = np.array([map_a[t] for t in aligned], dtype=float)
        b = np.array([map_b[t] for t in aligned], dtype=float)
    else:
        # Fallback only if synthetic datasets use offset clocks (never hides real overlap)
        n = min(len(bars_a), len(bars_b), lookback)
        a = np.array([bar.close for bar in bars_a[-n:]], dtype=float)
        b = np.array([bar.close for bar in bars_b[-n:]], dtype=float)
    ra = np.diff(a) / np.maximum(a[:-1], 1e-9)
    rb = np.diff(b) / np.maximum(b[:-1], 1e-9)
    if len(ra) < 5 or float(np.std(ra)) < 1e-12 or float(np.std(rb)) < 1e-12:
        return 0.0
    val = float(np.corrcoef(ra, rb)[0, 1])
    return round(val if np.isfinite(val) else 0.0, 3)


class CrossAssetCorrelationShield:
    """Evaluates net currency/factor concentration & rolling pairwise correlation across positions."""

    def pairwise_correlations_for_symbol(
        self,
        *,
        target_symbol: str,
        open_positions: list[Position],
        bars_by_symbol: dict[str, list[OHLCVBar]],
        lookback: int = 80,
    ) -> dict[str, float]:
        """Compute rolling return correlations between target_symbol and each open position symbol."""
        sym = target_symbol.upper().replace("/", "")
        target_bars = bars_by_symbol.get(sym, [])
        if len(target_bars) < 20:
            return {}
        out: dict[str, float] = {}
        for pos in open_positions:
            osym = pos.symbol.upper().replace("/", "")
            if osym == sym or osym in out:
                continue
            other_bars = bars_by_symbol.get(osym, [])
            if len(other_bars) >= 20:
                out[osym] = _rolling_corr(target_bars, other_bars, lookback=lookback)
        return out

    def analyze(
        self,
        *,
        open_positions: list[Position],
        equity_usd: float,
        bars_by_symbol: dict[str, list[OHLCVBar]],
        proposed_symbol: str | None = None,
        proposed_side: OrderSide | None = None,
        proposed_risk_pct: float = 1.0,
        max_factor_risk_pct: float = 2.0,
    ) -> CorrelationShieldReport:
        eq = max(10.0, float(equity_usd))
        legs: list[tuple[str, OrderSide, float]] = []

        for pos in open_positions:
            spec = get_instrument_spec(pos.symbol)
            if pos.stop_loss and pos.stop_loss > 0:
                stop_pips = abs(pos.entry_price - pos.stop_loss) / max(spec.pip_size, 1e-9)
                risk_usd = stop_pips * spec.pip_value_per_standard_lot(pos.current_price) * pos.volume_lots
                risk_pct = max(0.15, min(5.0, (risk_usd / eq) * 100.0))
            else:
                risk_pct = 1.0
            legs.append((pos.symbol, pos.side, risk_pct))

        if proposed_symbol and proposed_side is not None:
            legs.append((proposed_symbol.upper().replace("/", ""), proposed_side, float(proposed_risk_pct)))

        factor_net: dict[str, float] = {}
        factor_syms: dict[str, list[str]] = {}
        for sym, side, r_pct in legs:
            for fac, w in _symbol_factor_weights(sym, side).items():
                factor_net[fac] = factor_net.get(fac, 0.0) + w * r_pct
                syms = factor_syms.setdefault(fac, [])
                tag = f"{sym} ({side.value.upper()})"
                if tag not in syms:
                    syms.append(tag)

        factor_items: list[FactorExposureItem] = []
        max_abs_factor = 0.0
        for fac, val in sorted(factor_net.items(), key=lambda kv: abs(kv[1]), reverse=True):
            abs_val = round(abs(val), 2)
            max_abs_factor = max(max_abs_factor, abs_val)
            direction = "LONG" if val > 0.05 else ("SHORT" if val < -0.05 else "FLAT")
            factor_items.append(
                FactorExposureItem(
                    factor=fac,
                    net_direction=direction,
                    exposure_pct_of_equity=abs_val,
                    contributing_symbols=factor_syms.get(fac, []),
                    concentration_alert=abs_val > max_factor_risk_pct,
                )
            )

        # Pairwise rolling correlations across all open + proposed legs
        pair_warnings: list[CorrelationPairWarning] = []
        stacked_pairs = 0
        for i in range(len(legs)):
            for j in range(i + 1, len(legs)):
                sym_a, side_a, _ = legs[i]
                sym_b, side_b, _ = legs[j]
                if sym_a == sym_b:
                    corr = 1.0
                else:
                    corr = _rolling_corr(bars_by_symbol.get(sym_a, []), bars_by_symbol.get(sym_b, []))
                dir_prod = (1.0 if side_a == OrderSide.BUY else -1.0) * (
                    1.0 if side_b == OrderSide.BUY else -1.0
                )
                effective_corr = corr * dir_prod
                if abs(corr) >= 0.55:
                    if effective_corr >= 0.55:
                        alignment = "SAME_RISK_STACKED"
                        stacked_pairs += 1
                        note = (
                            f"{sym_a} ({side_a.value.upper()}) & {sym_b} ({side_b.value.upper()}) "
                            f"move together (r={corr:+.2f}) — stacking duplicate macro exposure."
                        )
                    else:
                        alignment = "PARTIAL_HEDGE"
                        note = (
                            f"{sym_a} & {sym_b} carry offsetting directional correlation (r={corr:+.2f}), "
                            "partially dampening net variance."
                        )
                    pair_warnings.append(
                        CorrelationPairWarning(
                            symbol_a=sym_a,
                            symbol_b=sym_b,
                            rolling_correlation=corr,
                            effective_alignment=alignment,
                            note=note,
                        )
                    )

        raw_risk = round(sum(r for _, _, r in legs), 2)
        # Effective portfolio variance-adjusted risk proxy
        effective_risk = round(max(max_abs_factor, raw_risk * (0.72 + 0.14 * min(stacked_pairs, 3))), 2)

        if max_abs_factor > max_factor_risk_pct * 1.25 or stacked_pairs >= 2:
            status = "STACKED_RISK_WARNING"
            scaling = round(max(0.25, min(0.65, max_factor_risk_pct / max(max_abs_factor, 0.1))), 2)
            summary = (
                f"Hidden correlation stack detected ({max_abs_factor:.2f}% net single-factor risk across "
                f"{stacked_pairs} stacked pair(s)). Recommend scaling lot size to {int(scaling * 100)}%."
            )
        elif max_abs_factor > max_factor_risk_pct or stacked_pairs == 1:
            status = "ELEVATED_CORRELATION"
            scaling = 0.75
            summary = (
                f"Elevated factor concentration ({max_abs_factor:.2f}% net exposure). "
                "Consider trimming lot size to 75% to keep daily drawdown well inside limits."
            )
        else:
            status = "CLEAR"
            scaling = 1.0
            summary = (
                "Portfolio currency & cross-asset exposures are well diversified — "
                "full risk-approved lot sizing permitted (100%)."
            )

        return CorrelationShieldReport(
            proposed_symbol=proposed_symbol.upper().replace("/", "") if proposed_symbol else None,
            proposed_side=proposed_side.value if proposed_side else None,
            open_positions_count=len(open_positions),
            raw_nominal_risk_pct=raw_risk,
            effective_correlated_risk_pct=effective_risk,
            recommended_lot_scaling_factor=scaling,
            shield_status=status,
            summary=summary,
            factor_exposures=factor_items,
            pair_warnings=pair_warnings,
        )
