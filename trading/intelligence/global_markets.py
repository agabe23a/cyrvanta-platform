"""Global Market Intelligence: Sessions, Currency Strength, Heatmap, Correlations & Liquidity Watch."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np
import pandas as pd

from shared.constants.markets import (
    MAJOR_PAIRS,
    MarketRegime,
    get_instrument_spec,
)
from shared.models.trading import OHLCVBar, Position, Tick
from shared.utilities.time_utils import ensure_utc, utc_now

_SESSIONS = (
    ("Sydney", "Australia/Sydney", 7, 16),
    ("Tokyo", "Asia/Tokyo", 9, 18),
    ("London", "Europe/London", 8, 17),
    ("New York", "America/New_York", 8, 17),
)

_MAJOR_CURRENCIES = ("USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD")


def get_global_trading_sessions(
    *,
    now: datetime | None = None,
    user_timezone: str = "UTC",
) -> dict[str, Any]:
    """Compute DST-aware Sydney, Tokyo, London, New York session statuses, overlaps & countdowns."""
    ref_utc = ensure_utc(now) if now is not None else utc_now()
    try:
        display_tz = ZoneInfo(user_timezone)
        tz_label = user_timezone
    except (ZoneInfoNotFoundError, KeyError):
        display_tz = ZoneInfo("UTC")
        tz_label = "UTC"

    sessions_out: list[dict[str, Any]] = []
    open_names: list[str] = []

    for name, tz_name, open_h, close_h in _SESSIONS:
        local_tz = ZoneInfo(tz_name)
        local_now = ref_utc.astimezone(local_tz)
        weekday = local_now.weekday()

        # FX weekend closure: Saturday & early Sunday in local venue time
        is_weekday = weekday < 5
        today_open = local_now.replace(hour=open_h, minute=0, second=0, microsecond=0)
        today_close = local_now.replace(hour=close_h, minute=0, second=0, microsecond=0)

        is_open = is_weekday and (today_open <= local_now < today_close)
        if is_open:
            open_names.append(name)
            countdown_sec = int((today_close - local_now).total_seconds())
            next_event = "closes_in"
            next_event_dt = today_close
        else:
            next_open = (
                today_open if (is_weekday and local_now < today_open) else today_open + timedelta(days=1)
            )
            while next_open.weekday() >= 5:
                next_open += timedelta(days=1)
            countdown_sec = int((next_open - local_now).total_seconds())
            next_event = "opens_in"
            next_event_dt = next_open

        sessions_out.append(
            {
                "name": name,
                "venue_timezone": tz_name,
                "is_open": is_open,
                "status": "open" if is_open else "closed",
                "next_event": next_event,
                "countdown_seconds": max(0, countdown_sec),
                "open_local_display": today_open.astimezone(display_tz).strftime("%H:%M %Z"),
                "close_local_display": today_close.astimezone(display_tz).strftime("%H:%M %Z"),
                "next_event_iso": next_event_dt.astimezone(display_tz).isoformat(),
            }
        )

    overlaps: list[str] = []
    if "Sydney" in open_names and "Tokyo" in open_names:
        overlaps.append("Sydney–Tokyo")
    if "Tokyo" in open_names and "London" in open_names:
        overlaps.append("Tokyo–London")
    if "London" in open_names and "New York" in open_names:
        overlaps.append("London–New York (Peak Liquidity)")

    return {
        "timestamp_utc": ref_utc.isoformat(),
        "display_timezone": tz_label,
        "local_time": ref_utc.astimezone(display_tz).isoformat(),
        "active_sessions": open_names,
        "active_overlaps": overlaps,
        "sessions": sessions_out,
    }


def compute_currency_strength_matrix(
    bars_by_symbol: dict[str, list[OHLCVBar]],
    *,
    lookback_bars: int = 24,
) -> dict[str, Any]:
    """Calculate relative currency strength (0–100) and historical change across major FX currencies."""
    period = max(4, lookback_bars)
    current_scores: dict[str, list[float]] = {c: [] for c in _MAJOR_CURRENCIES}
    prior_scores: dict[str, list[float]] = {c: [] for c in _MAJOR_CURRENCIES}

    for sym, bars in bars_by_symbol.items():
        if len(bars) < period + 2:
            continue
        spec = get_instrument_spec(sym)
        if spec.base_currency not in current_scores or spec.quote_currency not in current_scores:
            continue
        ret_now = (bars[-1].close - bars[-period].close) / bars[-period].close * 100.0
        current_scores[spec.base_currency].append(ret_now)
        current_scores[spec.quote_currency].append(-ret_now)

        if len(bars) >= period * 2 + 2:
            ret_prev = (bars[-period].close - bars[-period * 2].close) / bars[-period * 2].close * 100.0
            prior_scores[spec.base_currency].append(ret_prev)
            prior_scores[spec.quote_currency].append(-ret_prev)

    raw_now = {c: float(np.mean(vals)) if vals else 0.0 for c, vals in current_scores.items()}
    raw_prev = {c: float(np.mean(vals)) if vals else 0.0 for c, vals in prior_scores.items()}

    vals = list(raw_now.values())
    vmin, vmax = (min(vals), max(vals)) if vals else (0.0, 0.0)
    span = vmax - vmin

    entries: list[dict[str, Any]] = []
    for c in _MAJOR_CURRENCIES:
        norm = round(((raw_now[c] - vmin) / span) * 100.0, 1) if span > 1e-9 else 50.0
        entries.append(
            {
                "currency": c,
                "strength_score": norm,
                "raw_return_pct": round(raw_now[c], 4),
                "change_vs_prior_pct": round(raw_now[c] - raw_prev[c], 4),
                "pairs_sampled": len(current_scores[c]),
            }
        )

    entries.sort(key=lambda x: x["strength_score"], reverse=True)
    return {
        "lookback_bars": period,
        "strongest": entries[0]["currency"] if entries else None,
        "weakest": entries[-1]["currency"] if entries else None,
        "currencies": entries,
    }


def compute_market_heatmap(
    bars_by_symbol: dict[str, list[OHLCVBar]],
    *,
    lookback_bars: int = 24,
    symbols_filter: list[str] | None = None,
) -> dict[str, Any]:
    """Compute multi-pair heatmap: return %, volatility %, market regime & spread."""
    allowed = {s.upper().replace("/", "") for s in symbols_filter} if symbols_filter else None
    tiles: list[dict[str, Any]] = []

    for sym, bars in bars_by_symbol.items():
        if allowed is not None and sym not in allowed:
            continue
        if len(bars) < max(20, lookback_bars):
            continue
        spec = get_instrument_spec(sym)
        latest = bars[-1]
        ref = bars[-lookback_bars]
        change_pct = ((latest.close - ref.close) / ref.close) * 100.0
        ranges = [(b.high - b.low) / b.close * 100.0 for b in bars[-14:]]
        vol_pct = float(np.mean(ranges))

        closes = np.array([b.close for b in bars[-30:]], dtype=float)
        fast_ma = float(np.mean(closes[-8:]))
        slow_ma = float(np.mean(closes[-21:]))
        if fast_ma > slow_ma * 1.0005:
            regime = MarketRegime.TRENDING_BULLISH.value
        elif fast_ma < slow_ma * 0.9995:
            regime = MarketRegime.TRENDING_BEARISH.value
        else:
            regime = MarketRegime.RANGING.value

        tiles.append(
            {
                "symbol": sym,
                "category": spec.forex_category.value,
                "price": latest.close,
                "change_pct": round(change_pct, 3),
                "volatility_pct": round(vol_pct, 4),
                "spread_pips": latest.spread_pips,
                "regime": regime,
                "timestamp": latest.timestamp.isoformat(),
            }
        )

    tiles.sort(key=lambda t: abs(t["change_pct"]), reverse=True)
    return {
        "lookback_bars": lookback_bars,
        "count": len(tiles),
        "tiles": tiles,
    }


def compute_correlation_observatory(
    bars_by_symbol: dict[str, list[OHLCVBar]],
    *,
    symbols: list[str] | None = None,
    window: int = 60,
    open_positions: list[Position] | None = None,
) -> dict[str, Any]:
    """Compute rolling Pearson return correlations and detect correlated portfolio overlap."""
    target = list(symbols or [s for s in MAJOR_PAIRS if s in bars_by_symbol])
    returns_map: dict[str, pd.Series] = {}
    for sym in target:
        bars = bars_by_symbol.get(sym, [])
        if len(bars) < window + 2:
            continue
        # Timestamp-index closes so rolling correlation aligns identical UTC timestamps
        series = pd.Series(
            [b.close for b in bars[-window - 5 :]],
            index=[b.timestamp for b in bars[-window - 5 :]],
        )
        series = series[~series.index.duplicated(keep="last")].sort_index()
        returns_map[sym] = series.pct_change().dropna()

    if len(returns_map) < 2:
        return {"window": window, "symbols": list(returns_map.keys()), "matrix": {}, "alerts": []}

    df = pd.DataFrame(returns_map).dropna()
    corr_df = df.corr()
    matrix: dict[str, dict[str, float]] = {}
    high_pairs: list[dict[str, Any]] = []
    syms = list(corr_df.columns)

    for i, s1 in enumerate(syms):
        matrix[s1] = {}
        for j, s2 in enumerate(syms):
            val = round(float(corr_df.iloc[i, j]), 3)
            matrix[s1][s2] = val
            if j > i and abs(val) >= 0.75:
                high_pairs.append(
                    {
                        "pair_a": s1,
                        "pair_b": s2,
                        "correlation": val,
                        "relationship": "strong_positive" if val > 0 else "strong_negative",
                    }
                )

    portfolio_warnings: list[str] = []
    open_syms = {p.symbol for p in (open_positions or [])}
    for hp in high_pairs:
        if hp["pair_a"] in open_syms and hp["pair_b"] in open_syms:
            portfolio_warnings.append(
                f"Correlated open positions detected: {hp['pair_a']} & {hp['pair_b']} "
                f"(r={hp['correlation']:+.2f})."
            )

    return {
        "window": window,
        "symbols": syms,
        "matrix": matrix,
        "high_correlation_pairs": high_pairs,
        "portfolio_overlap_warnings": portfolio_warnings,
    }


def compute_liquidity_watch(
    ticks_by_symbol: dict[str, Tick],
    bars_by_symbol: dict[str, list[OHLCVBar]],
) -> dict[str, Any]:
    """Monitor broker-specific spreads and liquidity deterioration (never centralized FX volume)."""
    items: list[dict[str, Any]] = []
    alerts: list[str] = []

    for sym, tick in ticks_by_symbol.items():
        spec = get_instrument_spec(sym)
        bars = bars_by_symbol.get(sym, [])
        avg_spread = float(np.mean([b.spread_pips for b in bars[-30:]])) if bars else tick.spread_pips
        ratio = tick.spread_pips / avg_spread if avg_spread > 0 else 1.0

        if tick.spread_pips > spec.default_max_spread_pips or ratio >= 1.8:
            condition = "deteriorated"
            alerts.append(
                f"{sym}: Spread {tick.spread_pips:.2f}p ({ratio:.1f}x baseline) "
                "indicates liquidity deterioration."
            )
        elif ratio >= 1.35:
            condition = "widening"
        elif ratio <= 0.85:
            condition = "tight"
        else:
            condition = "normal"

        last_tick_activity = bars[-1].volume if bars else 0.0
        items.append(
            {
                "symbol": sym,
                "category": spec.forex_category.value,
                "bid": tick.bid,
                "ask": tick.ask,
                "spread_pips": round(tick.spread_pips, 2),
                "baseline_spread_pips": round(avg_spread, 2),
                "max_allowed_spread_pips": spec.default_max_spread_pips,
                "liquidity_condition": condition,
                "broker_tick_count": last_tick_activity,
                "volume_type": "broker_tick_count",
                "market_depth_available": False,
                "data_scope": "broker_specific",
            }
        )

    items.sort(key=lambda x: x["spread_pips"] / max(0.1, x["baseline_spread_pips"]), reverse=True)
    return {
        "data_scope": "broker_specific",
        "volume_disclosure": (
            "Forex is decentralized OTC; activity counts represent broker-specific tick frequency, "
            "NOT centralized exchange volume."
        ),
        "deterioration_alerts": alerts,
        "count": len(items),
        "instruments": items,
    }
