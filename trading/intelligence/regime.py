"""Market Intelligence Engine: multi-timeframe trend/volatility regime detection & advisory insights.

IMPORTANT: Market Intelligence outputs are strictly advisory. They NEVER independently
authorize orders or bypass the deterministic Risk Engine.
"""

from __future__ import annotations

import pandas as pd

from shared.constants.markets import MarketRegime, get_instrument_spec
from shared.models.trading import AIInsight, MarketContext, OHLCVBar
from trading.intelligence.indicators import compute_adx, compute_atr, compute_ema, compute_rsi
from trading.market_data.historical import bars_to_dataframe


class MarketIntelligenceEngine:
    """Analyzes H4 directional context and M15 market structure to classify market regimes."""

    def __init__(
        self,
        h4_ema_fast: int = 20,
        h4_ema_slow: int = 50,
        h4_adx_period: int = 14,
        h4_min_adx: float = 18.0,
        m15_ema_fast: int = 9,
        m15_ema_slow: int = 21,
        m15_atr_period: int = 14,
        m15_rsi_period: int = 14,
    ) -> None:
        self.h4_ema_fast = h4_ema_fast
        self.h4_ema_slow = h4_ema_slow
        self.h4_adx_period = h4_adx_period
        self.h4_min_adx = h4_min_adx
        self.m15_ema_fast = m15_ema_fast
        self.m15_ema_slow = m15_ema_slow
        self.m15_atr_period = m15_atr_period
        self.m15_rsi_period = m15_rsi_period

    def analyze(
        self,
        symbol: str,
        m15_bars: list[OHLCVBar],
        h4_bars: list[OHLCVBar],
    ) -> MarketContext:
        """Compute quantitative market context using strictly completed bars."""
        sym = symbol.upper().replace("/", "")
        spec = get_instrument_spec(sym)

        if not m15_bars or len(m15_bars) < max(self.m15_ema_slow, self.m15_atr_period) + 5:
            from shared.utilities.time_utils import utc_now

            ts = m15_bars[-1].timestamp if m15_bars else (h4_bars[-1].timestamp if h4_bars else utc_now())
            return MarketContext(
                symbol=sym,
                timestamp=ts,
                regime=MarketRegime.INSUFFICIENT_DATA,
                h4_bias="neutral",
                h4_ema_fast=0.0,
                h4_ema_slow=0.0,
                h4_adx=0.0,
                m15_ema_fast=0.0,
                m15_ema_slow=0.0,
                m15_atr=0.0,
                m15_rsi=50.0,
                current_spread_pips=m15_bars[-1].spread_pips if m15_bars else 0.0,
                notes="Insufficient M15 history for indicator warmup.",
            )

        current_m15 = m15_bars[-1]
        # Strictly filter H4 bars to those closed at or before current M15 bar (zero look-ahead)
        eligible_h4 = [b for b in h4_bars if b.timestamp <= current_m15.timestamp]
        if len(eligible_h4) < self.h4_ema_slow + 2:
            return MarketContext(
                symbol=sym,
                timestamp=current_m15.timestamp,
                regime=MarketRegime.INSUFFICIENT_DATA,
                h4_bias="neutral",
                h4_ema_fast=0.0,
                h4_ema_slow=0.0,
                h4_adx=0.0,
                m15_ema_fast=0.0,
                m15_ema_slow=0.0,
                m15_atr=0.0,
                m15_rsi=50.0,
                current_spread_pips=current_m15.spread_pips,
                notes="Insufficient closed H4 history for directional context.",
            )

        h4_df = bars_to_dataframe(eligible_h4)
        m15_df = bars_to_dataframe(m15_bars)

        return self.analyze_dataframes(sym, m15_df, h4_df, pip_size=spec.pip_size)

    def analyze_dataframes(
        self,
        symbol: str,
        m15_df: pd.DataFrame,
        h4_df: pd.DataFrame,
        *,
        pip_size: float = 0.0001,
    ) -> MarketContext:
        """Fast DataFrame variant used by both live analysis and backtesting."""
        h4_fast = compute_ema(h4_df["close"], self.h4_ema_fast)
        h4_slow = compute_ema(h4_df["close"], self.h4_ema_slow)
        h4_adx = compute_adx(h4_df, self.h4_adx_period)

        m15_fast = compute_ema(m15_df["close"], self.m15_ema_fast)
        m15_slow = compute_ema(m15_df["close"], self.m15_ema_slow)
        m15_atr = compute_atr(m15_df, self.m15_atr_period)
        m15_rsi = compute_rsi(m15_df["close"], self.m15_rsi_period)

        h4_fast_val = float(h4_fast.iloc[-1])
        h4_fast_prev = float(h4_fast.iloc[-2])
        h4_slow_val = float(h4_slow.iloc[-1])
        h4_close_val = float(h4_df["close"].iloc[-1])
        h4_adx_val = float(h4_adx.iloc[-1])

        m15_fast_val = float(m15_fast.iloc[-1])
        m15_slow_val = float(m15_slow.iloc[-1])
        m15_atr_val = float(m15_atr.iloc[-1])
        m15_rsi_val = float(m15_rsi.iloc[-1])
        spread_pips = float(m15_df["spread_pips"].iloc[-1])
        current_ts = m15_df.index[-1].to_pydatetime()

        # Volatility classification against rolling median ATR
        atr_median = float(m15_atr.tail(96).median()) if len(m15_atr) >= 20 else m15_atr_val
        atr_ratio = round(m15_atr_val / atr_median, 3) if atr_median > 0 else 1.0
        if atr_median > 0 and m15_atr_val > atr_median * 2.2:
            vol_regime = "high"
        elif atr_median > 0 and m15_atr_val < atr_median * 0.55:
            vol_regime = "low"
        else:
            vol_regime = "normal"

        # Momentum regime from RSI + M15 EMA alignment
        if m15_rsi_val >= 65.0 and m15_fast_val > m15_slow_val:
            momentum_regime = "strong_bullish"
        elif m15_rsi_val >= 54.0 and m15_fast_val >= m15_slow_val:
            momentum_regime = "bullish"
        elif m15_rsi_val <= 35.0 and m15_fast_val < m15_slow_val:
            momentum_regime = "strong_bearish"
        elif m15_rsi_val <= 46.0 and m15_fast_val <= m15_slow_val:
            momentum_regime = "bearish"
        else:
            momentum_regime = "neutral"

        # Liquidity & market stress scoring (spread-to-ATR ratio + volatility expansion)
        atr_pips = m15_atr_val / max(pip_size, 1e-9)
        spread_to_atr = spread_pips / max(atr_pips, 0.1)
        if spread_to_atr >= 0.45:
            liquidity_regime = "stressed"
        elif spread_to_atr >= 0.25:
            liquidity_regime = "thin"
        elif spread_to_atr <= 0.10:
            liquidity_regime = "high"
        else:
            liquidity_regime = "normal"

        stress_score = round(
            min(
                1.0,
                max(0.0, 0.45 * max(0.0, (atr_ratio - 1.0) / 2.0) + 0.55 * min(1.0, spread_to_atr / 0.5)),
            ),
            3,
        )

        # Previous regime transition check (1 H4 step earlier if available)
        prev_regime: MarketRegime | None = None
        if len(h4_fast) >= 3 and len(h4_slow) >= 3 and len(h4_adx) >= 2:
            pf = float(h4_fast.iloc[-2])
            ps = float(h4_slow.iloc[-2])
            pc = float(h4_df["close"].iloc[-2])
            pa = float(h4_adx.iloc[-2])
            if pf > ps and pc > pf and pa >= self.h4_min_adx:
                prev_regime = MarketRegime.TRENDING_BULLISH
            elif pf < ps and pc < pf and pa >= self.h4_min_adx:
                prev_regime = MarketRegime.TRENDING_BEARISH
            else:
                prev_regime = MarketRegime.RANGING

        # H4 Directional Bias
        h4_slope_up = h4_fast_val > h4_fast_prev
        h4_slope_down = h4_fast_val < h4_fast_prev
        ema_sep_pips = abs(h4_fast_val - h4_slow_val) / pip_size

        if (
            h4_fast_val > h4_slow_val
            and h4_close_val > h4_fast_val
            and h4_slope_up
            and h4_adx_val >= self.h4_min_adx
        ):
            h4_bias = "bullish"
            regime = MarketRegime.HIGH_VOLATILITY if vol_regime == "high" else MarketRegime.TRENDING_BULLISH
            notes = (
                f"H4 bullish alignment (EMA{self.h4_ema_fast}>{self.h4_ema_slow}, "
                f"sep={ema_sep_pips:.1f}p, ADX={h4_adx_val:.1f})."
            )
        elif (
            h4_fast_val < h4_slow_val
            and h4_close_val < h4_fast_val
            and h4_slope_down
            and h4_adx_val >= self.h4_min_adx
        ):
            h4_bias = "bearish"
            regime = MarketRegime.HIGH_VOLATILITY if vol_regime == "high" else MarketRegime.TRENDING_BEARISH
            notes = (
                f"H4 bearish alignment (EMA{self.h4_ema_fast}<{self.h4_ema_slow}, "
                f"sep={ema_sep_pips:.1f}p, ADX={h4_adx_val:.1f})."
            )
        else:
            h4_bias = "neutral"
            regime = MarketRegime.HIGH_VOLATILITY if vol_regime == "high" else MarketRegime.RANGING
            notes = f"H4 non-trending or weak trend (ADX={h4_adx_val:.1f}, sep={ema_sep_pips:.1f}p)."

        return MarketContext(
            symbol=symbol,
            timestamp=current_ts,
            regime=regime,
            h4_bias=h4_bias,
            h4_ema_fast=round(h4_fast_val, 5),
            h4_ema_slow=round(h4_slow_val, 5),
            h4_adx=round(h4_adx_val, 2),
            m15_ema_fast=round(m15_fast_val, 5),
            m15_ema_slow=round(m15_slow_val, 5),
            m15_atr=round(m15_atr_val, 6),
            m15_rsi=round(m15_rsi_val, 2),
            current_spread_pips=round(spread_pips, 2),
            volatility_regime=vol_regime,
            momentum_regime=momentum_regime,
            liquidity_regime=liquidity_regime,
            stress_score=stress_score,
            atr_to_median_ratio=atr_ratio,
            previous_regime=prev_regime,
            regime_changed=bool(prev_regime is not None and prev_regime != regime),
            notes=notes,
        )

    def validate_regime_history(
        self,
        symbol: str,
        m15_bars: list[OHLCVBar],
        h4_bars: list[OHLCVBar],
        *,
        sample_stride: int = 16,
    ) -> dict[str, object]:
        """Historically validate regime persistence, transitions & forward return separation."""
        sym = symbol.upper().replace("/", "")
        min_m15 = max(self.m15_ema_slow, self.m15_atr_period) + 10
        if len(m15_bars) < min_m15 + sample_stride:
            return {
                "symbol": sym,
                "samples_evaluated": 0,
                "regime_counts": {},
                "transition_count": 0,
                "persistence_pct": 0.0,
                "avg_forward_return_bps_by_regime": {},
            }

        counts: dict[str, int] = {}
        fwd_returns: dict[str, list[float]] = {}
        transitions = 0
        prev_r: str | None = None
        evaluated = 0
        for idx in range(min_m15, len(m15_bars) - sample_stride, max(1, sample_stride)):
            sub_m15 = m15_bars[max(0, idx - 160) : idx + 1]
            ctx = self.analyze(sym, sub_m15, h4_bars)
            r_val = ctx.regime.value
            counts[r_val] = counts.get(r_val, 0) + 1
            if prev_r is not None and prev_r != r_val:
                transitions += 1
            prev_r = r_val
            evaluated += 1
            c0 = m15_bars[idx].close
            c1 = m15_bars[idx + sample_stride].close
            if c0 > 0:
                fwd_returns.setdefault(r_val, []).append(((c1 - c0) / c0) * 10_000.0)

        persistence_pct = (
            round((1.0 - (transitions / max(1, evaluated - 1))) * 100.0, 2) if evaluated > 1 else 100.0
        )
        avg_fwd = {
            k: round(sum(v) / len(v), 2) for k, v in fwd_returns.items() if v
        }
        return {
            "symbol": sym,
            "samples_evaluated": evaluated,
            "regime_counts": counts,
            "transition_count": transitions,
            "persistence_pct": persistence_pct,
            "avg_forward_return_bps_by_regime": avg_fwd,
        }

    def generate_advisory_insight(self, context: MarketContext) -> AIInsight:
        """Convert quantitative regime detection into an explicit advisory-only insight."""
        if context.regime == MarketRegime.TRENDING_BULLISH:
            conf = min(0.92, max(0.55, 0.50 + (context.h4_adx / 100.0)))
            headline = "Bullish Momentum Detected"
            summary = (
                f"{context.symbol} shows H4 bullish trend alignment (ADX {context.h4_adx:.1f}, "
                f"M15 RSI {context.m15_rsi:.1f}). Advisory only — all orders remain subject to Risk Engine."
            )
        elif context.regime == MarketRegime.TRENDING_BEARISH:
            conf = min(0.92, max(0.55, 0.50 + (context.h4_adx / 100.0)))
            headline = "Bearish Momentum Detected"
            summary = (
                f"{context.symbol} shows H4 bearish trend alignment (ADX {context.h4_adx:.1f}, "
                f"M15 RSI {context.m15_rsi:.1f}). Advisory only — all orders remain subject to Risk Engine."
            )
        elif context.regime == MarketRegime.HIGH_VOLATILITY:
            conf = 0.70
            headline = "Elevated Volatility Regime"
            summary = (
                f"{context.symbol} M15 ATR is elevated relative to baseline. "
                f"Tighter spread/risk scrutiny advised."
            )
        else:
            conf = 0.60
            headline = "Range / Low Directional Conviction"
            summary = (
                f"{context.symbol} lacks a confirmed H4 trend (ADX {context.h4_adx:.1f}). "
                f"Trend-following entries are suppressed."
            )

        return AIInsight(
            symbol=context.symbol,
            timestamp=context.timestamp,
            headline=headline,
            summary=summary,
            regime=context.regime,
            confidence=round(conf, 2),
            advisory_only=True,
            metrics={
                "h4_bias": context.h4_bias,
                "h4_adx": context.h4_adx,
                "m15_atr": context.m15_atr,
                "m15_rsi": context.m15_rsi,
                "spread_pips": context.current_spread_pips,
            },
        )
