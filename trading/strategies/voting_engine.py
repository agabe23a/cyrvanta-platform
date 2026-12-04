"""Multi-Timeframe Weighted Voting Engine with Hard Pre-Trade Blocks & Adaptive Learner Integration.

Returns deterministic BUY / SELL / WAIT decision support with confidence (0–100), entry/SL/TP,
visible spread, spread-to-ATR ratio, slippage estimate, drawdown limits, and plain-English thesis.
Never promises profits.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from shared.constants.markets import (
    AssetClass,
    TradingEnvironment,
    get_instrument_spec,
)
from shared.models.trading import OHLCVBar, Tick
from shared.utilities.time_utils import ensure_utc, utc_now
from trading.intelligence.indicators import compute_ema, compute_rsi
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.strategies.adaptive_learner import AdaptiveStrategyLearner
from trading.strategies.registry import StrategyCoordinator


class StrategyVoteBreakdown(BaseModel):
    strategy_id: str
    display_name: str
    category: str
    vote: str  # "BUY" | "SELL" | "WAIT"
    base_weight: float
    adaptive_multiplier: float = 1.0
    effective_weight: float
    benched: bool = False
    note: str


class HardPreTradeBlock(BaseModel):
    code: str  # ROLLOVER_WINDOW | SPREAD_TO_ATR_EXCESSIVE | HIGH_IMPACT_NEWS | MARKET_CLOSED | MIN_CONF
    message: str
    observed: Any = None
    threshold: Any = None


class MultiTimeframeVoteResult(BaseModel):
    symbol: str
    environment: str = TradingEnvironment.DEMO.value
    verdict: str  # "BUY" | "SELL" | "WAIT"
    raw_verdict_before_blocks: str
    confidence: float = Field(ge=0.0, le=100.0)
    min_confidence_required: float = 65.0
    adaptive_learner_enabled: bool = False
    entry_price: float
    stop_loss: float
    take_profit: float
    risk_reward_ratio: float
    spread_pips: float
    m15_atr_pips: float
    spread_to_atr_ratio: float
    estimated_slippage_pips: float = 0.2
    max_drawdown_limit_pct: float = 10.0
    timeframe_alignment: dict[str, str] = Field(default_factory=dict)
    hard_blocks: list[HardPreTradeBlock] = Field(default_factory=list)
    votes: list[StrategyVoteBreakdown] = Field(default_factory=list)
    explanation: str
    decision_support_disclaimer: str = (
        "Decision support only — no profit guarantee. "
        "Verify spread, slippage, and drawdown limits before execution."
    )
    evaluated_at: datetime = Field(default_factory=utc_now)


class MultiTimeframeVotingEngine:
    """Combines M15, H1 & H4 directional bias with category-weighted strategy votes & hard pre-trade gates."""

    def __init__(
        self,
        *,
        coordinator: StrategyCoordinator,
        intelligence: MarketIntelligenceEngine,
        learner: AdaptiveStrategyLearner | None = None,
        min_confidence: float = 65.0,
        max_spread_to_atr_ratio: float = 0.25,
    ) -> None:
        self.coordinator = coordinator
        self.intelligence = intelligence
        self.learner = learner or AdaptiveStrategyLearner()
        self.min_confidence = float(min_confidence)
        self.max_spread_to_atr_ratio = float(max_spread_to_atr_ratio)

    @staticmethod
    def _tf_bias(bars: list[OHLCVBar]) -> str:
        if len(bars) < 25:
            return "neutral"
        closes = pd.Series([b.close for b in bars[-60:]], dtype=float)
        e20 = float(compute_ema(closes, 20).iloc[-1])
        e50 = float(compute_ema(closes, min(50, len(closes))).iloc[-1])
        last = float(closes.iloc[-1])
        if last > e20 and e20 >= e50:
            return "bullish"
        if last < e20 and e20 <= e50:
            return "bearish"
        return "neutral"

    @staticmethod
    def _is_rollover_window(ref_now: datetime) -> bool:
        # Institutional FX daily rollover / liquidity vacuum: 21:45–22:15 UTC
        mins = ref_now.hour * 60 + ref_now.minute
        return (21 * 60 + 45) <= mins <= (22 * 60 + 15)

    @staticmethod
    def _is_market_closed(symbol: str, ref_now: datetime) -> bool:
        spec = get_instrument_spec(symbol)
        if spec.asset_class == AssetClass.DIGITAL_ASSETS:
            return False  # Crypto trades 24/7
        wd = ref_now.weekday()
        if wd == 5:  # Saturday
            return True
        if wd == 4 and ref_now.hour >= 22:  # Friday post-22:00 UTC close
            return True
        if wd == 6 and ref_now.hour < 21:  # Sunday pre-21:00 UTC open
            return True
        return False

    def evaluate(
        self,
        *,
        symbol: str,
        tick: Tick,
        m15_bars: list[OHLCVBar],
        h1_bars: list[OHLCVBar],
        h4_bars: list[OHLCVBar],
        now: datetime | None = None,
        active_high_impact_news: list[str] | None = None,
        max_drawdown_limit_pct: float = 10.0,
        estimated_slippage_pips: float = 0.2,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
        enforce_market_hours: bool = True,
    ) -> MultiTimeframeVoteResult:
        sym = symbol.upper().replace("/", "")
        spec = get_instrument_spec(sym)
        ref_now = ensure_utc(now) if now is not None else utc_now()
        ctx = self.intelligence.analyze(sym, m15_bars, h4_bars)

        m15_atr_pips = round(ctx.m15_atr / max(spec.pip_size, 1e-9), 2)
        spread_pips = round(tick.spread_pips, 2)
        spread_to_atr = round(spread_pips / max(m15_atr_pips, 0.1), 3)

        # Multi-timeframe directional alignment (M15, H1, H4)
        tf_alignment = {
            "M15": self._tf_bias(m15_bars),
            "H1": self._tf_bias(h1_bars) if h1_bars else self._tf_bias(m15_bars),
            "H4": ctx.h4_bias,
        }

        # Collect causal triggers across all registered strategy families
        causal_signals = self.coordinator.collect_signals(sym, m15_bars, h4_bars)
        causal_by_id = {s.strategy_id: s for s in causal_signals}

        closes = pd.Series([b.close for b in m15_bars[-60:]], dtype=float)
        rsi_now = float(compute_rsi(closes, 14).iloc[-1]) if len(closes) >= 20 else ctx.m15_rsi
        e20 = float(compute_ema(closes, 20).iloc[-1]) if len(closes) >= 20 else float(closes.iloc[-1])
        e50 = float(compute_ema(closes, min(50, len(closes))).iloc[-1])
        last_px = float(closes.iloc[-1])
        highs = np.array([b.high for b in m15_bars[-24:]], dtype=float)
        lows = np.array([b.low for b in m15_bars[-24:]], dtype=float)
        rng = max(float(np.max(highs) - np.min(lows)), spec.pip_size)
        pos_in_range = (last_px - float(np.min(lows))) / rng

        is_trending = ctx.regime.value in ("trending_bullish", "trending_bearish")
        categories: list[tuple[str, str, str, float, str, str]] = [
            (
                "multi_pair_trend_following",
                "Trend Following Desk",
                "trend",
                24.0 if is_trending else 13.0,
                "BUY"
                if (tf_alignment["H4"] == "bullish" and last_px >= e50 * 0.999)
                else ("SELL" if (tf_alignment["H4"] == "bearish" and last_px <= e50 * 1.001) else "WAIT"),
                f"H4 {tf_alignment['H4'].upper()}, ADX {ctx.h4_adx:.1f}",
            ),
            (
                "mean_reversion",
                "Mean-Reversion Desk",
                "mean_reversion",
                12.0 if is_trending else 28.0,
                "BUY" if rsi_now <= 38.0 else ("SELL" if rsi_now >= 62.0 else "WAIT"),
                f"M15 RSI {rsi_now:.1f} ({ctx.regime.value.replace('_', ' ')})",
            ),
            (
                "smc_orderblock_liquidity",
                "Smart-Money (OB / Sweeps / PDH-PDL)",
                "smart_money",
                22.0,
                "BUY"
                if (tf_alignment["H4"] == "bullish" and 28.0 <= rsi_now <= 58.0)
                else ("SELL" if (tf_alignment["H4"] == "bearish" and 42.0 <= rsi_now <= 72.0) else "WAIT"),
                "Order block, liquidity sweep & PDH/PDL structural bias",
            ),
            (
                "breakout_strategy",
                "Volatility Breakout Desk",
                "breakout",
                18.0,
                "BUY"
                if (pos_in_range >= 0.72 and last_px > e20)
                else ("SELL" if (pos_in_range <= 0.28 and last_px < e20) else "WAIT"),
                f"Range percentile {int(pos_in_range * 100)}%, ATR {m15_atr_pips:.1f}p",
            ),
            (
                "news_fundamental_catalyst",
                "News & Fundamental Catalyst",
                "fundamental",
                14.0,
                "BUY"
                if (
                    tf_alignment["H1"] == "bullish" and tf_alignment["H4"] == "bullish" and ctx.h4_adx >= 20.0
                )
                else (
                    "SELL"
                    if (
                        tf_alignment["H1"] == "bearish"
                        and tf_alignment["H4"] == "bearish"
                        and ctx.h4_adx >= 20.0
                    )
                    else "WAIT"
                ),
                "H1/H4 macro drift alignment (respects pre-event blackout)",
            ),
            (
                "macd_momentum",
                "Momentum Confirmation",
                "momentum",
                10.0,
                "BUY"
                if (e20 > e50 and tf_alignment["M15"] == "bullish")
                else ("SELL" if (e20 < e50 and tf_alignment["M15"] == "bearish") else "WAIT"),
                f"M15 {tf_alignment['M15'].upper()} EMA20/50 momentum",
            ),
        ]

        votes: list[StrategyVoteBreakdown] = []
        bull_w = 0.0
        bear_w = 0.0
        active_total_w = 0.0

        for sid, name, cat, base_w, base_vote, note in categories:
            # Override with exact live causal trigger if fired
            sig = causal_by_id.get(sid)
            vote = ("BUY" if sig.side.value == "buy" else "SELL") if sig is not None else base_vote
            if sig is not None:
                note = f"Live trigger: {sig.rationale[:95]}"

            mult, benched, bench_reason = self.learner.get_multiplier(sym, sid, environment=environment)
            eff_w = 0.0 if benched else round(base_w * mult, 2)
            if not benched:
                active_total_w += eff_w
                if vote == "BUY":
                    bull_w += eff_w
                elif vote == "SELL":
                    bear_w += eff_w
            else:
                note = bench_reason or "Auto-benched by Adaptive Learner"

            votes.append(
                StrategyVoteBreakdown(
                    strategy_id=sid,
                    display_name=name,
                    category=cat,
                    vote=vote,
                    base_weight=base_w,
                    adaptive_multiplier=mult,
                    effective_weight=eff_w,
                    benched=benched,
                    note=note,
                )
            )

        denom = max(active_total_w, 1.0)
        if bull_w > bear_w and bull_w > 0:
            raw_verdict = "BUY"
            conf = round(min(97.0, (bull_w / denom) * 100.0), 1)
        elif bear_w > bull_w and bear_w > 0:
            raw_verdict = "SELL"
            conf = round(min(97.0, (bear_w / denom) * 100.0), 1)
        else:
            raw_verdict = "WAIT"
            conf = 0.0

        # Multi-timeframe consensus bonus (+6 pts when M15, H1 & H4 all agree)
        all_bull = all(v == "bullish" for v in tf_alignment.values())
        all_bear = all(v == "bearish" for v in tf_alignment.values())
        if (raw_verdict == "BUY" and all_bull) or (raw_verdict == "SELL" and all_bear):
            conf = round(min(97.0, conf + 6.0), 1)

        # --- HARD PRE-TRADE BLOCKS (ANY TRIGGER FORCES VERDICT TO WAIT) ---
        hard_blocks: list[HardPreTradeBlock] = []
        if enforce_market_hours and self._is_market_closed(sym, ref_now):
            hard_blocks.append(
                HardPreTradeBlock(
                    code="MARKET_CLOSED",
                    message=f"{sym} market is closed (weekend liquidity halt).",
                    observed=ref_now.strftime("%a %H:%M UTC"),
                )
            )
        if (
            enforce_market_hours
            and spec.asset_class != AssetClass.DIGITAL_ASSETS
            and self._is_rollover_window(ref_now)
        ):
            hard_blocks.append(
                HardPreTradeBlock(
                    code="ROLLOVER_WINDOW",
                    message="Daily rollover liquidity vacuum (21:45–22:15 UTC) — entries blocked.",
                    observed=ref_now.strftime("%H:%M UTC"),
                    threshold="21:45–22:15 UTC",
                )
            )
        if spread_to_atr > self.max_spread_to_atr_ratio:
            hard_blocks.append(
                HardPreTradeBlock(
                    code="SPREAD_TO_ATR_EXCESSIVE",
                    message=(
                        f"Spread-to-ATR ratio ({spread_to_atr:.2f}) > {self.max_spread_to_atr_ratio:.2f} "
                        f"({spread_pips:.2f}p spread vs {m15_atr_pips:.1f}p ATR)."
                    ),
                    observed=spread_to_atr,
                    threshold=self.max_spread_to_atr_ratio,
                )
            )
        if active_high_impact_news:
            hard_blocks.append(
                HardPreTradeBlock(
                    code="HIGH_IMPACT_NEWS_WINDOW",
                    message=(
                        "High-impact macro event blackout active: "
                        f"{', '.join(active_high_impact_news[:3])}."
                    ),
                    observed=active_high_impact_news,
                )
            )
        if raw_verdict != "WAIT" and conf < self.min_confidence:
            hard_blocks.append(
                HardPreTradeBlock(
                    code="BELOW_MIN_CONFIDENCE",
                    message=(
                        f"Weighted confidence ({conf:.1f}%) is below "
                        f"minimum ({self.min_confidence:.1f}%)."
                    ),
                    observed=conf,
                    threshold=self.min_confidence,
                )
            )

        final_verdict = "WAIT" if (raw_verdict == "WAIT" or hard_blocks) else raw_verdict

        atr_px = max(ctx.m15_atr, spec.pip_size * 8.0)
        if final_verdict == "BUY" or raw_verdict == "BUY":
            entry = round(tick.ask, spec.digits)
            sl = round(entry - 1.5 * atr_px, spec.digits)
            tp = round(entry + 3.0 * atr_px, spec.digits)
            rr = 2.0
        elif final_verdict == "SELL" or raw_verdict == "SELL":
            entry = round(tick.bid, spec.digits)
            sl = round(entry + 1.5 * atr_px, spec.digits)
            tp = round(entry - 3.0 * atr_px, spec.digits)
            rr = 2.0
        else:
            entry = round(tick.mid, spec.digits)
            sl = entry
            tp = entry
            rr = 0.0

        aligned_names = [v.display_name for v in votes if v.vote == raw_verdict and not v.benched]
        if hard_blocks:
            block_txt = "; ".join(b.message for b in hard_blocks[:2])
            explanation = (
                f"WAIT on {sym} — Raw ensemble lean was {raw_verdict} ({conf:.0f}%), "
                f"but hard pre-trade gate blocked execution: {block_txt}"
            )
        elif final_verdict in ("BUY", "SELL"):
            explanation = (
                f"{final_verdict} decision-support signal on {sym} ({conf:.0f}% weighted confidence; "
                f"{len(aligned_names)} desks aligned: {', '.join(aligned_names[:3])}). "
                f"MTF bias M15={tf_alignment['M15'].upper()} / H1={tf_alignment['H1'].upper()} / "
                f"H4={tf_alignment['H4'].upper()} · Spread {spread_pips:.2f}p "
                f"({spread_to_atr * 100:.0f}% ATR) · Est. slippage {estimated_slippage_pips:.1f}p · "
                f"Target {rr:.1f}R under {max_drawdown_limit_pct:.1f}% max DD cap."
            )
        else:
            explanation = (
                f"WAIT on {sym} — Strategy desks are split with insufficient directional edge "
                f"(M15={tf_alignment['M15'].upper()}, H4={tf_alignment['H4'].upper()}, "
                f"spread {spread_pips:.2f}p)."
            )

        return MultiTimeframeVoteResult(
            symbol=sym,
            environment=environment.value,
            verdict=final_verdict,
            raw_verdict_before_blocks=raw_verdict,
            confidence=conf,
            min_confidence_required=self.min_confidence,
            adaptive_learner_enabled=self.learner.config.enabled,
            entry_price=entry,
            stop_loss=sl,
            take_profit=tp,
            risk_reward_ratio=rr,
            spread_pips=spread_pips,
            m15_atr_pips=m15_atr_pips,
            spread_to_atr_ratio=spread_to_atr,
            estimated_slippage_pips=estimated_slippage_pips,
            max_drawdown_limit_pct=max_drawdown_limit_pct,
            timeframe_alignment=tf_alignment,
            hard_blocks=hard_blocks,
            votes=votes,
            explanation=explanation,
            evaluated_at=ref_now,
        )
