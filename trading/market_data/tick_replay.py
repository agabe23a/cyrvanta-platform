"""Production Readiness #1: Tick-Level (timestamp,bid,ask) CSV Importer & Variable-Spread Replayer.

Supports real Dukascopy / MetaTrader 5 / TrueFX tick exports (`timestamp,bid,ask[,volume]`) to
quantify true variable-spread distribution, spread-spike frequency, and realistic OHLCV bar
reconstruction with peak intrabar spread preservation.
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime

import numpy as np
from pydantic import BaseModel, Field

from shared.constants.markets import Timeframe, get_instrument_spec
from shared.models.trading import OHLCVBar, Tick
from shared.utilities.time_utils import ensure_utc


class TickReplayReport(BaseModel):
    symbol: str
    ticks_parsed: int
    bars_reconstructed: int
    timeframe: str
    min_spread_pips: float
    median_spread_pips: float
    p95_spread_pips: float
    max_spread_pips: float
    spread_spike_count: int
    spread_cap_pips: float
    estimated_round_turn_spread_cost_usd_per_lot: float
    data_quality_grade: str  # "A+" | "A" | "B" | "DEGRADED"
    notes: list[str] = Field(default_factory=list)


def _parse_ts(raw: str) -> datetime:
    cleaned = raw.strip().replace("Z", "+00:00")
    for fmt in (
        None,
        "%Y.%m.%d %H:%M:%S.%f",
        "%Y.%m.%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            dt = datetime.fromisoformat(cleaned) if fmt is None else datetime.strptime(cleaned, fmt)
            return ensure_utc(dt if dt.tzinfo else dt.replace(tzinfo=UTC))
        except ValueError:
            continue
    raise ValueError(f"Unrecognized tick timestamp format: {raw}")


def parse_tick_csv(csv_text: str, symbol: str) -> list[Tick]:
    """Parse real tick CSV (`timestamp,bid,ask`) into validated chronological Tick records."""
    sym = symbol.upper().replace("/", "")
    spec = get_instrument_spec(sym)
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        raise ValueError("Tick CSV requires a header row: timestamp,bid,ask")

    norm_map = {h.strip().lower(): h for h in reader.fieldnames if h}
    ts_col = norm_map.get("timestamp") or norm_map.get("time") or norm_map.get("datetime")
    bid_col = norm_map.get("bid")
    ask_col = norm_map.get("ask")
    if not (ts_col and bid_col and ask_col):
        raise ValueError("Tick CSV must contain timestamp, bid, and ask columns.")

    ticks: list[Tick] = []
    for row in reader:
        try:
            bid = float(row[bid_col])
            ask = float(row[ask_col])
            if bid <= 0 or ask < bid:
                continue
            ts = _parse_ts(str(row[ts_col]))
            ticks.append(Tick(symbol=sym, timestamp=ts, bid=bid, ask=ask, pip_size=spec.pip_size))
        except (ValueError, KeyError, TypeError):
            continue

    ticks.sort(key=lambda t: t.timestamp)
    if len(ticks) < 10:
        raise ValueError("Tick replay requires at least 10 valid chronological ticks.")
    return ticks


def replay_ticks_to_bars(
    ticks: list[Tick],
    *,
    timeframe: Timeframe = Timeframe.M15,
) -> tuple[list[OHLCVBar], TickReplayReport]:
    """Aggregate raw variable-spread ticks into causal OHLCV bars while measuring spread microstructure."""
    sym = ticks[0].symbol
    spec = get_instrument_spec(sym)
    tf_sec = timeframe.minutes * 60

    spreads = np.array([t.spread_pips for t in ticks], dtype=float)
    buckets: dict[int, list[Tick]] = {}
    for t in ticks:
        epoch = int(t.timestamp.timestamp())
        bucket_epoch = (epoch // tf_sec) * tf_sec
        buckets.setdefault(bucket_epoch, []).append(t)

    bars: list[OHLCVBar] = []
    for b_epoch in sorted(buckets.keys()):
        b_ticks = buckets[b_epoch]
        mids = [t.mid for t in b_ticks]
        max_sp = max(t.spread_pips for t in b_ticks)
        # Stamp bar with bucket CLOSE UTC timestamp to match OHLCVBar & resample_bars_causal contract
        bucket_close_epoch = b_epoch + tf_sec
        bars.append(
            OHLCVBar(
                symbol=sym,
                timeframe=timeframe,
                timestamp=datetime.fromtimestamp(bucket_close_epoch, tz=UTC),
                open=round(mids[0], spec.digits),
                high=round(max(mids), spec.digits),
                low=round(min(mids), spec.digits),
                close=round(mids[-1], spec.digits),
                volume=float(len(b_ticks)),
                spread_pips=round(max_sp, 2),
            )
        )

    med_sp = round(float(np.median(spreads)), 3)
    p95_sp = round(float(np.percentile(spreads, 95)), 3)
    max_sp_all = round(float(np.max(spreads)), 3)
    min_sp_all = round(float(np.min(spreads)), 3)
    spikes = int(np.sum(spreads > spec.default_max_spread_pips))
    spike_ratio = spikes / len(ticks)

    ref_px = ticks[-1].mid
    pip_val = spec.pip_value_per_standard_lot(ref_px)
    est_cost_usd = round(med_sp * pip_val, 2)

    if spike_ratio <= 0.01 and p95_sp <= spec.default_max_spread_pips:
        grade = "A+"
    elif spike_ratio <= 0.05:
        grade = "A"
    elif spike_ratio <= 0.12:
        grade = "B"
    else:
        grade = "DEGRADED"

    notes: list[str] = [
        f"Reconstructed {len(bars)} causal {timeframe.value} bars from {len(ticks)} variable-spread ticks.",
        f"Median spread {med_sp:.2f}p · P95 spread {p95_sp:.2f}p · Peak {max_sp_all:.2f}p.",
    ]
    if spikes > 0:
        notes.append(
            f"{spikes} ticks ({spike_ratio * 100:.1f}%) exceeded {spec.default_max_spread_pips:.1f}p cap — "
            "CYRVANTA Risk Engine would automatically block entries during those spikes."
        )
    else:
        notes.append("Zero spread-cap breaches detected across the entire tick sample.")

    report = TickReplayReport(
        symbol=sym,
        ticks_parsed=len(ticks),
        bars_reconstructed=len(bars),
        timeframe=timeframe.value,
        min_spread_pips=min_sp_all,
        median_spread_pips=med_sp,
        p95_spread_pips=p95_sp,
        max_spread_pips=max_sp_all,
        spread_spike_count=spikes,
        spread_cap_pips=spec.default_max_spread_pips,
        estimated_round_turn_spread_cost_usd_per_lot=est_cost_usd,
        data_quality_grade=grade,
        notes=notes,
    )
    return bars, report
