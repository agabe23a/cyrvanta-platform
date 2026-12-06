"""News & Fundamental Catalyst Strategy (Post-Event Drift + Macro Regime Filter — Additive)."""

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
from trading.intelligence.indicators import compute_atr, compute_ema
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.historical import bars_to_dataframe
from trading.strategies.base import BaseStrategy


class NewsFundamentalCatalystStrategy(BaseStrategy):
    """Captures institutional post-catalyst momentum drift when volatility & HTF macro bias align.

    Strictly designed as decision support; pre-event high-impact blackout enforcement happens
    both in the Voting Engine hard pre-trade gate and in RiskEngine.
    """

    strategy_id = "news_fundamental_catalyst"
    version = "1.0.0"
    supported_symbols: tuple[str, ...] = ALL_GLOBAL_INSTRUMENTS
    entry_timeframe = Timeframe.M15
    context_timeframe = Timeframe.H4

    @classmethod
    def default_parameters(cls) -> dict[str, Any]:
        return {
            "ema_fast": 12,
            "ema_slow": 34,
            "atr_period": 14,
            "body_expansion_ratio": 0.95,
            "min_adx": 21.0,
            "atr_sl_multiplier": 1.7,
            "min_sl_pips": 10.0,
            "max_sl_pips": 90.0,
            "reward_risk_ratio": 2.1,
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
        if ctx.h4_adx < float(self._parameters["min_adx"]):
            return None

        spec = get_instrument_spec(sym)
        if ctx.current_spread_pips > spec.default_max_spread_pips * 0.85:
            return None

        df = bars_to_dataframe(m15_bars)
        atr = compute_atr(df, int(self._parameters["atr_period"]))
        ema_f = compute_ema(df["close"], int(self._parameters["ema_fast"]))
        ema_s = compute_ema(df["close"], int(self._parameters["ema_slow"]))

        curr_atr = float(atr.iloc[-1])
        if pd.isna(curr_atr) or curr_atr <= 0:
            return None

        c_open = float(df["open"].iloc[-1])
        c_close = float(df["close"].iloc[-1])
        body = abs(c_close - c_open)
        min_body = curr_atr * float(self._parameters["body_expansion_ratio"])

        ef = float(ema_f.iloc[-1])
        es = float(ema_s.iloc[-1])

        side: OrderSide | None = None
        if ctx.h4_bias == "bullish" and ef > es and c_close > c_open and body >= min_body:
            side = OrderSide.BUY
        elif ctx.h4_bias == "bearish" and ef < es and c_close < c_open and body >= min_body:
            side = OrderSide.SELL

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
            sl = round(c_close - sl_dist, spec.digits)
            tp = round(c_close + tp_dist, spec.digits)
        else:
            sl = round(c_close + sl_dist, spec.digits)
            tp = round(c_close - tp_dist, spec.digits)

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
            confidence=0.77,
            rationale=(
                f"Macro Catalyst {side.value.upper()} drift confirmed (H4 {ctx.h4_bias}, "
                f"ADX {ctx.h4_adx:.1f}, impulse {body / curr_atr:.2f}×ATR, SL {sl_pips:.1f}p, {rr:.1f}R)."
            ),
            market_context=ctx,
            strategy_parameters=self.parameters,
        )
