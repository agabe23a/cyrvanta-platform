"""News First-Spike Reaction & Directional Prediction Engine.

Combines three deterministic, non-hallucinated inputs after a macroeconomic release
or live news headline:
1. First Post-News Impulse Candle Microstructure (body-to-range %, opposing wick %,
   ATR expansion multiple, follow-through / retrace ratio on M5/M15 candles).
2. Verified Economic Calendar Actual-vs-Consensus surprises (base vs quote currency).
3. Live Finnhub Headline Polarity & FRED Macro Policy Rate Differential.

Produces a clear institutional verdict (`BUY`, `SELL`, `WAIT_FADE_RISK`, `NEUTRAL`),
confidence score, human-readable reasoning bullets, and advisory entry/SL/TP levels.
Strictly advisory: unverified headlines NEVER bypass the deterministic Risk Engine.
"""

from __future__ import annotations

import re
from statistics import median
from typing import Any

from shared.constants.markets import get_instrument_spec
from shared.models.trading import OHLCVBar
from shared.utilities.time_utils import utc_now

_BULLISH_CCY_TERMS = (
    "hawkish",
    "rate hike",
    "beats",
    "beat",
    "stronger",
    "hotter",
    "surge",
    "surges",
    "rally",
    "above forecast",
    "above expectations",
    "upside surprise",
    "tightening",
    "resilient",
    "solid payrolls",
)
_BEARISH_CCY_TERMS = (
    "dovish",
    "rate cut",
    "misses",
    "miss",
    "weaker",
    "cooler",
    "cooling",
    "slump",
    "drop",
    "drops",
    "below forecast",
    "below expectations",
    "downside surprise",
    "easing",
    "recession",
    "contraction",
)

# Indicators where HIGHER actual than consensus is BEARISH for the currency
_INVERSE_MACRO_KEYWORDS = ("unemployment", "jobless claims", "deficit")


def _parse_numeric_value(raw: str | None) -> float | None:
    if not raw:
        return None
    cleaned = raw.strip().replace(",", "").replace("%", "")
    mult = 1.0
    if cleaned.upper().endswith("K"):
        mult = 1_000.0
        cleaned = cleaned[:-1]
    elif cleaned.upper().endswith("M"):
        mult = 1_000_000.0
        cleaned = cleaned[:-1]
    elif cleaned.upper().endswith("B"):
        mult = 1_000_000_000.0
        cleaned = cleaned[:-1]
    m = re.search(r"[-+]?\d*\.?\d+", cleaned)
    if not m:
        return None
    try:
        return float(m.group(0)) * mult
    except ValueError:
        return None


def _pair_currencies(symbol: str) -> tuple[str, str]:
    sym = symbol.upper().replace("/", "")
    if sym.startswith(("XAU", "XAG", "BTC", "ETH", "SOL", "XRP", "LTC")):
        return sym[:3], sym[3:6] if len(sym) >= 6 else "USD"
    if sym in {"US100", "US30", "US500", "NDX", "SPX"}:
        return "EQUS", "USD"
    if sym in {"GER40", "DE40", "EU50"}:
        return "EQEU", "EUR"
    if len(sym) >= 6:
        return sym[:3], sym[3:6]
    return sym, "USD"


