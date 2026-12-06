"""Strategy #4: MACD Momentum Crossover Strategy (v1.0.0) aligned with H4 trend & EMA50 filter."""

from __future__ import annotations

from typing import Any

import pandas as pd

from shared.constants.markets import (
    ALL_GLOBAL_INSTRUMENTS,
    MarketRegime,
    OrderSide,
    Timeframe,
    get_instrument_spec,
)
from shared.models.trading import MarketContext, OHLCVBar, TradeSignal
from trading.intelligence.indicators import compute_atr, compute_ema, compute_macd
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.historical import bars_to_dataframe
from trading.strategies.base import BaseStrategy


class MACDMomentumStrategy(BaseStrategy):
    """MACD(12,26,9) histogram zero-cross / signal crossover aligned with EMA50 and H4 bias."""

    strategy_id = "macd_momentum"
    version = "1.0.0"
    supported_symbols: tuple[str, ...] = ALL_GLOBAL_INSTRUMENTS
    entry_timeframe = Timeframe.M15
    context_timeframe = Timeframe.H4

    @classmethod
    def default_parameters(cls) -> dict[str, Any]:
        return {
            "macd_fast": 12,
            "macd_slow": 26,
            "macd_signal": 9,
            "trend_ema_period": 50,
            "atr_period": 14,
            "atr_sl_multiplier": 1.7,
            "min_sl_pips": 10.0,
            "max_sl_pips": 65.0,
            "reward_risk_ratio": 2.0,
        }

    def __init__(self, parameters: dict[str, Any] | None = None) -> None:
        super().__init__(parameters)
        self._intelligence = MarketIntelligenceEngine()

    def evaluate(
        self,
        symbol: str,
        m15_bars: list[OHLCVBar],
        h4_bars: list[OHLCVBar],
        market_context: MarketContext | None = None,
    ) -> TradeSignal | None:
        sym = symbol.upper().replace("/", "")
        if sym not in self.supported_symbols or len(m15_bars) < 55:
            return None

        ctx = market_context or self._intelligence.analyze(sym, m15_bars, h4_bars)
        if ctx.regime == MarketRegime.INSUFFICIENT_DATA:
            return None

        spec = get_instrument_spec(sym)
        if ctx.current_spread_pips > spec.default_max_spread_pips:
            return None

        df = bars_to_dataframe(m15_bars)
        macd_line, sig_line, hist = compute_macd(
            df["close"],
            fast=int(self._parameters["macd_fast"]),
            slow=int(self._parameters["macd_slow"]),
            signal=int(self._parameters["macd_signal"]),
        )
        trend_ema = compute_ema(df["close"], int(self._parameters["trend_ema_period"]))
        atr = compute_atr(df, int(self._parameters["atr_period"]))

        h_curr, h_prev = float(hist.iloc[-1]), float(hist.iloc[-2])
        m_curr, s_curr = float(macd_line.iloc[-1]), float(sig_line.iloc[-1])
        curr_close = float(df["close"].iloc[-1])
        ema_val = float(trend_ema.iloc[-1])
        curr_atr = float(atr.iloc[-1])

        if pd.isna(curr_atr) or curr_atr <= 0:
            return None

        side: OrderSide | None = None
        if h_prev <= 0 and h_curr > 0 and curr_close > ema_val and ctx.h4_bias != "bearish":
            side = OrderSide.BUY
        elif h_prev >= 0 and h_curr < 0 and curr_close < ema_val and ctx.h4_bias != "bullish":
            side = OrderSide.SELL

        if side is None:
            return None

        sl_pips = self.compute_volatility_stop_pips(
            spec=spec,
            atr_price=curr_atr,
            reference_price=curr_close,
            atr_multiplier=float(self._parameters["atr_sl_multiplier"]),
            min_sl_pips=float(self._parameters["min_sl_pips"]),
            max_sl_pips=float(self._parameters["max_sl_pips"]),
            spread_pips=ctx.current_spread_pips,
        )
        sl_dist = sl_pips * spec.pip_size
        rr = float(self._parameters["reward_risk_ratio"])
        tp_dist = sl_dist * rr

        if side == OrderSide.BUY:
            sl, tp = round(curr_close - sl_dist, spec.digits), round(curr_close + tp_dist, spec.digits)
        else:
            sl, tp = round(curr_close + sl_dist, spec.digits), round(curr_close - tp_dist, spec.digits)

        aligned_bonus = (
            0.12
            if (
                (side == OrderSide.BUY and ctx.h4_bias == "bullish")
                or (side == OrderSide.SELL and ctx.h4_bias == "bearish")
            )
            else 0.0
        )
        quality = min(0.92, round(0.62 + aligned_bonus + min(0.14, abs(h_curr) / curr_atr), 3))

        return TradeSignal(
            strategy_id=self.strategy_id,
            strategy_version=self.version,
            symbol=sym,
            timeframe=self.entry_timeframe,
            side=side,
            timestamp=ctx.timestamp,
            entry_price=round(curr_close, spec.digits),
            stop_loss=sl,
            take_profit=tp,
            confidence=quality,
            rationale=(
                f"MACD({self._parameters['macd_fast']},{self._parameters['macd_slow']},"
                f"{self._parameters['macd_signal']}) {side.value} histogram flip "
                f"(MACD={m_curr:.5f}, Sig={s_curr:.5f}) aligned with EMA50 & H4 {ctx.h4_bias}."
            ),
            market_context=ctx,
            strategy_parameters=self.parameters,
        )
