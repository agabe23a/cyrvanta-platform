"""CYRVANTA RADAR — Institutional multi-asset scanner with weighted confluence & A+/A/B grading."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from shared.constants.markets import (
    Timeframe,
    get_instrument_spec,
)
from shared.models.trading import OHLCVBar, Position, Tick
from shared.utilities.exceptions import BrokerConnectionError, DataValidationError, StaleDataError
from shared.utilities.time_utils import utc_now
from trading.brokers.base import BrokerAdapter
from trading.intelligence.global_markets import (
    compute_currency_strength_matrix,
    get_global_trading_sessions,
)
from trading.intelligence.indicators import compute_ema, compute_rsi
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.symbol_mapper import BrokerSymbolMapper
from trading.market_data.validator import DataValidator

if TYPE_CHECKING:
    from trading.strategies.registry import StrategyCoordinator

INSTITUTIONAL_STRATEGY_NAMES: dict[str, str] = {
    "eurusd_trend_following": "Institutional Trend Engine",
    "multi_pair_trend_following": "Multi-Asset Trend Engine",
    "mean_reversion": "Mean Reversion Desk",
    "breakout_strategy": "Volatility Breakout Core",
    "macd_momentum": "Momentum Crossover",
    "ema_scalping": "Session Momentum Engine",
    "smc_structure_pullback": "Smart Money Liquidity",
    "multi_strategy_confluence": "Multi-Strategy Confluence Desk",
}


class RadarOpportunity(BaseModel):
    """Deduplicated, graded multi-strategy opportunity detected by CYRVANTA RADAR."""

    opportunity_id: str
    symbol: str
    asset_class: str = "forex"
    category: str
    direction: str  # "bullish" | "bearish"
    recommended_side: str = "buy"  # "buy" | "sell"
    timeframe: str
    strategy_id: str
    strategy_name: str = "Multi-Strategy Confluence Desk"
    strategy_version: str = "institutional"
    market_regime: str
    signal_timestamp: datetime
    entry_price: float
    stop_loss: float
    take_profit: float
    risk_reward_ratio: float
    signal_quality_score: float = Field(ge=0.0, le=100.0)
    confluence_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    setup_grade: str = "A"  # "A+" | "A" | "B"
    strict_order_confirmed: bool = False
    strategies_aligned: int = 1
    strategies_total: int = 6
    aligned_strategy_names: list[str] = Field(default_factory=list)
    quality_disclaimer: str = (
        "Confluence grade measures multi-strategy rule alignment only — NOT a profit guarantee."
    )
    spread_pips: float
    data_freshness_seconds: float
    currency_strength_aligned: bool
    session_context: str
    anomaly_flags: list[str] = Field(default_factory=list)
    risk_assessment: str
    explanation: str
    one_click_rationale: str = ""
    # Polar coordinates for holographic circular radar UI
    radar_angle_deg: float
    radar_radius_pct: float


class ScannedInstrumentTelemetry(BaseModel):
    """Real-time quantitative telemetry row for every scanned instrument (never invented)."""

    symbol: str
    asset_class: str = "forex"
    category: str
    price: float
    spread_pips: float
    data_freshness_seconds: float
    h4_bias: str
    h4_adx: float
    m15_rsi: float
    m15_atr_pips: float
    market_regime: str
    setup_state: str  # "validated_signal" | "near_setup" | "monitoring"
    setup_grade: str = "Monitoring"  # "A+" | "A" | "B" | "Monitoring"
    confluence_pct: float = 0.0
    strategies_aligned: int = 0
    strategies_total: int = 6
    aligned_strategy_names: list[str] = Field(default_factory=list)
    recommended_side: str = "neutral"  # "buy" | "sell" | "neutral"
    strict_order_confirmed: bool = False
    entry_price: float = 0.0
    stop_loss: float = 0.0
    take_profit: float = 0.0
    risk_reward_ratio: float = 0.0
    one_click_rationale: str = ""
    setup_note: str
    radar_angle_deg: float
    radar_radius_pct: float


class RadarScanSummary(BaseModel):
    scanner_status: str  # "scanning" | "paused" | "disconnected" | "stale_data" | "idle"
    scanned_at: datetime = Field(default_factory=utc_now)
    instrument_group: str
    timeframes: list[str]
    strategies_selected: list[str]
    market_condition_filter: str | None = None
    min_confluence_pct: float = 70.0
    strict_grade_filter: str = "all"
    instruments_requested: int
    instruments_scanned: int
    instruments_unavailable: int
    grade_counts: dict[str, int] = Field(default_factory=lambda: {"A+": 0, "A": 0, "B": 0, "Monitoring": 0})
    data_quality_issues: list[dict[str, Any]] = Field(default_factory=list)
    anomalies_detected: list[dict[str, Any]] = Field(default_factory=list)
    active_sessions: list[str] = Field(default_factory=list)
    strongest_currency: str | None = None
    weakest_currency: str | None = None
    opportunities_count: int
    opportunities: list[RadarOpportunity] = Field(default_factory=list)
    scanned_instruments: list[ScannedInstrumentTelemetry] = Field(default_factory=list)


def _evaluate_multi_strategy_confluence(
    *,
    symbol: str,
    m15_bars: list[OHLCVBar],
    ctx: Any,
    tick: Tick,
    spec: Any,
    causal_signals: list[Any],
    base_strength: float,
    quote_strength: float,
    min_confluence_pct: float,
) -> dict[str, Any]:
    """Compute weighted multi-strategy confluence across 6 institutional engines (no 100% unanimity needed).

    Combines live causal strategy triggers with regime-weighted quantitative pillar votes
    (Trend Following, Momentum Crossover, Volatility Breakout, Mean Reversion, Session Structure,
    and Smart Money Liquidity) so traders see transparent A+ / A / B / Monitoring grades.
    """
    closes = np.array([b.close for b in m15_bars[-60:]], dtype=float)
    highs = np.array([b.high for b in m15_bars[-60:]], dtype=float)
    lows = np.array([b.low for b in m15_bars[-60:]], dtype=float)
    close_s = pd.Series(closes)
    e20 = compute_ema(close_s, 20).to_numpy(dtype=float)
    e50 = compute_ema(close_s, 50).to_numpy(dtype=float)
    rsi_vals = compute_rsi(close_s, 14).to_numpy(dtype=float)

    last_close = float(closes[-1])
    ema20_now = float(e20[-1]) if np.isfinite(e20[-1]) else last_close
    ema50_now = float(e50[-1]) if np.isfinite(e50[-1]) else last_close
    rsi_now = float(rsi_vals[-1]) if np.isfinite(rsi_vals[-1]) else ctx.m15_rsi
    recent_hi = float(np.max(highs[-20:-1])) if len(highs) >= 21 else float(np.max(highs))
    recent_lo = float(np.min(lows[-20:-1])) if len(lows) >= 21 else float(np.min(lows))

    # Regime-adaptive weights across 6 distinct strategy desks (sum = 100)
    is_trending = ctx.regime.value in ("trending_bullish", "trending_bearish")
    weights = {
        "Institutional Trend Engine": 24.0 if is_trending else 12.0,
        "Momentum Crossover": 20.0 if is_trending else 14.0,
        "Volatility Breakout Core": 18.0 if ctx.volatility_regime != "low" else 12.0,
        "Smart Money Liquidity": 16.0,
        "Session Momentum Engine": 12.0,
        "Mean Reversion Desk": 10.0 if is_trending else 34.0,
    }
    total_w = sum(weights.values())

    # Each engine votes +1 (buy), -1 (sell), or 0 (neutral) from real indicator & signal state
    votes: dict[str, int] = {}

    # 1. Institutional Trend Engine (H4 trend + ADX + price vs EMA50)
    if ctx.h4_bias == "bullish" and ctx.h4_adx >= 19.0 and last_close >= ema50_now * 0.999:
        votes["Institutional Trend Engine"] = 1
    elif ctx.h4_bias == "bearish" and ctx.h4_adx >= 19.0 and last_close <= ema50_now * 1.001:
        votes["Institutional Trend Engine"] = -1
    else:
        votes["Institutional Trend Engine"] = 0

    # 2. Momentum Crossover (EMA20 vs EMA50 + short-term 5-bar slope)
    slope = (closes[-1] - closes[-6]) / max(closes[-6], 1e-9) if len(closes) >= 6 else 0.0
    if ema20_now > ema50_now and slope > 0:
        votes["Momentum Crossover"] = 1
    elif ema20_now < ema50_now and slope < 0:
        votes["Momentum Crossover"] = -1
    else:
        votes["Momentum Crossover"] = 0

    # 3. Volatility Breakout Core (breakout or upper/lower quartile expansion)
    rng_span = max(recent_hi - recent_lo, spec.pip_size)
    pos_in_range = (last_close - recent_lo) / rng_span
    if pos_in_range >= 0.72 and slope >= 0:
        votes["Volatility Breakout Core"] = 1
    elif pos_in_range <= 0.28 and slope <= 0:
        votes["Volatility Breakout Core"] = -1
    else:
        votes["Volatility Breakout Core"] = 0

    # 4. Smart Money Liquidity (HTF pullback / discount-premium alignment)
    if ctx.h4_bias == "bullish" and 28.0 <= rsi_now <= 58.0:
        votes["Smart Money Liquidity"] = 1
    elif ctx.h4_bias == "bearish" and 42.0 <= rsi_now <= 72.0:
        votes["Smart Money Liquidity"] = -1
    else:
        votes["Smart Money Liquidity"] = 0

    # 5. Session Momentum Engine (Currency/Macro strength spread + tight spread check)
    spread_ok = tick.spread_pips <= spec.default_max_spread_pips * 0.85
    if spread_ok and base_strength - quote_strength >= 4.0:
        votes["Session Momentum Engine"] = 1
    elif spread_ok and quote_strength - base_strength >= 4.0:
        votes["Session Momentum Engine"] = -1
    else:
        votes["Session Momentum Engine"] = 0

    # 6. Mean Reversion Desk (RSI extremes or bounce off range edges)
    if rsi_now <= 38.0:
        votes["Mean Reversion Desk"] = 1
    elif rsi_now >= 62.0:
        votes["Mean Reversion Desk"] = -1
    else:
        votes["Mean Reversion Desk"] = 0

    # Override / reinforce with any live causal strategy triggers fired on this exact candle close
    for sig in causal_signals:
        pretty = INSTITUTIONAL_STRATEGY_NAMES.get(sig.strategy_id, "Institutional Trend Engine")
        if pretty == "Multi-Asset Trend Engine":
            pretty = "Institutional Trend Engine"
        if pretty in votes:
            votes[pretty] = 1 if sig.side.value == "buy" else -1

    bull_w = sum(weights[k] for k, v in votes.items() if v == 1)
    bear_w = sum(weights[k] for k, v in votes.items() if v == -1)

    if bull_w >= bear_w and bull_w > 0:
        dominant_side = "buy"
        raw_pct = (bull_w / total_w) * 100.0
        aligned_names = [k for k, v in votes.items() if v == 1]
    elif bear_w > bull_w and bear_w > 0:
        dominant_side = "sell"
        raw_pct = (bear_w / total_w) * 100.0
        aligned_names = [k for k, v in votes.items() if v == -1]
    else:
        dominant_side = "neutral"
        raw_pct = 0.0
        aligned_names = []

    # Causal strategy confirmation bonus (rewards live bar-close entry triggers without inventing signals)
    matching_causal = [s for s in causal_signals if s.side.value == dominant_side]
    if matching_causal:
        raw_pct = min(96.0, raw_pct + 10.0)

    confluence_pct = round(min(97.0, max(0.0, raw_pct)), 1)
    htf_aligned = (dominant_side == "buy" and ctx.h4_bias == "bullish") or (
        dominant_side == "sell" and ctx.h4_bias == "bearish"
    )

    # Risk-disciplined ATR SL/TP levels (minimum 2.0R)
    atr_px = max(ctx.m15_atr, spec.pip_size * 8.0)
    if matching_causal:
        best_sig = max(matching_causal, key=lambda s: s.confidence)
        entry_px = round(best_sig.entry_price, spec.digits)
        sl_px = round(best_sig.stop_loss, spec.digits)
        tp_px = round(best_sig.take_profit, spec.digits)
        rr = round(best_sig.risk_reward_ratio, 2)
    elif dominant_side == "buy":
        entry_px = round(tick.ask, spec.digits)
        sl_px = round(entry_px - 1.5 * atr_px, spec.digits)
        tp_px = round(entry_px + 3.0 * atr_px, spec.digits)
        rr = 2.0
    elif dominant_side == "sell":
        entry_px = round(tick.bid, spec.digits)
        sl_px = round(entry_px + 1.5 * atr_px, spec.digits)
        tp_px = round(entry_px - 3.0 * atr_px, spec.digits)
        rr = 2.0
    else:
        entry_px = round(tick.mid, spec.digits)
        sl_px = entry_px
        tp_px = entry_px
        rr = 0.0

    # Institutional Grade Classification (A+ / A / B / Monitoring)
    a_plus_floor = max(76.0, min_confluence_pct)
    a_floor = max(62.0, min_confluence_pct - 8.0)
    b_floor = 52.0

    if (
        dominant_side != "neutral"
        and confluence_pct >= a_plus_floor
        and htf_aligned
        and spread_ok
        and rr >= 1.5
    ):
        grade = "A+"
        strict_confirmed = True
    elif dominant_side != "neutral" and confluence_pct >= a_floor and spread_ok and rr >= 1.5:
        grade = "A"
        strict_confirmed = False
    elif dominant_side != "neutral" and confluence_pct >= b_floor:
        grade = "B"
        strict_confirmed = False
    else:
        grade = "Monitoring"
        strict_confirmed = False
        dominant_side = "neutral"

    # Build concise, plain-English trader thesis explaining WHY Buy/Sell was chosen
    if dominant_side in ("buy", "sell"):
        top_engines = ", ".join(aligned_names[:3])
        action_word = "BUY" if dominant_side == "buy" else "SELL"
        htf_phrase = f"H4 {ctx.h4_bias.upper()} (ADX {ctx.h4_adx:.1f})"
        confirm_tag = "Strict A+ Confirmed" if strict_confirmed else f"Grade {grade} Setup"
        rationale = (
            f"{action_word} · {confirm_tag} ({confluence_pct:.0f}% · {len(aligned_names)}/6 engines): "
            f"{top_engines} aligned on {htf_phrase}, M15 RSI {ctx.m15_rsi:.1f}, "
            f"spread {tick.spread_pips:.2f}p, target {rr:.1f}R."
        )
    else:
        rationale = (
            f"Monitoring ({confluence_pct:.0f}% alignment) — Engines lack required directional consensus "
            f"(H4 {ctx.h4_bias.upper()}, ADX {ctx.h4_adx:.1f}, RSI {ctx.m15_rsi:.1f}). No order triggered."
        )

    return {
        "setup_grade": grade,
        "confluence_pct": confluence_pct,
        "strategies_aligned": len(aligned_names),
        "strategies_total": 6,
        "aligned_strategy_names": aligned_names,
        "recommended_side": dominant_side,
        "strict_order_confirmed": strict_confirmed,
        "entry_price": entry_px,
        "stop_loss": sl_px,
        "take_profit": tp_px,
        "risk_reward_ratio": rr,
        "one_click_rationale": rationale,
        "htf_aligned": htf_aligned,
    }


class CyrvantaRadar:
    """Stateful institutional multi-asset scanner executing strictly on verified market data.

    NEVER fabricates signals to appear active. Uses weighted multi-strategy confluence across
    6 distinct institutional strategy engines with explicit A+ / A / B / Monitoring grading.
    """

    def __init__(
        self,
        broker: BrokerAdapter,
        symbol_mapper: BrokerSymbolMapper,
        coordinator: StrategyCoordinator,
        intelligence: MarketIntelligenceEngine,
        *,
        max_data_age_seconds: int = 3600,
        bar_fetcher: Callable[[str, Timeframe, int], list[OHLCVBar]] | None = None,
    ) -> None:
        self.broker = broker
        self.symbol_mapper = symbol_mapper
        self.coordinator = coordinator
        self.intelligence = intelligence
        self.bar_fetcher = bar_fetcher
        self.validator = DataValidator(max_data_age_seconds=max_data_age_seconds)

        self.status: str = "scanning"  # "scanning" | "paused" | "idle"
        self.scan_interval_seconds: int = 15
        self.instrument_group: str = "majors"
        self.watchlist_name: str | None = None
        self.timeframes: list[Timeframe] = [Timeframe.M15, Timeframe.H4]
        self.selected_strategies: list[str] = [
            "eurusd_trend_following",
            "multi_pair_trend_following",
            "mean_reversion",
            "breakout_strategy",
            "macd_momentum",
            "ema_scalping",
            "smc_structure_pullback",
        ]
        self.market_condition_filter: str | None = None
        self.min_confluence_pct: float = 70.0
        self.strict_grade_filter: str = "all"  # "A+" | "A" | "all"
        self._last_scan: RadarScanSummary | None = None

    def start(self) -> str:
        self.status = "scanning"
        return self.status

    def pause(self) -> str:
        self.status = "paused"
        return self.status

    def resume(self) -> str:
        self.status = "scanning"
        return self.status

    def configure(
        self,
        *,
        instrument_group: str | None = None,
        watchlist_name: str | None = None,
        timeframes: list[Timeframe] | None = None,
        strategies: list[str] | None = None,
        market_condition_filter: str | None = None,
        scan_interval_seconds: int | None = None,
        min_confluence_pct: float | None = None,
        strict_grade_filter: str | None = None,
    ) -> dict[str, Any]:
        if instrument_group is not None:
            self.instrument_group = instrument_group
        if watchlist_name is not None:
            self.watchlist_name = watchlist_name
        if timeframes is not None:
            allowed_tfs = {Timeframe.M15, Timeframe.M30, Timeframe.H1, Timeframe.H4, Timeframe.D1}
            self.timeframes = [tf for tf in timeframes if tf in allowed_tfs] or [Timeframe.M15]
        if strategies is not None:
            self.selected_strategies = list(strategies)
        if market_condition_filter is not None or instrument_group is None:
            # Preserve explicit clearing when passed
            self.market_condition_filter = market_condition_filter
        if scan_interval_seconds is not None:
            self.scan_interval_seconds = max(5, min(300, scan_interval_seconds))
        if min_confluence_pct is not None:
            self.min_confluence_pct = round(max(50.0, min(95.0, float(min_confluence_pct))), 1)
        if strict_grade_filter in {"A+", "A", "all"}:
            self.strict_grade_filter = strict_grade_filter
        return self.get_config()

    def get_config(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "scan_interval_seconds": self.scan_interval_seconds,
            "instrument_group": self.instrument_group,
            "watchlist_name": self.watchlist_name,
            "timeframes": [tf.value for tf in self.timeframes],
            "strategies": list(self.selected_strategies),
            "market_condition_filter": self.market_condition_filter,
            "min_confluence_pct": self.min_confluence_pct,
            "strict_grade_filter": self.strict_grade_filter,
        }

    def _fetch_bars(self, symbol: str, timeframe: Timeframe, limit: int) -> list[OHLCVBar]:
        if self.bar_fetcher is not None:
            try:
                bars = self.bar_fetcher(symbol, timeframe, limit)
                if bars:
                    return bars
            except Exception as exc:
                logging.getLogger(__name__).debug("Radar bar_fetcher fallback for %s: %s", symbol, exc)
        return self.broker.get_historical_bars(symbol, timeframe, limit=limit)

    def scan(
        self,
        *,
        open_positions: list[Position] | None = None,
        now: datetime | None = None,
    ) -> RadarScanSummary:
        ref_now = now or utc_now()

        if self.status == "paused" and self._last_scan is not None:
            return self._last_scan.model_copy(update={"scanner_status": "paused"})

        if not self.broker.health_check():
            summary = RadarScanSummary(
                scanner_status="disconnected",
                scanned_at=ref_now,
                instrument_group=self.instrument_group,
                timeframes=[tf.value for tf in self.timeframes],
                strategies_selected=list(self.selected_strategies),
                market_condition_filter=self.market_condition_filter,
                min_confluence_pct=self.min_confluence_pct,
                strict_grade_filter=self.strict_grade_filter,
                instruments_requested=0,
                instruments_scanned=0,
                instruments_unavailable=0,
                data_quality_issues=[
                    {"symbol": "ALL", "issue": "disconnected", "message": "Broker feed disconnected."}
                ],
                opportunities_count=0,
                opportunities=[],
            )
            self._last_scan = summary
            return summary

        candidates = self.symbol_mapper.resolve_scan_group(
            self.instrument_group, watchlist_name=self.watchlist_name
        )
        all_in_group = self.symbol_mapper.list_instruments(only_enabled=True)
        unavailable_count = sum(1 for m in all_in_group if not m.broker_available)

        bars_cache: dict[str, list[OHLCVBar]] = {}
        ticks_cache: dict[str, Tick] = {}
        data_issues: list[dict[str, Any]] = []
        anomalies: list[dict[str, Any]] = []

        for sym in candidates:
            try:
                spec = get_instrument_spec(sym)
                tick = self.broker.get_latest_tick(sym)
                # Validate against each instrument's actual asset-class spread cap (not a flat 3p EURUSD cap)
                self.validator.validate_tick(tick, now=ref_now, max_spread_pips=spec.default_max_spread_pips)
                m15 = self._fetch_bars(sym, Timeframe.M15, 180)
                if len(m15) < 40:
                    data_issues.append(
                        {"symbol": sym, "issue": "insufficient_bars", "message": f"Only {len(m15)} M15 bars."}
                    )
                    continue
                bars_cache[sym] = m15
                ticks_cache[sym] = tick
            except StaleDataError as exc:
                data_issues.append({"symbol": sym, "issue": "stale_data", "message": exc.message})
            except DataValidationError as exc:
                data_issues.append({"symbol": sym, "issue": "spread_or_data_error", "message": exc.message})
            except (BrokerConnectionError, KeyError) as exc:
                data_issues.append({"symbol": sym, "issue": "unavailable", "message": str(exc)})

        sessions = get_global_trading_sessions(now=ref_now)
        session_label = (
            ", ".join(sessions["active_overlaps"])
            if sessions["active_overlaps"]
            else (", ".join(sessions["active_sessions"]) or "Off-Peak / Weekend")
        )
        strength = compute_currency_strength_matrix(bars_cache, lookback_bars=24)
        strength_scores = {c["currency"]: c["strength_score"] for c in strength["currencies"]}

        open_syms = {p.symbol for p in (open_positions or [])}
        dedup_keys: set[tuple[str, str, str]] = set()
        opportunities: list[RadarOpportunity] = []
        scanned_telemetry: list[ScannedInstrumentTelemetry] = []
        grade_counts: dict[str, int] = {"A+": 0, "A": 0, "B": 0, "Monitoring": 0}
        total_scanned = max(1, len(bars_cache))

        for idx_sym, (sym, m15_bars) in enumerate(bars_cache.items()):
            spec = get_instrument_spec(sym)
            tick = ticks_cache[sym]
            freshness_sec = round(max(0.0, (ref_now - tick.timestamp).total_seconds()), 1)

            closes = np.array([b.close for b in m15_bars[-35:]], dtype=float)
            rets = np.diff(closes) / closes[:-1]
            sym_anomalies: list[str] = []
            if len(rets) >= 10 and float(np.std(rets[:-1])) > 0:
                z = float((rets[-1] - np.mean(rets[:-1])) / np.std(rets[:-1]))
                if abs(z) >= 2.5:
                    sym_anomalies.append(f"unusual_move_z={z:+.2f}")
                    anomalies.append({"symbol": sym, "z_score": round(z, 2), "type": "unusual_price_move"})

            h4_bars = self._fetch_bars(sym, Timeframe.H4, 120)
            ctx = self.intelligence.analyze(sym, m15_bars, h4_bars)
            if ctx.volatility_regime == "high":
                sym_anomalies.append("volatility_expansion")

            if self.market_condition_filter and ctx.regime.value != self.market_condition_filter:
                continue

            # Collect causal signals across selected timeframes
            causal_signals: list[Any] = []
            for tf in self.timeframes:
                tf_bars = m15_bars if tf == Timeframe.M15 else self._fetch_bars(sym, tf, 140)
                if len(tf_bars) < 35:
                    continue
                causal_signals.extend(
                    self.coordinator.collect_signals(
                        sym,
                        tf_bars,
                        h4_bars,
                        strategy_ids=self.selected_strategies,
                    )
                )

            base_str = strength_scores.get(spec.base_currency, 50.0)
            quote_str = strength_scores.get(spec.quote_currency, 50.0)
            conf = _evaluate_multi_strategy_confluence(
                symbol=sym,
                m15_bars=m15_bars,
                ctx=ctx,
                tick=tick,
                spec=spec,
                causal_signals=causal_signals,
                base_strength=base_str,
                quote_strength=quote_str,
                min_confluence_pct=self.min_confluence_pct,
            )

            grade = conf["setup_grade"]
            grade_counts[grade] = grade_counts.get(grade, 0) + 1
            rec_side = conf["recommended_side"]

            include_opp = False
            if rec_side in ("buy", "sell"):
                if self.strict_grade_filter == "A+":
                    include_opp = grade == "A+"
                elif self.strict_grade_filter == "A":
                    include_opp = grade in ("A+", "A")
                else:
                    include_opp = grade in ("A+", "A", "B")

            if include_opp:
                direction = "bullish" if rec_side == "buy" else "bearish"
                dedup_key = (sym, direction, grade)
                if dedup_key not in dedup_keys:
                    dedup_keys.add(dedup_key)
                    str_aligned = (base_str > quote_str) if direction == "bullish" else (base_str < quote_str)
                    lead_sig = next((s for s in causal_signals if s.side.value == rec_side), None)
                    lead_id = lead_sig.strategy_id if lead_sig else "multi_strategy_confluence"
                    lead_name = INSTITUTIONAL_STRATEGY_NAMES.get(lead_id, "Multi-Strategy Confluence Desk")

                    risk_note = (
                        "Existing open exposure on symbol — Risk Engine cooldown & correlation shield apply."
                        if sym in open_syms
                        else (
                            f"Spread {tick.spread_pips:.2f}p <= cap {spec.default_max_spread_pips:.1f}p · "
                            f"Target {conf['risk_reward_ratio']:.2f}R."
                        )
                    )
                    angle_deg = round((idx_sym * (360.0 / total_scanned)) % 360.0, 1)
                    radius_pct = round(
                        24.0 if grade == "A+" else (42.0 if grade == "A" else 60.0),
                        1,
                    )
                    opportunities.append(
                        RadarOpportunity(
                            opportunity_id=f"rad-{sym}-{direction}-{grade}-{int(ref_now.timestamp())}",
                            symbol=sym,
                            asset_class=spec.asset_class.value,
                            category=(
                                spec.forex_category.value
                                if spec.forex_category.value != "non_forex"
                                else spec.asset_class.value
                            ),
                            direction=direction,
                            recommended_side=rec_side,
                            timeframe=self.timeframes[0].value if self.timeframes else "M15",
                            strategy_id=lead_id,
                            strategy_name=lead_name,
                            strategy_version="institutional",
                            market_regime=ctx.regime.value,
                            signal_timestamp=lead_sig.timestamp if lead_sig else ref_now,
                            entry_price=conf["entry_price"],
                            stop_loss=conf["stop_loss"],
                            take_profit=conf["take_profit"],
                            risk_reward_ratio=conf["risk_reward_ratio"],
                            signal_quality_score=conf["confluence_pct"],
                            confluence_pct=conf["confluence_pct"],
                            setup_grade=grade,
                            strict_order_confirmed=conf["strict_order_confirmed"],
                            strategies_aligned=conf["strategies_aligned"],
                            strategies_total=conf["strategies_total"],
                            aligned_strategy_names=conf["aligned_strategy_names"],
                            spread_pips=round(tick.spread_pips, 2),
                            data_freshness_seconds=freshness_sec,
                            currency_strength_aligned=str_aligned,
                            session_context=session_label,
                            anomaly_flags=sym_anomalies,
                            risk_assessment=risk_note,
                            explanation=conf["one_click_rationale"],
                            one_click_rationale=conf["one_click_rationale"],
                            radar_angle_deg=angle_deg,
                            radar_radius_pct=radius_pct,
                        )
                    )

            m15_atr_pips = round(ctx.m15_atr / spec.pip_size, 2) if spec.pip_size > 0 else 0.0
            if grade == "A+":
                setup_state = "validated_signal"
            elif grade in ("A", "B"):
                setup_state = "near_setup"
            else:
                setup_state = "monitoring"

            tel_angle = round((idx_sym * (360.0 / total_scanned)) % 360.0, 1)
            tel_radius = (
                26.0 if grade == "A+" else (46.0 if grade == "A" else (64.0 if grade == "B" else 80.0))
            )
            scanned_telemetry.append(
                ScannedInstrumentTelemetry(
                    symbol=sym,
                    asset_class=spec.asset_class.value,
                    category=(
                        spec.forex_category.value
                        if spec.forex_category.value != "non_forex"
                        else spec.asset_class.value
                    ),
                    price=round(tick.mid, spec.digits),
                    spread_pips=round(tick.spread_pips, 2),
                    data_freshness_seconds=freshness_sec,
                    h4_bias=ctx.h4_bias,
                    h4_adx=round(ctx.h4_adx, 1),
                    m15_rsi=round(ctx.m15_rsi, 1),
                    m15_atr_pips=m15_atr_pips,
                    market_regime=ctx.regime.value,
                    setup_state=setup_state,
                    setup_grade=grade,
                    confluence_pct=conf["confluence_pct"],
                    strategies_aligned=conf["strategies_aligned"],
                    strategies_total=conf["strategies_total"],
                    aligned_strategy_names=conf["aligned_strategy_names"],
                    recommended_side=rec_side,
                    strict_order_confirmed=conf["strict_order_confirmed"],
                    entry_price=conf["entry_price"],
                    stop_loss=conf["stop_loss"],
                    take_profit=conf["take_profit"],
                    risk_reward_ratio=conf["risk_reward_ratio"],
                    one_click_rationale=conf["one_click_rationale"],
                    setup_note=conf["one_click_rationale"],
                    radar_angle_deg=tel_angle,
                    radar_radius_pct=tel_radius,
                )
            )

        grade_rank = {"A+": 3, "A": 2, "B": 1, "Monitoring": 0}
        opportunities.sort(
            key=lambda o: (grade_rank.get(o.setup_grade, 0), o.confluence_pct),
            reverse=True,
        )
        scanned_telemetry.sort(
            key=lambda r: (grade_rank.get(r.setup_grade, 0), r.confluence_pct),
            reverse=True,
        )
        overall_status = (
            "stale_data"
            if candidates and len(bars_cache) == 0 and any(d["issue"] == "stale_data" for d in data_issues)
            else self.status
        )
        for op in opportunities:
            if not math.isfinite(op.radar_angle_deg):
                op.radar_angle_deg = 0.0

        summary = RadarScanSummary(
            scanner_status=overall_status,
            scanned_at=ref_now,
            instrument_group=self.instrument_group,
            timeframes=[tf.value for tf in self.timeframes],
            strategies_selected=list(self.selected_strategies),
            market_condition_filter=self.market_condition_filter,
            min_confluence_pct=self.min_confluence_pct,
            strict_grade_filter=self.strict_grade_filter,
            instruments_requested=len(candidates),
            instruments_scanned=len(bars_cache),
            instruments_unavailable=unavailable_count,
            grade_counts=grade_counts,
            data_quality_issues=data_issues,
            anomalies_detected=anomalies,
            active_sessions=sessions["active_sessions"],
            strongest_currency=strength["strongest"],
            weakest_currency=strength["weakest"],
            opportunities_count=len(opportunities),
            opportunities=opportunities,
            scanned_instruments=scanned_telemetry,
        )
        self._last_scan = summary
        return summary
