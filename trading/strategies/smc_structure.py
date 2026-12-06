"""Strategy #6: Market Structure Break-of-Structure (BOS) & Retracement Pullback (v1.0.0)."""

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
from trading.intelligence.indicators import compute_atr
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.historical import bars_to_dataframe
from trading.strategies.base import BaseStrategy


class SmartMoneyStructureStrategy(BaseStrategy):
    """Swing Break-of-Structure (BOS) + 38.2%–68% Fibonacci discount/premium pullback confirmation."""

    strategy_id = "smc_structure_pullback"
    version = "1.0.0"
    supported_symbols: tuple[str, ...] = ALL_GLOBAL_INSTRUMENTS
    entry_timeframe = Timeframe.M15
    context_timeframe = Timeframe.H4

    @classmethod
    def default_parameters(cls) -> dict[str, Any]:
        return {
            "swing_lookback": 24,
            "bos_window": 8,
            "fib_min": 0.35,
            "fib_max": 0.70,
            "atr_period": 14,
            "atr_sl_multiplier": 1.6,
            "min_sl_pips": 10.0,
            "max_sl_pips": 65.0,
            "reward_risk_ratio": 2.3,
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
        lookback = int(self._parameters["swing_lookback"])
        bos_win = int(self._parameters["bos_window"])
        if sym not in self.supported_symbols or len(m15_bars) < lookback + bos_win + 6:
            return None

        ctx = market_context or self._intelligence.analyze(sym, m15_bars, h4_bars)
        if ctx.regime == MarketRegime.INSUFFICIENT_DATA:
            return None

        spec = get_instrument_spec(sym)
        if ctx.current_spread_pips > spec.default_max_spread_pips:
            return None

        df = bars_to_dataframe(m15_bars)
        atr = compute_atr(df, int(self._parameters["atr_period"]))
        curr_atr = float(atr.iloc[-1])
        if pd.isna(curr_atr) or curr_atr <= 0:
            return None

        # Structural reference swing prior to recent BOS impulse window
        prior_slice = df.iloc[-(lookback + bos_win) : -bos_win]
        recent_slice = df.iloc[-bos_win:-1]

        prior_swing_high = float(prior_slice["high"].max())
        prior_swing_low = float(prior_slice["low"].min())
        recent_high = float(recent_slice["high"].max())
        recent_low = float(recent_slice["low"].min())

        c_open = float(df["open"].iloc[-1])
        c_close = float(df["close"].iloc[-1])
        c_low = float(df["low"].iloc[-1])
        c_high = float(df["high"].iloc[-1])

        fib_min = float(self._parameters["fib_min"])
        fib_max = float(self._parameters["fib_max"])
        side: OrderSide | None = None
        retracement_pct = 0.0

        # Bullish BOS: recent leg broke above prior swing high, then pulled back into discount zone
        if recent_high > prior_swing_high and ctx.h4_bias != "bearish":
            leg_range = recent_high - prior_swing_low
            if leg_range > curr_atr * 1.5:
                retracement = (recent_high - c_low) / leg_range
                if fib_min <= retracement <= fib_max and c_close > c_open:
                    side = OrderSide.BUY
                    retracement_pct = round(retracement * 100.0, 1)

        # Bearish BOS: recent leg broke below prior swing low, then rallied into premium zone
        elif recent_low < prior_swing_low and ctx.h4_bias != "bullish":
            leg_range = prior_swing_high - recent_low
            if leg_range > curr_atr * 1.5:
                retracement = (c_high - recent_low) / leg_range
                if fib_min <= retracement <= fib_max and c_close < c_open:
                    side = OrderSide.SELL
                    retracement_pct = round(retracement * 100.0, 1)

        if side is None:
            return None

        sl_pips = self.compute_volatility_stop_pips(
            spec=spec,
            atr_price=curr_atr,
            reference_price=c_close,
            atr_multiplier=float(self._parameters["atr_sl_multiplier"]),
            min_sl_pips=float(self._parameters["min_sl_pips"]),
            max_sl_pips=float(self._parameters["max_sl_pips"]),
            spread_pips=ctx.current_spread_pips,
        )
        sl_dist = sl_pips * spec.pip_size
        rr = float(self._parameters["reward_risk_ratio"])
        tp_dist = sl_dist * rr

        if side == OrderSide.BUY:
            sl, tp = round(c_close - sl_dist, spec.digits), round(c_close + tp_dist, spec.digits)
        else:
            sl, tp = round(c_close + sl_dist, spec.digits), round(c_close - tp_dist, spec.digits)

        return TradeSignal(
            strategy_id=self.strategy_id,
            strategy_version=self.version,
            symbol=sym,
            timeframe=self.entry_timeframe,
            side=side,
            timestamp=ctx.timestamp,
            entry_price=round(c_close, spec.digits),
            stop_loss=sl,
            take_profit=tp,
            confidence=0.76,
            rationale=(
                f"Market Structure {side.value} BOS + {retracement_pct}% Fib discount/premium "
                f"rejection bar (H4 {ctx.h4_bias}, SL={sl_pips:.1f}p, R:R={rr:.2f})."
            ),
            market_context=ctx,
            strategy_parameters=self.parameters,
        )
