"""Strategy #5: Intraday EMA Ribbon Scalping Strategy (v1.0.0)."""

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
from trading.intelligence.indicators import compute_atr, compute_ema, compute_rsi
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.historical import bars_to_dataframe
from trading.strategies.base import BaseStrategy


class EMAScalpingStrategy(BaseStrategy):
    """Fast EMA 5/13/34 ribbon alignment with pullback rejection for active intraday sessions."""

    strategy_id = "ema_scalping"
    version = "1.0.0"
    supported_symbols: tuple[str, ...] = ALL_GLOBAL_INSTRUMENTS
    entry_timeframe = Timeframe.M15
    context_timeframe = Timeframe.H4

    @classmethod
    def default_parameters(cls) -> dict[str, Any]:
        return {
            "ema_fast": 5,
            "ema_mid": 13,
            "ema_slow": 34,
            "atr_period": 14,
            "rsi_period": 14,
            "atr_sl_multiplier": 1.35,
            "min_sl_pips": 8.0,
            "max_sl_pips": 35.0,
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
        if sym not in self.supported_symbols or len(m15_bars) < 42:
            return None

        ctx = market_context or self._intelligence.analyze(sym, m15_bars, h4_bars)
        if ctx.regime in (MarketRegime.INSUFFICIENT_DATA, MarketRegime.HIGH_VOLATILITY):
            return None

        spec = get_instrument_spec(sym)
        # Scalping strictly rejects elevated spreads relative to instrument specification
        if ctx.current_spread_pips > spec.default_max_spread_pips * 0.9:
            return None

        df = bars_to_dataframe(m15_bars)
        e5 = compute_ema(df["close"], int(self._parameters["ema_fast"]))
        e13 = compute_ema(df["close"], int(self._parameters["ema_mid"]))
        e34 = compute_ema(df["close"], int(self._parameters["ema_slow"]))
        atr = compute_atr(df, int(self._parameters["atr_period"]))
        rsi = compute_rsi(df["close"], int(self._parameters["rsi_period"]))

        c_open = float(df["open"].iloc[-1])
        c_high = float(df["high"].iloc[-1])
        c_low = float(df["low"].iloc[-1])
        c_close = float(df["close"].iloc[-1])
        v5, v13, v34 = float(e5.iloc[-1]), float(e13.iloc[-1]), float(e34.iloc[-1])
        curr_atr = float(atr.iloc[-1])
        curr_rsi = float(rsi.iloc[-1])

        if pd.isna(curr_atr) or curr_atr <= 0:
            return None

        side: OrderSide | None = None
        # Bullish ribbon fan + wick dip into EMA5/EMA13 + bullish close rejection
        if v5 > v13 > v34 and c_low <= v13 and c_close > v5 and c_close > c_open and 45 <= curr_rsi <= 70:
            if ctx.h4_bias != "bearish":
                side = OrderSide.BUY
        elif v5 < v13 < v34 and c_high >= v13 and c_close < v5 and c_close < c_open and 30 <= curr_rsi <= 55:
            if ctx.h4_bias != "bullish":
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
            confidence=0.71,
            rationale=(
                f"EMA(5/13/34) ribbon {side.value} scalp bounce with tight spread "
                f"({ctx.current_spread_pips:.2f}p), RSI={curr_rsi:.1f}, SL={sl_pips:.1f}p, R:R={rr:.2f}."
            ),
            market_context=ctx,
            strategy_parameters=self.parameters,
        )
