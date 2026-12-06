"""Market data integrity validation, spread monitoring, and stale-data detection."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from datetime import datetime

from shared.constants.markets import Timeframe, get_instrument_spec
from shared.models.trading import OHLCVBar, Tick
from shared.utilities.exceptions import DataValidationError, StaleDataError
from shared.utilities.time_utils import ensure_utc, utc_now


@dataclass(frozen=True)
class DataValidationSummary:
    symbol: str
    bar_count: int
    gaps_detected: int
    max_spread_pips: float
    latest_timestamp: datetime | None
    is_valid: bool


class SpreadMonitor:
    """Tracks rolling bid-ask spreads in pips and flags spread anomalies."""

    def __init__(self, window_size: int = 50, max_spread_pips: float = 3.0) -> None:
        self._window_size = window_size
        self._max_spread_pips = max_spread_pips
        self._history: dict[str, deque[float]] = {}

    def record(self, tick: Tick) -> float:
        buf = self._history.setdefault(tick.symbol, deque(maxlen=self._window_size))
        spread = tick.spread_pips
        buf.append(spread)
        return spread

    def average_spread_pips(self, symbol: str) -> float:
        buf = self._history.get(symbol.upper().replace("/", ""))
        if not buf:
            return 0.0
        return sum(buf) / len(buf)

    def is_spread_acceptable(self, tick: Tick, max_spread_pips: float | None = None) -> bool:
        limit = max_spread_pips if max_spread_pips is not None else self._max_spread_pips
        return tick.spread_pips <= limit


class DataValidator:
    """Validates ticks and OHLCV bar series for freshness, continuity, and sanity."""

    def __init__(
        self,
        max_data_age_seconds: int = 60,
        max_spread_pips: float = 3.0,
        max_single_bar_move_pct: float = 5.0,
    ) -> None:
        self.max_data_age_seconds = max_data_age_seconds
        self.max_spread_pips = max_spread_pips
        self.max_single_bar_move_pct = max_single_bar_move_pct

    def validate_tick(
        self,
        tick: Tick,
        *,
        now: datetime | None = None,
        max_age_seconds: int | None = None,
        max_spread_pips: float | None = None,
    ) -> None:
        """Raise StaleDataError or DataValidationError if tick is stale or malformed."""
        ref_now = ensure_utc(now) if now is not None else utc_now()
        age_limit = max_age_seconds if max_age_seconds is not None else self.max_data_age_seconds
        age_seconds = (ref_now - ensure_utc(tick.timestamp)).total_seconds()

        if age_seconds < -5.0:
            raise DataValidationError(
                f"Tick timestamp for {tick.symbol} is in the future ({age_seconds:.1f}s).",
                details={"symbol": tick.symbol, "age_seconds": age_seconds},
            )
        if age_seconds > age_limit:
            raise StaleDataError(
                f"Market data for {tick.symbol} is stale ({age_seconds:.1f}s > {age_limit}s).",
                details={
                    "symbol": tick.symbol,
                    "age_seconds": round(age_seconds, 2),
                    "max_age_seconds": age_limit,
                },
            )

        spec = get_instrument_spec(tick.symbol)
        spread_limit = (
            max_spread_pips
            if max_spread_pips is not None
            else min(self.max_spread_pips, spec.default_max_spread_pips)
        )
        if tick.spread_pips > spread_limit:
            raise DataValidationError(
                f"Spread for {tick.symbol} ({tick.spread_pips:.2f} pips) exceeds "
                f"limit ({spread_limit:.2f} pips).",
                details={
                    "symbol": tick.symbol,
                    "spread_pips": round(tick.spread_pips, 3),
                    "max_spread_pips": spread_limit,
                },
            )

    def validate_bars(
        self,
        bars: list[OHLCVBar],
        *,
        expected_timeframe: Timeframe | None = None,
        check_freshness_against: datetime | None = None,
    ) -> DataValidationSummary:
        """Validate chronological ordering, uniqueness, price continuity, and optional freshness."""
        if not bars:
            raise DataValidationError("Bar sequence is empty.")

        symbol = bars[0].symbol
        expected_minutes = (expected_timeframe or bars[0].timeframe).minutes
        gaps = 0
        max_spread = 0.0

        prev_bar: OHLCVBar | None = None
        for idx, bar in enumerate(bars):
            if bar.symbol != symbol:
                raise DataValidationError(
                    f"Mixed symbols in bar sequence at index {idx}: {bar.symbol} != {symbol}"
                )
            if expected_timeframe and bar.timeframe != expected_timeframe:
                raise DataValidationError(
                    f"Bar timeframe mismatch at index {idx}: {bar.timeframe} != {expected_timeframe}"
                )

            ohlc_vals = (bar.open, bar.high, bar.low, bar.close)
            if any((not math.isfinite(v)) or v <= 0.0 for v in ohlc_vals):
                raise DataValidationError(
                    f"Non-positive or non-finite OHLC price at index {idx} ({bar.timestamp}).",
                    details={"symbol": symbol, "index": idx},
                )
            if (
                bar.high < max(bar.open, bar.close)
                or bar.low > min(bar.open, bar.close)
                or bar.high < bar.low
            ):
                raise DataValidationError(
                    f"Inconsistent OHLC high/low envelope at index {idx} ({bar.timestamp}).",
                    details={"symbol": symbol, "index": idx},
                )

            max_spread = max(max_spread, bar.spread_pips)

            if prev_bar is not None:
                delta_sec = (bar.timestamp - prev_bar.timestamp).total_seconds()
                if delta_sec <= 0:
                    raise DataValidationError(
                        f"Non-increasing timestamp at index {idx}: {bar.timestamp} <= {prev_bar.timestamp}"
                    )
                # Detect unexpected intraday gaps (ignoring standard weekend closures >= 36h)
                expected_sec = expected_minutes * 60
                if expected_sec * 1.5 < delta_sec < 36 * 3600:
                    gaps += 1

                if prev_bar.close <= 0.0:
                    raise DataValidationError(
                        f"Non-positive reference close at index {idx - 1}.",
                        details={"symbol": symbol, "index": idx - 1},
                    )
                pct_move = abs(bar.close - prev_bar.close) / prev_bar.close * 100.0
                if pct_move > self.max_single_bar_move_pct:
                    raise DataValidationError(
                        f"Implausible single-bar price jump ({pct_move:.2f}%) at {bar.timestamp}",
                        details={"symbol": symbol, "index": idx, "pct_move": round(pct_move, 3)},
                    )
            prev_bar = bar

        latest = bars[-1]
        if check_freshness_against is not None:
            ref_now = ensure_utc(check_freshness_against)
            max_bar_age = expected_minutes * 60 + self.max_data_age_seconds
            age = (ref_now - latest.timestamp).total_seconds()
            if age > max_bar_age:
                raise StaleDataError(
                    f"Latest {latest.timeframe} bar for {symbol} is stale ({age:.1f}s > {max_bar_age}s).",
                    details={"symbol": symbol, "age_seconds": round(age, 2)},
                )

        return DataValidationSummary(
            symbol=symbol,
            bar_count=len(bars),
            gaps_detected=gaps,
            max_spread_pips=round(max_spread, 3),
            latest_timestamp=latest.timestamp,
            is_valid=True,
        )
