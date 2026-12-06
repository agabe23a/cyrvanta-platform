"""Milestone 1 Strategy: EUR/USD M15 Entry + H4 Directional Context Trend Following (v1.0.0)."""

from __future__ import annotations

from typing import Any

import pandas as pd

from shared.constants.markets import (
    MarketRegime,
    OrderSide,
    Timeframe,
    get_instrument_spec,
)
from shared.models.trading import MarketContext, OHLCVBar, TradeSignal
from trading.intelligence.indicators import compute_atr, compute_ema, compute_rsi
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.historical import bars_to_dataframe
from trading.strategies.base import BaseStrategy


class EURUSDTrendFollowingStrategy(BaseStrategy):
    """Multi-timeframe trend-following strategy for EUR/USD (M15 entry, H4 directional bias).

    Rules:
    1. H4 directional context (EMA20 vs EMA50 + ADX >= min_adx) must confirm a clear trend.
    2. M15 must align with H4 via either EMA9/EMA21 continuation pullback or fresh crossover.
    3. RSI filter prevents chasing exhausted extremes.
    4. ATR-derived Stop Loss and Take Profit enforce a strict minimum Reward:Risk floor.
    """

    strategy_id = "eurusd_trend_following"
    version = "1.0.0"
    supported_symbols: tuple[str, ...] = ("EURUSD",)
    entry_timeframe = Timeframe.M15
    context_timeframe = Timeframe.H4

    @classmethod
    def default_parameters(cls) -> dict[str, Any]:
        return {
            "h4_ema_fast": 20,
            "h4_ema_slow": 50,
            "h4_adx_period": 14,
            "h4_min_adx": 18.0,
            "m15_ema_fast": 9,
            "m15_ema_slow": 21,
            "m15_atr_period": 14,
            "m15_rsi_period": 14,
            "rsi_long_min": 42.0,
            "rsi_long_max": 72.0,
            "rsi_short_min": 28.0,
            "rsi_short_max": 58.0,
            "atr_sl_multiplier": 1.8,
            "min_sl_pips": 10.0,
            "max_sl_pips": 60.0,
            "reward_risk_ratio": 2.2,
            "max_spread_pips": 2.5,
            "pullback_tolerance_atr": 0.35,
        }

    def __init__(self, parameters: dict[str, Any] | None = None) -> None:
        super().__init__(parameters)
        self._intelligence = MarketIntelligenceEngine(
            h4_ema_fast=int(self._parameters["h4_ema_fast"]),
            h4_ema_slow=int(self._parameters["h4_ema_slow"]),
            h4_adx_period=int(self._parameters["h4_adx_period"]),
            h4_min_adx=float(self._parameters["h4_min_adx"]),
            m15_ema_fast=int(self._parameters["m15_ema_fast"]),
            m15_ema_slow=int(self._parameters["m15_ema_slow"]),
            m15_atr_period=int(self._parameters["m15_atr_period"]),
            m15_rsi_period=int(self._parameters["m15_rsi_period"]),
        )

    def evaluate(
        self,
        symbol: str,
        m15_bars: list[OHLCVBar],
        h4_bars: list[OHLCVBar],
        market_context: MarketContext | None = None,
    ) -> TradeSignal | None:
        sym = symbol.upper().replace("/", "")
        if sym not in self.supported_symbols:
            return None
        min_m15 = max(int(self._parameters["m15_ema_slow"]), int(self._parameters["m15_atr_period"])) + 5
        if len(m15_bars) < min_m15:
            return None

        ctx = market_context or self._intelligence.analyze(sym, m15_bars, h4_bars)
        m15_df = bars_to_dataframe(m15_bars)
        return self.evaluate_with_context(sym, m15_df, ctx)

    def evaluate_with_context(
        self,
        symbol: str,
        m15_df: pd.DataFrame,
        context: MarketContext,
    ) -> TradeSignal | None:
        """Fast causal evaluation given precomputed MarketContext and M15 DataFrame."""
        if context.regime not in (MarketRegime.TRENDING_BULLISH, MarketRegime.TRENDING_BEARISH):
            return None
        if context.current_spread_pips > float(self._parameters["max_spread_pips"]):
            return None

        spec = get_instrument_spec(symbol)
        ema_fast = compute_ema(m15_df["close"], int(self._parameters["m15_ema_fast"]))
        ema_slow = compute_ema(m15_df["close"], int(self._parameters["m15_ema_slow"]))
        atr = compute_atr(m15_df, int(self._parameters["m15_atr_period"]))
        rsi = compute_rsi(m15_df["close"], int(self._parameters["m15_rsi_period"]))

        curr_open = float(m15_df["open"].iloc[-1])
        curr_high = float(m15_df["high"].iloc[-1])
        curr_low = float(m15_df["low"].iloc[-1])
        curr_close = float(m15_df["close"].iloc[-1])
        prev_low = float(m15_df["low"].iloc[-2])
        prev_high = float(m15_df["high"].iloc[-2])

        ef_curr, ef_prev = float(ema_fast.iloc[-1]), float(ema_fast.iloc[-2])
        es_curr, es_prev = float(ema_slow.iloc[-1]), float(ema_slow.iloc[-2])
        atr_curr = float(atr.iloc[-1])
        rsi_curr = float(rsi.iloc[-1])

        if atr_curr <= 0 or pd.isna(atr_curr):
            return None

        tol = float(self._parameters["pullback_tolerance_atr"]) * atr_curr
        side: OrderSide | None = None
        trigger_desc = ""

        if context.h4_bias == "bullish":
            fresh_cross = ef_prev <= es_prev and ef_curr > es_curr
            pullback_bounce = (
                ef_curr > es_curr
                and (min(prev_low, curr_low) <= ef_curr + tol)
                and curr_close > curr_open
                and curr_close > ef_curr
            )
            rsi_ok = (
                float(self._parameters["rsi_long_min"]) <= rsi_curr <= float(self._parameters["rsi_long_max"])
            )
            if (fresh_cross or pullback_bounce) and rsi_ok:
                side = OrderSide.BUY
                trigger_desc = (
                    "M15 bullish EMA crossover" if fresh_cross else "M15 bullish pullback continuation"
                )

        elif context.h4_bias == "bearish":
            fresh_cross = ef_prev >= es_prev and ef_curr < es_curr
            pullback_bounce = (
                ef_curr < es_curr
                and (max(prev_high, curr_high) >= ef_curr - tol)
                and curr_close < curr_open
                and curr_close < ef_curr
            )
            rsi_ok = (
                float(self._parameters["rsi_short_min"])
                <= rsi_curr
                <= float(self._parameters["rsi_short_max"])
            )
            if (fresh_cross or pullback_bounce) and rsi_ok:
                side = OrderSide.SELL
                trigger_desc = (
                    "M15 bearish EMA crossover" if fresh_cross else "M15 bearish pullback continuation"
                )

        if side is None:
            return None

        # Volatility-adaptive SL / TP clamped to safe pip & spread bounds
        sl_pips = self.compute_volatility_stop_pips(
            spec=spec,
            atr_price=atr_curr,
            reference_price=curr_close,
            atr_multiplier=float(self._parameters["atr_sl_multiplier"]),
            min_sl_pips=float(self._parameters["min_sl_pips"]),
            max_sl_pips=float(self._parameters["max_sl_pips"]),
            spread_pips=context.current_spread_pips,
        )
        sl_dist = sl_pips * spec.pip_size
        rr = float(self._parameters["reward_risk_ratio"])
        tp_dist = sl_dist * rr

        if side == OrderSide.BUY:
            stop_loss = round(curr_close - sl_dist, spec.digits)
            take_profit = round(curr_close + tp_dist, spec.digits)
        else:
            stop_loss = round(curr_close + sl_dist, spec.digits)
            take_profit = round(curr_close - tp_dist, spec.digits)

        confidence = min(0.95, max(0.50, 0.50 + (context.h4_adx / 100.0)))
        rationale = (
            f"{trigger_desc} aligned with {context.h4_bias} H4 bias "
            f"(H4 ADX={context.h4_adx:.1f}, M15 RSI={rsi_curr:.1f}, "
            f"SL={sl_pips:.1f}p, R:R={rr:.2f})."
        )

        return TradeSignal(
            strategy_id=self.strategy_id,
            strategy_version=self.version,
            symbol=symbol,
            timeframe=self.entry_timeframe,
            side=side,
            timestamp=context.timestamp,
            entry_price=round(curr_close, spec.digits),
            stop_loss=stop_loss,
            take_profit=take_profit,
            confidence=round(confidence, 3),
            rationale=rationale,
            market_context=context,
            strategy_parameters=self.parameters,
        )
