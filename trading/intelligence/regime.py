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
            ts = m15_bars[-1].timestamp if m15_bars else h4_bars[-1].timestamp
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
        if atr_median > 0 and m15_atr_val > atr_median * 2.2:
            vol_regime = "high"
        elif atr_median > 0 and m15_atr_val < atr_median * 0.55:
            vol_regime = "low"
        else:
            vol_regime = "normal"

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
            notes=notes,
        )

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
