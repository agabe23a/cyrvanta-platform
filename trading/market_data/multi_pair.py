"""Multi-pair coherent synthetic FX dataset generator for offline development & testing.

Generates mathematically coherent multi-pair Forex series from underlying single-currency
log-factor dynamics so cross-rates (e.g. EURGBP ≈ EURUSD / GBPUSD), correlations, and
currency strength rankings behave realistically. Explicitly marked as demo/synthetic data.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np

from shared.constants.markets import (
    ALL_CANONICAL_FOREX_PAIRS,
    ForexCategory,
    Timeframe,
    get_instrument_spec,
)
from shared.models.trading import OHLCVBar
from shared.utilities.time_utils import ensure_utc


def generate_multi_pair_forex_m15(
    *,
    symbols: list[str] | tuple[str, ...] | None = None,
    num_bars: int = 400,
    seed: int = 101,
    end_time: datetime | None = None,
) -> dict[str, list[OHLCVBar]]:
    """Generate coherent multi-pair M15 bars ending near `end_time` (defaults to recent UTC)."""
    target_symbols = list(symbols or ALL_CANONICAL_FOREX_PAIRS)
    rng = np.random.default_rng(seed)

    # Align final bar close to recent 15-min boundary so data freshness tests behave naturally
    ref_end = ensure_utc(end_time or datetime.now(tz=UTC))
    ref_end = ref_end.replace(minute=(ref_end.minute // 15) * 15, second=0, microsecond=0)

    # Build timestamps backwards skipping weekends
    timestamps: list[datetime] = []
    cur = ref_end
    while len(timestamps) < num_bars:
        if cur.weekday() < 5:
            timestamps.append(cur)
        cur -= timedelta(minutes=15)
    timestamps.reverse()

    # Collect unique currencies involved
    currencies: set[str] = set()
    for sym in target_symbols:
        spec = get_instrument_spec(sym)
        currencies.add(spec.base_currency)
        currencies.add(spec.quote_currency)

    # Generate distinct currency macro-factor paths (log returns) so strength & correlation are real
    # Distinct regime biases give realistic trend, range, and breakout opportunities across pairs
    currency_bias: dict[str, float] = {
        "USD": 0.00004,
        "EUR": 0.00014,
        "GBP": 0.00010,
        "JPY": -0.00015,
        "CHF": 0.00002,
        "CAD": -0.00004,
        "AUD": 0.00008,
        "NZD": -0.00006,
        "TRY": -0.00028,
        "ZAR": -0.00012,
        "MXN": -0.00008,
        "SGD": 0.00003,
        "HKD": 0.00004,
        "PLN": 0.00005,
        "SEK": -0.00005,
        "NOK": -0.00003,
        "THB": -0.00004,
        "CNH": -0.00002,
        "DKK": 0.00014,
    }

    factors: dict[str, np.ndarray] = {}
    t_axis = np.linspace(0.0, 4.0 * np.pi, num_bars)
    for ccy in sorted(currencies):
        drift = currency_bias.get(ccy, 0.0)
        vol = 0.00032 if ccy in ("USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD") else 0.00055
        phase = float(rng.uniform(0.0, 2.0 * np.pi))
        cycle = 0.00008 * np.sin(t_axis + phase)
        shocks = rng.normal(drift, vol, size=num_bars) + cycle
        factors[ccy] = np.cumsum(shocks)

    result: dict[str, list[OHLCVBar]] = {}
    for sym in target_symbols:
        spec = get_instrument_spec(sym)
        # Pair log-return = base factor - quote factor + small idiosyncratic noise
        pair_log = factors[spec.base_currency] - factors[spec.quote_currency]
        pair_log = pair_log - pair_log[0] + rng.normal(0.0, 0.00008, size=num_bars)
        closes = spec.reference_price * np.exp(pair_log)

        base_spread = {
            ForexCategory.MAJOR: 1.0,
            ForexCategory.MINOR: 2.1,
            ForexCategory.EXOTIC: 14.0,
            ForexCategory.NON_FOREX: 2.5,
        }[spec.forex_category]

        bars: list[OHLCVBar] = []
        prev_close = float(closes[0])
        for i, ts in enumerate(timestamps):
            close_px = float(closes[i])
            open_px = prev_close
            step_vol = max(
                abs(close_px - open_px),
                spec.pip_size * (2.5 if spec.forex_category != ForexCategory.EXOTIC else 12.0),
            )
            high_px = max(open_px, close_px) + abs(float(rng.normal(0.0, step_vol * 0.45)))
            low_px = max(spec.pip_size, min(open_px, close_px) - abs(float(rng.normal(0.0, step_vol * 0.45))))
            spread = round(max(0.4, base_spread * float(rng.uniform(0.8, 1.25))), 2)
            bars.append(
                OHLCVBar(
                    symbol=spec.symbol,
                    timeframe=Timeframe.M15,
                    timestamp=ts,
                    open=round(open_px, spec.digits),
                    high=round(high_px, spec.digits),
                    low=round(low_px, spec.digits),
                    close=round(close_px, spec.digits),
                    volume=round(float(rng.uniform(300, 2200)), 1),
                    spread_pips=spread,
                )
            )
            prev_close = close_px

        result[spec.symbol] = bars

    return result
