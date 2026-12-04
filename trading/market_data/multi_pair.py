"""Multi-asset coherent synthetic dataset generator (112 global instruments) for Demo & CI.

Generates mathematically coherent multi-asset M15 bar series from underlying currency,
precious-metal, equity-index, and digital-asset risk factors so cross-rates, correlations,
H4 trend regimes, and currency strength rankings behave realistically with ZERO insufficient_data.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np

from shared.constants.markets import (
    ALL_GLOBAL_INSTRUMENTS,
    AssetClass,
    ForexCategory,
    Timeframe,
    get_instrument_spec,
)
from shared.models.trading import OHLCVBar
from shared.utilities.time_utils import ensure_utc

# Process-level deterministic template cache: (symbols_tuple, num_bars, seed, bucket_iso) -> bars
_MULTI_ASSET_CACHE: dict[tuple[tuple[str, ...], int, int, str], dict[str, list[OHLCVBar]]] = {}


def generate_multi_pair_forex_m15(
    *,
    symbols: list[str] | tuple[str, ...] | None = None,
    num_bars: int = 1040,
    seed: int = 101,
    end_time: datetime | None = None,
) -> dict[str, list[OHLCVBar]]:
    """Generate coherent multi-asset M15 bars ending near `end_time` (defaults to current 15m UTC).

    Defaults to 1,040 M15 bars (~65 H4 bars) so H4 EMA50/ADX14 & M15 indicators NEVER hit
    insufficient_data on any pair, commodity, index, or crypto instrument.
    """
    target_symbols = tuple(symbols or ALL_GLOBAL_INSTRUMENTS)
    ref_end = ensure_utc(end_time or datetime.now(tz=UTC))
    ref_end = ref_end.replace(minute=(ref_end.minute // 15) * 15, second=0, microsecond=0)
    cache_key = (target_symbols, int(num_bars), int(seed), ref_end.isoformat())
    cached = _MULTI_ASSET_CACHE.get(cache_key)
    if cached is not None:
        return {sym: list(bars) for sym, bars in cached.items()}

    rng = np.random.default_rng(seed)

    # Build timestamps backwards skipping weekends (clean continuity for FX/indices/commodities)
    timestamps: list[datetime] = []
    cur = ref_end
    while len(timestamps) < num_bars:
        if cur.weekday() < 5:
            timestamps.append(cur)
        cur -= timedelta(minutes=15)
    timestamps.reverse()

    # Collect unique underlying factors (currencies + asset risk betas)
    currencies: set[str] = {"RISK_ON", "GOLD_FACTOR", "ENERGY_FACTOR", "CRYPTO_BETA"}
    for sym in target_symbols:
        spec = get_instrument_spec(sym)
        currencies.add(spec.base_currency)
        currencies.add(spec.quote_currency)

    # Distinct macro drifts so live scanner surfaces genuine trends, ranges, breakouts & pullbacks
    factor_bias: dict[str, float] = {
        "USD": 0.00003,
        "EUR": 0.00012,
        "GBP": 0.00011,
        "JPY": -0.00014,
        "CHF": 0.00004,
        "CAD": -0.00005,
        "AUD": 0.00009,
        "NZD": -0.00007,
        "TRY": -0.00024,
        "ZAR": -0.00010,
        "MXN": -0.00006,
        "SGD": 0.00004,
        "HKD": 0.00003,
        "PLN": 0.00005,
        "SEK": -0.00005,
        "NOK": -0.00003,
        "THB": -0.00004,
        "CNH": -0.00002,
        "DKK": 0.00012,
        "CZK": 0.00004,
        "HUF": -0.00006,
        "XAU": 0.00015,
        "XAG": 0.00018,
        "XPT": 0.00006,
        "XPD": -0.00005,
        "WTI": 0.00008,
        "BRN": 0.00008,
        "NGAS": -0.00010,
        "RISK_ON": 0.00011,
        "GOLD_FACTOR": 0.00012,
        "ENERGY_FACTOR": 0.00005,
        "CRYPTO_BETA": 0.00022,
    }

    factors: dict[str, np.ndarray] = {}
    t_axis = np.linspace(0.0, 6.0 * np.pi, num_bars)
    for key in sorted(currencies):
        drift = factor_bias.get(key, 0.00002)
        if key == "CRYPTO_BETA":
            vol = 0.0014
        elif key in ("RISK_ON", "GOLD_FACTOR", "ENERGY_FACTOR"):
            vol = 0.00065
        elif key in ("USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD"):
            vol = 0.00034
        else:
            vol = 0.00052
        phase = float(rng.uniform(0.0, 2.0 * np.pi))
        cycle = 0.00010 * np.sin(t_axis + phase)
        shocks = rng.normal(drift, vol, size=num_bars) + cycle
        factors[key] = np.cumsum(shocks)

    result: dict[str, list[OHLCVBar]] = {}
    for sym in target_symbols:
        spec = get_instrument_spec(sym)
        if spec.asset_class == AssetClass.FOREX:
            pair_log = factors[spec.base_currency] - factors[spec.quote_currency]
            idio_vol = 0.00008
        elif spec.asset_class == AssetClass.COMMODITIES:
            macro = (
                factors["GOLD_FACTOR"]
                if spec.base_currency in ("XAU", "XAG", "XPT", "XPD")
                else factors["ENERGY_FACTOR"]
            )
            pair_log = 0.65 * macro + 0.35 * factors[spec.base_currency] - 0.5 * factors[spec.quote_currency]
            idio_vol = 0.00025
        elif spec.asset_class == AssetClass.INDICES:
            inv = -1.0 if spec.symbol == "VIX" else 1.0
            pair_log = inv * (0.75 * factors["RISK_ON"] + 0.25 * factors[spec.base_currency])
            idio_vol = 0.00022
        else:  # DIGITAL_ASSETS
            pair_log = 0.72 * factors["CRYPTO_BETA"] + 0.28 * factors[spec.base_currency]
            idio_vol = 0.00065

        pair_log = pair_log - pair_log[0] + np.cumsum(rng.normal(0.0, idio_vol, size=num_bars))
        closes = spec.reference_price * np.exp(pair_log)

        # Keep realistic spreads strictly below spec.default_max_spread_pips so valid feeds pass
        base_spread = min(
            spec.default_max_spread_pips * 0.42,
            {
                ForexCategory.MAJOR: 1.0,
                ForexCategory.MINOR: 2.0,
                ForexCategory.EXOTIC: 8.5,
                ForexCategory.NON_FOREX: max(1.2, spec.default_max_spread_pips * 0.38),
            }[spec.forex_category],
        )

        # Vectorized OHLC generation for speed across 112 instruments
        opens = np.empty(num_bars, dtype=float)
        opens[0] = closes[0]
        opens[1:] = closes[:-1]
        min_step = spec.pip_size * (
            2.4
            if spec.forex_category in (ForexCategory.MAJOR, ForexCategory.MINOR)
            else max(3.0, base_spread * 0.65)
        )
        step_vol = np.maximum(np.abs(closes - opens), min_step)
        hi_wick = np.abs(rng.normal(0.0, 0.45, size=num_bars)) * step_vol
        lo_wick = np.abs(rng.normal(0.0, 0.45, size=num_bars)) * step_vol
        highs = np.maximum(opens, closes) + hi_wick
        lows = np.maximum(spec.pip_size, np.minimum(opens, closes) - lo_wick)
        spreads = np.clip(
            base_spread * rng.uniform(0.78, 1.18, size=num_bars),
            0.2,
            spec.default_max_spread_pips * 0.85,
        )
        vols = rng.uniform(350.0, 2800.0, size=num_bars)

        digits = spec.digits
        symbol_str = spec.symbol
        bars = [
            OHLCVBar.model_construct(
                symbol=symbol_str,
                timeframe=Timeframe.M15,
                timestamp=timestamps[i],
                open=round(float(opens[i]), digits),
                high=round(float(highs[i]), digits),
                low=round(float(lows[i]), digits),
                close=round(float(closes[i]), digits),
                volume=round(float(vols[i]), 1),
                spread_pips=round(float(spreads[i]), 2),
            )
            for i in range(num_bars)
        ]
        result[symbol_str] = bars

    # Keep cache bounded to 4 entries max
    if len(_MULTI_ASSET_CACHE) >= 4:
        _MULTI_ASSET_CACHE.clear()
    _MULTI_ASSET_CACHE[cache_key] = result
    return {sym: list(bars) for sym, bars in result.items()}
