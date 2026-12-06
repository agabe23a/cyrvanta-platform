"""Validated Mean Reversion Strategy (v1.0.0) for ranging FX market regimes."""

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
from trading.intelligence.indicators import compute_atr, compute_rsi
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.historical import bars_to_dataframe
from trading.strategies.base import BaseStrategy


class MeanReversionStrategy(BaseStrategy):
    """Bollinger Z-score + RSI mean-reversion strategy restricted to ranging regimes.

    Only generates signals when higher-timeframe H4 bias is non-trending/ranging
    (preventing fighting strong macro trends), price stretches beyond ±z_threshold
    from the rolling mean, RSI confirms exhaustion, and candle closes back inward.
    """

    strategy_id = "mean_reversion"
    version = "1.0.0"
    supported_symbols = ALL_GLOBAL_INSTRUMENTS
    entry_timeframe = Timeframe.M15
    context_timeframe = Timeframe.H4

    @classmethod
    def default_parameters(cls) -> dict[str, Any]:
        return {
            "bb_period": 20,
            "z_entry_threshold": 1.85,
            "rsi_period": 14,
            "rsi_oversold": 34.0,
            "rsi_overbought": 66.0,
            "atr_period": 14,
            "atr_sl_multiplier": 1.6,
            "min_sl_pips": 10.0,
            "max_sl_pips": 65.0,
            "reward_risk_ratio": 1.8,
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
        if sym not in self.supported_symbols:
            return None
        bb_period = int(self._parameters["bb_period"])
        if len(m15_bars) < max(bb_period, int(self._parameters["atr_period"])) + 5:
            return None

        ctx = market_context or self._intelligence.analyze(sym, m15_bars, h4_bars)
        # Only trade mean reversion in RANGING regimes (do not fade strong trends)
        if ctx.regime != MarketRegime.RANGING:
            return None

        spec = get_instrument_spec(sym)
        if ctx.current_spread_pips > spec.default_max_spread_pips:
            return None

        df = bars_to_dataframe(m15_bars)
        close = df["close"]
        mean = close.rolling(bb_period).mean()
        std = close.rolling(bb_period).std(ddof=0)
        atr = compute_atr(df, int(self._parameters["atr_period"]))
        rsi = compute_rsi(close, int(self._parameters["rsi_period"]))

        curr_mean = float(mean.iloc[-1])
        curr_std = float(std.iloc[-1])
        curr_close = float(close.iloc[-1])
        prev_close = float(close.iloc[-2])
        curr_open = float(df["open"].iloc[-1])
        curr_atr = float(atr.iloc[-1])
        curr_rsi = float(rsi.iloc[-1])

        if pd.isna(curr_std) or curr_std <= 0 or pd.isna(curr_atr) or curr_atr <= 0:
            return None

        z_prev = (prev_close - float(mean.iloc[-2])) / float(std.iloc[-2]) if float(std.iloc[-2]) > 0 else 0.0
        z_curr = (curr_close - curr_mean) / curr_std
        z_thr = float(self._parameters["z_entry_threshold"])

        side: OrderSide | None = None
        if (
            (z_curr <= -z_thr or z_prev <= -z_thr)
            and curr_rsi <= float(self._parameters["rsi_oversold"])
            and curr_close >= curr_open
        ):
            side = OrderSide.BUY
        elif (
            (z_curr >= z_thr or z_prev >= z_thr)
            and curr_rsi >= float(self._parameters["rsi_overbought"])
            and curr_close <= curr_open
        ):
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
        tp_dist = max(sl_dist * rr, abs(curr_mean - curr_close))

        if side == OrderSide.BUY:
            sl = round(curr_close - sl_dist, spec.digits)
            tp = round(curr_close + tp_dist, spec.digits)
        else:
            sl = round(curr_close + sl_dist, spec.digits)
            tp = round(curr_close - tp_dist, spec.digits)

        quality = min(0.90, max(0.52, 0.45 + min(abs(z_curr), abs(z_prev)) * 0.16))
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
            confidence=round(quality, 3),
            rationale=(
                f"Mean-reversion {side.value} in ranging H4 regime: Z={z_curr:+.2f}, "
                f"RSI={curr_rsi:.1f}, SL={sl_pips:.1f}p, R:R={tp_dist / sl_dist:.2f}."
            ),
            market_context=ctx,
            strategy_parameters=self.parameters,
        )