class NewsFirstSpikePredictor:
    """Evaluates post-news first-spike candles alongside calendar surprises & live headlines."""

    def analyze_symbol(
        self,
        *,
        symbol: str,
        bars: list[OHLCVBar],
        calendar_events: list[dict[str, Any]],
        news_items: list[dict[str, Any]],
        macro_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        sym = symbol.upper().replace("/", "")
        spec = get_instrument_spec(sym)
        base_ccy, quote_ccy = _pair_currencies(sym)
        pip_size = max(1e-9, spec.pip_size)

        if len(bars) < 20:
            exp_sp = round(max(0.2, float(spec.default_max_spread_pips) * 0.45), 2)
            return {
                "symbol": sym,
                "verdict": "NEUTRAL",
                "pattern": "INSUFFICIENT_BARS",
                "confidence_pct": 0.0,
                "continuation_probability_pct": 0.0,
                "fade_probability_pct": 0.0,
                "scalping_readiness": "PRE_RELEASE_HOLD",
                "stabilization_bars_remaining": 0,
                "pre_news_compression_pips": 0.0,
                "spread_shock": {
                    "expected_spread_pips": exp_sp,
                    "observed_or_estimated_spread_pips": exp_sp,
                    "shock_multiple": 1.0,
                },
                "headline_summary": f"Need at least 20 candles on {sym} to score post-news first spike.",
                "first_spike": None,
                "macro_drivers": [],
                "headline_sentiment_score": 0.0,
                "trade_plan": None,
                "reasoning": ["Insufficient historical candle depth for ATR impulse baseline."],
                "analyzed_at": utc_now().isoformat(),
            }

        # 1. Baseline ATR & median bar range from pre-spike window
        lookback = bars[-40:] if len(bars) >= 40 else bars
        baseline_bars = lookback[:-12] if len(lookback) > 16 else lookback[:-4]
        recent_bars = lookback[-12:]

        ranges = [max(pip_size * 0.2, b.high - b.low) for b in baseline_bars]
        atr_baseline = sum(ranges) / len(ranges) if ranges else pip_size * 10.0
        med_range = median(ranges) if ranges else atr_baseline

        # 2. Identify the primary "First Spike" impulse candle in the recent window
        spike_idx = max(range(len(recent_bars)), key=lambda i: recent_bars[i].high - recent_bars[i].low)
        spike_bar = recent_bars[spike_idx]
        spike_range = max(pip_size * 0.2, spike_bar.high - spike_bar.low)
        spike_pips = round(spike_range / pip_size, 2)
        spike_atr_mult = round(spike_range / max(1e-9, atr_baseline), 2)

        body = abs(spike_bar.close - spike_bar.open)
        body_ratio_pct = round((body / spike_range) * 100.0, 1)
        upper_wick = max(0.0, spike_bar.high - max(spike_bar.open, spike_bar.close))
        lower_wick = max(0.0, min(spike_bar.open, spike_bar.close) - spike_bar.low)
        upper_wick_pct = round((upper_wick / spike_range) * 100.0, 1)
        lower_wick_pct = round((lower_wick / spike_range) * 100.0, 1)

        if spike_bar.close > spike_bar.open + (pip_size * 0.1):
            spike_dir = "up"
            opposing_wick_pct = upper_wick_pct
        elif spike_bar.close < spike_bar.open - (pip_size * 0.1):
            spike_dir = "down"
            opposing_wick_pct = lower_wick_pct
        else:
            spike_dir = "flat"
            opposing_wick_pct = max(upper_wick_pct, lower_wick_pct)

        # Measure post-spike follow-through vs retracement across subsequent bars
        after_bars = recent_bars[spike_idx + 1 :]
        latest_bar = recent_bars[-1]
        if spike_dir == "up":
            retrace_raw = (spike_bar.high - latest_bar.close) / spike_range
            follow_through = sum(1 for b in after_bars if b.close >= spike_bar.close)
        elif spike_dir == "down":
            retrace_raw = (latest_bar.close - spike_bar.low) / spike_range
            follow_through = sum(1 for b in after_bars if b.close <= spike_bar.close)
        else:
            retrace_raw = 0.5
            follow_through = 0
        retrace_pct = round(max(0.0, min(150.0, retrace_raw * 100.0)), 1)

        # 3. Evaluate Economic Calendar Actual-vs-Consensus surprises for base/quote currencies
        macro_score = 0.0
        macro_drivers: list[dict[str, Any]] = []
        for ev in calendar_events:
            ccy = str(ev.get("currency", "")).upper()
            if ccy not in (base_ccy, quote_ccy):
                continue
            title = str(ev.get("title", "")).strip()
            actual_v = _parse_numeric_value(ev.get("actual"))
            cons_v = _parse_numeric_value(ev.get("consensus"))
            impact = str(ev.get("impact", "medium")).lower()
            weight = 1.0 if impact == "high" else 0.5
            surprise_dir = "neutral"
            if actual_v is not None and cons_v is not None and abs(actual_v - cons_v) > 1e-9:
                is_inverse = any(k in title.lower() for k in _INVERSE_MACRO_KEYWORDS)
                ccy_bullish = (actual_v < cons_v) if is_inverse else (actual_v > cons_v)
                pair_sign = 1.0 if ccy == base_ccy else -1.0
                delta_sign = (1.0 if ccy_bullish else -1.0) * pair_sign
                macro_score += delta_sign * weight
                surprise_dir = "bullish_pair" if delta_sign > 0 else "bearish_pair"
            if impact == "high" or surprise_dir != "neutral":
                macro_drivers.append(
                    {
                        "type": "calendar",
                        "currency": ccy,
                        "title": title,
                        "impact": impact,
                        "actual": ev.get("actual"),
                        "consensus": ev.get("consensus"),
                        "pair_effect": surprise_dir,
                    }
                )

        # 4. Evaluate Live Finnhub News Headline Polarity for base/quote currencies
        headline_score = 0.0
        matched_headlines = 0
        for item in news_items[:15]:
            ccys = [str(c).upper() for c in (item.get("currencies") or [])]
            exposed = [str(s).upper() for s in (item.get("exposed_instruments") or [])]
            if sym not in exposed and base_ccy not in ccys and quote_ccy not in ccys:
                continue
            text = f"{item.get('headline', '')} {item.get('summary', '')}".lower()
            bull_hits = sum(1 for t in _BULLISH_CCY_TERMS if t in text)
            bear_hits = sum(1 for t in _BEARISH_CCY_TERMS if t in text)
            if bull_hits == bear_hits:
                continue
            matched_headlines += 1
            raw_pol = 1.0 if bull_hits > bear_hits else -1.0
            # Map currency polarity onto pair direction
            target_ccy = base_ccy if base_ccy in ccys else (quote_ccy if quote_ccy in ccys else "USD")
            pair_sign = 1.0 if target_ccy == base_ccy else -1.0
            headline_score += raw_pol * pair_sign * 0.45
            if len(macro_drivers) < 6:
                macro_drivers.append(
                    {
                        "type": "headline",
                        "currency": target_ccy,
                        "title": str(item.get("headline", ""))[:120],
                        "source": str(item.get("source", "Wire")),
                        "verification_status": str(item.get("verification_status", "unverified_headline")),
                        "pair_effect": "bullish_pair" if (raw_pol * pair_sign) > 0 else "bearish_pair",
                    }
                )
        headline_score = round(max(-1.0, min(1.0, headline_score)), 2)

        # 5. Classify First-Spike Pattern & Directional Verdict
        reasoning: list[str] = []
        combined_macro = macro_score + (headline_score * 0.6)
        verdict = "NEUTRAL"
        pattern = "PRE_RELEASE_COMPRESSION"
        confidence = 48.0

        is_two_way_whipsaw = upper_wick_pct >= 32.0 and lower_wick_pct >= 32.0
        is_stop_hunt = (
            spike_atr_mult >= 1.35
            and opposing_wick_pct >= 45.0
            and body_ratio_pct < 45.0
        )
        is_clean_impulse = (
            spike_atr_mult >= 1.30
            and body_ratio_pct >= 50.0
            and opposing_wick_pct <= 32.0
            and spike_dir in ("up", "down")
        )

        if is_two_way_whipsaw:
            pattern = "WHIPSAW_NO_EDGE"
            verdict = "WAIT_FADE_RISK"
            confidence = round(min(84.0, 58.0 + spike_atr_mult * 8.0), 1)
            reasoning.append(
                f"Two-way liquidity sweep: upper wick {upper_wick_pct}% & lower wick {lower_wick_pct}% "
                f"({spike_pips}p / {spike_atr_mult}x ATR). Wait for clean M15 close outside spike range."
            )
        elif is_stop_hunt:
            pattern = "STOP_HUNT_REVERSAL"
            verdict = "WAIT_FADE_RISK"
            confidence = round(min(86.0, 62.0 + opposing_wick_pct * 0.35), 1)
            reasoning.append(
                f"First spike ({spike_pips}p, {spike_atr_mult}x ATR) saw {opposing_wick_pct}% rejection "
                f"wick with weak {body_ratio_pct}% body close — high stop-hunt / fade risk."
            )
        elif is_clean_impulse:
            impulse_sign = 1.0 if spike_dir == "up" else -1.0
            macro_contradicts = (combined_macro * impulse_sign) <= -0.65
            if macro_contradicts and retrace_pct > 55.0:
                pattern = "WHIPSAW_NO_EDGE"
                verdict = "WAIT_FADE_RISK"
                confidence = 61.0
                reasoning.append(
                    f"Initial {spike_dir.upper()} spike ({spike_pips}p) conflicts with macro headlines "
                    f"and has already retraced {retrace_pct}%."
                )
            elif retrace_pct > 75.0:
                pattern = "STOP_HUNT_REVERSAL"
                verdict = "WAIT_FADE_RISK"
                confidence = 66.0
                reasoning.append(
                    f"Initial {spike_dir.upper()} spike ({spike_pips}p) gave back {retrace_pct}% "
                    "in subsequent bars — wait for structure reclaim before entering."
                )
            else:
                pattern = "CONTINUATION_IMPULSE"
                verdict = "BUY" if spike_dir == "up" else "SELL"
                macro_align_bonus = 10.0 if (combined_macro * impulse_sign) > 0.25 else 0.0
                retrace_bonus = 6.0 if retrace_pct <= 40.0 else 0.0
                raw_conf = (
                    60.0
                    + (spike_atr_mult * 6.5)
                    + (body_ratio_pct * 0.14)
                    + macro_align_bonus
                    + retrace_bonus
                )
                confidence = round(min(92.0, raw_conf), 1)
                reasoning.append(
                    f"Clean {spike_dir.upper()} first-spike impulse: {spike_pips}p ({spike_atr_mult}x ATR) "
                    f"with {body_ratio_pct}% body conviction and {opposing_wick_pct}% opposing wick."
                )
                if macro_align_bonus > 0:
                    reasoning.append(
                        f"Macro calendar & wire polarity aligns ({combined_macro:+.2f}) "
                        f"with {verdict} continuation."
                    )
                else:
                    reasoning.append(
                        f"Post-spike retrace held at {retrace_pct}% "
                        f"({follow_through} follow-through bars)."
                    )
        else:
            # Compression / pre-release drift: check if strong macro surprise + drift gives directional lean
            drift_pips = round((latest_bar.close - recent_bars[0].open) / pip_size, 2)
            if abs(combined_macro) >= 0.75 and abs(drift_pips) >= max(4.0, (med_range / pip_size) * 0.8):
                pattern = "MACRO_DRIFT_BIAS"
                verdict = "BUY" if combined_macro > 0 and drift_pips > 0 else (
                    "SELL" if combined_macro < 0 and drift_pips < 0 else "NEUTRAL"
                )
                confidence = round(min(76.0, 56.0 + abs(combined_macro) * 10.0), 1)
                reasoning.append(
                    f"No violent spike ({spike_atr_mult}x ATR), but macro surprise ({combined_macro:+.2f}) "
                    f"aligns with {drift_pips:+.1f}p directional drift."
                )
            else:
                pattern = "PRE_RELEASE_COMPRESSION"
                verdict = "NEUTRAL"
                confidence = 46.0
                reasoning.append(
                    f"Market in pre-release compression (peak bar {spike_pips}p / {spike_atr_mult}x ATR). "
                    "Wait for post-news expansion > 1.3x ATR with >50% body close."
                )

        if macro_context and macro_context.get("fedfunds_rate") is not None:
            reasoning.append(
                f"FRED Macro Anchor: Fed Funds {macro_context.get('fedfunds_rate')}% "
                f"(USD policy context)."
            )

        # 6. Build Advisory Post-Spike Trade Plan when verdict is BUY or SELL
        trade_plan: dict[str, Any] | None = None
        if verdict in ("BUY", "SELL"):
            entry_px = round(latest_bar.close, spec.digits)
            sl_dist = max(atr_baseline * 1.15, pip_size * 8.0)
            # Cap scalping/news stop reasonably at 2.2x ATR
            sl_dist = min(sl_dist, max(atr_baseline * 2.2, pip_size * 12.0))
            tp_dist = sl_dist * 1.8
            if verdict == "BUY":
                sl_px = round(entry_px - sl_dist, spec.digits)
                tp_px = round(entry_px + tp_dist, spec.digits)
            else:
                sl_px = round(entry_px + sl_dist, spec.digits)
                tp_px = round(entry_px - tp_dist, spec.digits)
            trade_plan = {
                "side": verdict.lower(),
                "entry_price": entry_px,
                "stop_loss": sl_px,
                "take_profit": tp_px,
                "stop_pips": round(sl_dist / pip_size, 1),
                "target_pips": round(tp_dist / pip_size, 1),
                "rr_ratio": 1.8,
                "execution_note": (
                    "Wait for spread to normalize (<2.0 pips) before executing; "
                    "Risk Engine enforces max lot."
                ),
            }

        headline_summary = (
            f"{sym} First-Spike Verdict: {verdict} ({confidence:.0f}% confidence) — "
            f"{pattern.replace('_', ' ').title()} ({spike_pips}p / {spike_atr_mult}x ATR)."
        )

        # Build pre-news compression, spread expansion shock & scalping stabilization guidance
        pre_range_pips = round(med_range / pip_size, 2)
        expected_spread = max(0.2, float(spec.default_max_spread_pips) * 0.45)
        raw_obs_spread = macro_context.get("current_spread_pips") if macro_context else None
        observed_spread = (
            float(raw_obs_spread)
            if raw_obs_spread is not None
            else expected_spread * (1.0 + max(0.0, spike_atr_mult - 1.0) * 0.65)
        )
        spread_shock_mult = round(observed_spread / max(0.1, expected_spread), 2)
        stabilization_bars = (
            0
            if verdict in ("BUY", "SELL") and spread_shock_mult <= 1.8
            else (2 if verdict == "WAIT_FADE_RISK" else 1)
        )
        scalping_readiness = (
            "WAIT_SPREAD_NORMALIZE"
            if spread_shock_mult > 2.0
            else (
                "EXECUTE_CONTINUATION"
                if verdict in ("BUY", "SELL")
                else ("AVOID_STOP_HUNT" if verdict == "WAIT_FADE_RISK" else "PRE_RELEASE_HOLD")
            )
        )
        continuation_prob = (
            round(confidence, 1)
            if verdict in ("BUY", "SELL")
            else round(max(12.0, 100.0 - confidence), 1)
        )
        fade_prob = round(100.0 - continuation_prob, 1)

        return {
            "symbol": sym,
            "verdict": verdict,
            "pattern": pattern,
            "confidence_pct": confidence,
            "continuation_probability_pct": continuation_prob,
            "fade_probability_pct": fade_prob,
            "scalping_readiness": scalping_readiness,
            "stabilization_bars_remaining": stabilization_bars,
            "pre_news_compression_pips": pre_range_pips,
            "spread_shock": {
                "expected_spread_pips": round(expected_spread, 2),
                "observed_or_estimated_spread_pips": round(observed_spread, 2),
                "shock_multiple": spread_shock_mult,
            },
            "headline_summary": headline_summary,
            "first_spike": {
                "timestamp": spike_bar.timestamp.isoformat(),
                "direction": spike_dir,
                "spike_pips": spike_pips,
                "spike_atr_multiple": spike_atr_mult,
                "body_ratio_pct": body_ratio_pct,
                "upper_wick_pct": upper_wick_pct,
                "lower_wick_pct": lower_wick_pct,
                "retrace_pct": retrace_pct,
                "follow_through_bars": follow_through,
                "baseline_atr_pips": round(atr_baseline / pip_size, 2),
                "current_price": round(latest_bar.close, spec.digits),
            },
            "macro_drivers": macro_drivers[:6],
            "headline_sentiment_score": headline_score,
            "matched_headlines_count": matched_headlines,
            "trade_plan": trade_plan,
            "reasoning": reasoning,
            "advisory_only": True,
            "analyzed_at": utc_now().isoformat(),
        }

    def analyze_custom_news(
        self,
        *,
        symbol: str,
        bars: list[OHLCVBar],
        headline: str,
        currency: str = "USD",
        actual: str | None = None,
        consensus: str | None = None,
        previous: str | None = None,
        impact: str = "high",
        current_spread_pips: float | None = None,
        calendar_events: list[dict[str, Any]] | None = None,
        news_items: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Inject any arbitrary breaking news release or headline and score its first-spike impact."""
        ccy = currency.strip().upper()[:6] or "USD"
        synthetic_event = {
            "currency": ccy,
            "title": headline.strip(),
            "impact": impact.strip().lower(),
            "actual": actual,
            "consensus": consensus,
            "previous": previous,
        }
        synthetic_news = {
            "headline": headline.strip(),
            "summary": headline.strip(),
            "source": "Operator Custom Catalyst",
            "verification_status": "editorial_report" if actual is not None else "unverified_headline",
            "currencies": [ccy],
            "exposed_instruments": [symbol.upper().replace("/", "")],
        }
        merged_events = [synthetic_event, *(calendar_events or [])]
        merged_news = [synthetic_news, *(news_items or [])]
        ctx: dict[str, Any] = {"custom_catalyst": headline.strip()}
        if current_spread_pips is not None:
            ctx["current_spread_pips"] = float(current_spread_pips)
        result = self.analyze_symbol(
            symbol=symbol,
            bars=bars,
            calendar_events=merged_events,
            news_items=merged_news,
            macro_context=ctx,
        )
        result["catalyst_input"] = synthetic_event
        return result
