"""Historical market data loading, causal timeframe resampling, and deterministic EUR/USD datasets."""

from __future__ import annotations

import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from shared.constants.markets import AssetClass, Timeframe, get_instrument_spec
from shared.models.trading import OHLCVBar, Tick
from shared.utilities.time_utils import ensure_utc
from trading.market_data.interfaces import MarketDataProvider


def resample_bars_causal(
    bars: list[OHLCVBar],
    target_timeframe: Timeframe,
) -> list[OHLCVBar]:
    """Resample lower-timeframe OHLCV bars to a higher timeframe using strictly closed buckets.

    Each emitted bar's timestamp is the exact close timestamp of the final lower-timeframe bar
    that completes the higher-timeframe bucket, guaranteeing zero look-ahead bias.
    """
    if not bars:
        return []
    symbol = bars[0].symbol
    src_minutes = bars[0].timeframe.minutes
    dst_minutes = target_timeframe.minutes
    if dst_minutes < src_minutes or dst_minutes % src_minutes != 0:
        raise ValueError(
            f"Cannot resample {bars[0].timeframe} -> {target_timeframe}: incompatible timeframes."
        )
    bars_per_bucket = dst_minutes // src_minutes

    # Group strictly by aligned UTC bucket close boundary
    buckets: dict[datetime, list[OHLCVBar]] = {}
    for bar in bars:
        ts = ensure_utc(bar.timestamp)
        # Floor timestamp minus 1 microsecond to assign close-stamped bars cleanly to their bucket
        epoch_minutes = int((ts - timedelta(microseconds=1)).timestamp() // 60)
        bucket_end_minute = ((epoch_minutes // dst_minutes) + 1) * dst_minutes
        bucket_close = datetime.fromtimestamp(bucket_end_minute * 60, tz=UTC)
        buckets.setdefault(bucket_close, []).append(bar)

    result: list[OHLCVBar] = []
    for bucket_close in sorted(buckets.keys()):
        group = buckets[bucket_close]
        # Include only complete higher-timeframe buckets to avoid look-ahead leakage
        if len(group) < bars_per_bucket:
            continue
        result.append(
            OHLCVBar(
                symbol=symbol,
                timeframe=target_timeframe,
                timestamp=bucket_close,
                open=group[0].open,
                high=max(b.high for b in group),
                low=min(b.low for b in group),
                close=group[-1].close,
                volume=round(sum(b.volume for b in group), 2),
                spread_pips=round(float(np.mean([b.spread_pips for b in group])), 3),
            )
        )
    return result


def generate_synthetic_eurusd_m15(
    *,
    num_bars: int = 3200,
    seed: int = 42,
    start_time: datetime | None = None,
    initial_price: float = 1.0850,
) -> list[OHLCVBar]:
    """Generate a realistic, deterministic multi-regime EUR/USD M15 dataset for research & testing.

    Models realistic FX dynamics:
    - Alternating multi-day directional trends (bullish/bearish) and ranging consolidations
    - Intraday pullbacks inside directional H4 waves
    - Session-dependent volatility & bid-ask spread variation (0.8 - 1.8 pips)
    - Explicit note: synthetic deterministic data for engineering validation, never live quotes.
    """
    rng = np.random.default_rng(seed)
    base_start = ensure_utc(start_time or datetime(2025, 1, 6, 0, 15, tzinfo=UTC))

    # Build piecewise regime drifts (in pips per M15 bar) across multi-day segments
    # Segment length ~ 160-320 M15 bars (1.7 to 3.3 trading days)
    regimes: list[tuple[int, float, float]] = [
        (240, 0.35, 3.8),  # Bullish trend
        (160, -0.02, 2.8),  # Consolidation / range
        (260, -0.38, 4.0),  # Bearish trend
        (140, 0.03, 2.6),  # Range
        (280, 0.42, 4.2),  # Strong bullish impulse
        (180, -0.32, 3.9),  # Bearish reversal
        (180, 0.00, 3.0),  # Sideways chop
        (260, 0.36, 3.7),  # Bullish trend (OOS onset)
        (220, -0.40, 4.1),  # Bearish trend (OOS)
        (160, 0.02, 2.7),  # Range (OOS)
        (260, 0.34, 3.6),  # Bullish continuation (OOS)
        (240, -0.36, 3.9),  # Bearish swing (OOS)
    ]

    bars: list[OHLCVBar] = []
    price = initial_price
    pip = 0.0001
    current_ts = base_start

    # Flatten regime schedule
    schedule: list[tuple[float, float]] = []
    while len(schedule) < num_bars:
        for length, drift_pips, vol_pips in regimes:
            for step in range(length):
                # Inject realistic periodic pullback waves inside trends
                wave = (
                    -drift_pips * 1.15 if (abs(drift_pips) > 0.1 and (step % 28) in (10, 11, 12, 13)) else 0.0
                )
                schedule.append((drift_pips + wave, vol_pips))
                if len(schedule) >= num_bars:
                    break
            if len(schedule) >= num_bars:
                break

    for i in range(num_bars):
        # Skip weekends (Sat/Sun) to resemble actual FX market calendar
        while current_ts.weekday() >= 5:
            current_ts += timedelta(minutes=15)

        drift_pips, vol_pips = schedule[i]
        # London/NY session volatility multiplier (07:00 - 17:00 UTC)
        session_mult = 1.25 if 7 <= current_ts.hour <= 17 else 0.72
        sigma = vol_pips * session_mult * pip
        drift = drift_pips * pip

        open_px = price
        body_move = drift + rng.normal(0.0, sigma)
        close_px = max(0.8500, min(1.3500, open_px + body_move))

        wick_up = abs(rng.normal(0.0, sigma * 0.55))
        wick_dn = abs(rng.normal(0.0, sigma * 0.55))
        high_px = max(open_px, close_px) + wick_up
        low_px = min(open_px, close_px) - wick_dn

        # Realistic EUR/USD spread: tighter in London/NY, slightly wider in Asian session
        base_spread = 0.9 if 7 <= current_ts.hour <= 17 else 1.45
        spread_pips = round(max(0.5, base_spread + float(rng.normal(0.0, 0.15))), 2)
        volume = round(float(rng.uniform(450, 2400) * session_mult), 1)

        bars.append(
            OHLCVBar(
                symbol="EURUSD",
                timeframe=Timeframe.M15,
                timestamp=current_ts,
                open=round(open_px, 5),
                high=round(high_px, 5),
                low=round(low_px, 5),
                close=round(close_px, 5),
                volume=volume,
                spread_pips=spread_pips,
            )
        )
        price = close_px
        current_ts += timedelta(minutes=15)

    return bars


def generate_synthetic_bars_for_symbol(
    symbol: str,
    *,
    num_bars: int = 2400,
    seed: int = 42,
    start_time: datetime | None = None,
) -> list[OHLCVBar]:
    """Generate deterministic symbol-specific M15 synthetic bars honoring InstrumentSpec.

    Never substitutes EURUSD prices for other instruments (Foundation 4).
    """
    sym = symbol.upper().replace("/", "")
    if sym == "EURUSD":
        return generate_synthetic_eurusd_m15(num_bars=num_bars, seed=seed, start_time=start_time)

    spec = get_instrument_spec(sym)
    sym_seed = (seed * 31 + sum(ord(ch) * (i + 1) for i, ch in enumerate(sym))) % (2**31 - 1)
    rng = np.random.default_rng(sym_seed)
    base_start = ensure_utc(start_time or datetime(2025, 1, 6, 0, 15, tzinfo=UTC))

    is_crypto = spec.asset_class == AssetClass.DIGITAL_ASSETS
    price = spec.reference_price if spec.reference_price > 0 else 1.0
    pip = spec.pip_size
    # Calibrate per-bar volatility realistically in pips (~0.03% - 0.12% of reference price)
    base_vol_pips = max(2.0, round((price * (0.0012 if is_crypto else 0.00045)) / max(pip, 1e-9), 2))
    drift_unit = max(0.25, round(base_vol_pips * 0.10, 3))

    regimes: list[tuple[int, float, float]] = [
        (220, drift_unit, base_vol_pips),
        (150, -drift_unit * 0.05, base_vol_pips * 0.72),
        (240, -drift_unit * 1.05, base_vol_pips * 1.05),
        (140, drift_unit * 0.06, base_vol_pips * 0.70),
        (260, drift_unit * 1.15, base_vol_pips * 1.10),
        (180, -drift_unit * 0.90, base_vol_pips * 0.98),
        (170, 0.0, base_vol_pips * 0.75),
        (250, drift_unit * 1.02, base_vol_pips * 0.96),
        (210, -drift_unit * 1.08, base_vol_pips * 1.04),
        (160, drift_unit * 0.04, base_vol_pips * 0.72),
    ]

    schedule: list[tuple[float, float]] = []
    while len(schedule) < num_bars:
        for length, drift_p, vol_p in regimes:
            for step in range(length):
                wave = (
                    -drift_p * 1.12
                    if (abs(drift_p) > drift_unit * 0.25 and (step % 28) in (10, 11, 12, 13))
                    else 0.0
                )
                schedule.append((drift_p + wave, vol_p))
                if len(schedule) >= num_bars:
                    break
            if len(schedule) >= num_bars:
                break

    min_floor = max(pip * 10.0, spec.reference_price * 0.35)
    max_ceil = spec.reference_price * 2.50
    base_spread_active = max(0.3, round(spec.default_max_spread_pips * 0.30, 2))
    base_spread_quiet = max(0.5, round(spec.default_max_spread_pips * 0.48, 2))

    bars: list[OHLCVBar] = []
    current_ts = base_start
    for i in range(num_bars):
        if not is_crypto:
            while current_ts.weekday() >= 5:
                current_ts += timedelta(minutes=15)

        drift_p, vol_p = schedule[i]
        session_mult = 1.0 if is_crypto else (1.22 if 7 <= current_ts.hour <= 17 else 0.75)
        sigma = vol_p * session_mult * pip
        drift = drift_p * pip

        open_px = price
        close_px = max(min_floor, min(max_ceil, open_px + drift + float(rng.normal(0.0, sigma))))
        wick_up = abs(float(rng.normal(0.0, sigma * 0.55)))
        wick_dn = abs(float(rng.normal(0.0, sigma * 0.55)))
        high_px = max(open_px, close_px) + wick_up
        low_px = max(min_floor * 0.5, min(open_px, close_px) - wick_dn)

        base_sp = base_spread_active if (is_crypto or 7 <= current_ts.hour <= 17) else base_spread_quiet
        spread_pips = round(max(0.2, base_sp + float(rng.normal(0.0, max(0.1, base_sp * 0.12)))), 2)
        volume = round(float(rng.uniform(450, 2400) * session_mult), 1)

        bars.append(
            OHLCVBar(
                symbol=sym,
                timeframe=Timeframe.M15,
                timestamp=current_ts,
                open=round(open_px, spec.digits),
                high=round(high_px, spec.digits),
                low=round(low_px, spec.digits),
                close=round(close_px, spec.digits),
                volume=volume,
                spread_pips=spread_pips,
            )
        )
        price = close_px
        current_ts += timedelta(minutes=15)

    return bars


def bars_to_dataframe(bars: list[OHLCVBar]) -> pd.DataFrame:
    """Convert OHLCVBar list to an indexed Pandas DataFrame."""
    records = [
        {
            "timestamp": b.timestamp,
            "open": b.open,
            "high": b.high,
            "low": b.low,
            "close": b.close,
            "volume": b.volume,
            "spread_pips": b.spread_pips,
        }
        for b in bars
    ]
    df = pd.DataFrame(records)
    if not df.empty:
        df = df.set_index("timestamp")
    return df


class HistoricalDataStore(MarketDataProvider):
    """In-memory and CSV-backed historical data store supporting M15 & H4 retrieval."""

    def __init__(self) -> None:
        self._bars: dict[tuple[str, Timeframe], list[OHLCVBar]] = {}

    def put_bars(self, bars: list[OHLCVBar]) -> None:
        if not bars:
            return
        key = (bars[0].symbol, bars[0].timeframe)
        self._bars[key] = sorted(bars, key=lambda b: b.timestamp)

    def save_csv(self, symbol: str, timeframe: Timeframe, path: Path) -> Path:
        bars = self.get_bars(symbol, timeframe, limit=10_000_000)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["timestamp", "open", "high", "low", "close", "volume", "spread_pips"])
            for b in bars:
                writer.writerow(
                    [b.timestamp.isoformat(), b.open, b.high, b.low, b.close, b.volume, b.spread_pips]
                )
        return path

    def load_csv(self, symbol: str, timeframe: Timeframe, path: Path) -> list[OHLCVBar]:
        loaded: list[OHLCVBar] = []
        with path.open("r", newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                loaded.append(
                    OHLCVBar(
                        symbol=symbol,
                        timeframe=timeframe,
                        timestamp=datetime.fromisoformat(row["timestamp"]),
                        open=float(row["open"]),
                        high=float(row["high"]),
                        low=float(row["low"]),
                        close=float(row["close"]),
                        volume=float(row.get("volume", 0.0)),
                        spread_pips=float(row.get("spread_pips", 1.0)),
                    )
                )
        self.put_bars(loaded)
        return loaded

    def get_bars(
        self,
        symbol: str,
        timeframe: Timeframe,
        limit: int = 200,
        end_time: datetime | None = None,
    ) -> list[OHLCVBar]:
        sym = symbol.upper().replace("/", "")
        bars = self._bars.get((sym, timeframe), [])
        if end_time is not None:
            cutoff = ensure_utc(end_time)
            bars = [b for b in bars if b.timestamp <= cutoff]
        return bars[-limit:] if limit > 0 else bars

    def get_latest_tick(self, symbol: str) -> Tick:
        sym = symbol.upper().replace("/", "")
        m15 = self._bars.get((sym, Timeframe.M15), [])
        if not m15:
            raise KeyError(f"No historical bars stored for {sym}")
        last = m15[-1]
        spec = get_instrument_spec(sym)
        half_spread = (last.spread_pips * spec.pip_size) / 2.0
        return Tick(
            symbol=sym,
            timestamp=last.timestamp,
            bid=round(last.close - half_spread, spec.digits),
            ask=round(last.close + half_spread, spec.digits),
            pip_size=spec.pip_size,
        )
