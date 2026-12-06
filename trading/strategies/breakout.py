"""Validated Volatility Compression Breakout Strategy (v1.0.0)."""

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


class BreakoutStrategy(BaseStrategy):
    """Donchian channel breakout confirmed by expansion bar and ATR risk sizing.

    Requires close strictly outside the prior N-bar Donchian high/low (excluding the
    current bar to avoid self-inclusion), non-conflicting H4 bias, and controlled spread.
    """

    strategy_id = "breakout_strategy"
    version = "1.0.0"
    supported_symbols = ALL_GLOBAL_INSTRUMENTS
    entry_timeframe = Timeframe.M15
    context_timeframe = Timeframe.H4

    @classmethod
    def default_parameters(cls) -> dict[str, Any]:
        return {
            "donchian_period": 20,
            "atr_period": 14,
            "min_body_atr_ratio": 0.45,
            "atr_sl_multiplier": 1.8,
            "min_sl_pips": 12.0,
            "max_sl_pips": 70.0,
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
        if sym not in self.supported_symbols:
            return None
        lookback = int(self._parameters["donchian_period"])
        if len(m15_bars) < max(lookback, int(self._parameters["atr_period"])) + 5:
            return None

        ctx = market_context or self._intelligence.analyze(sym, m15_bars, h4_bars)
        if ctx.regime == MarketRegime.INSUFFICIENT_DATA:
            return None

        spec = get_instrument_spec(sym)
        if ctx.current_spread_pips > spec.default_max_spread_pips:
            return None

        df = bars_to_dataframe(m15_bars)
        atr = compute_atr(df, int(self._parameters["atr_period"]))

        # Strictly prior N bars (excluding current bar -1)
        prior_high = float(df["high"].iloc[-(lookback + 1) : -1].max())
        prior_low = float(df["low"].iloc[-(lookback + 1) : -1].min())
        curr_open = float(df["open"].iloc[-1])
        curr_close = float(df["close"].iloc[-1])
        curr_atr = float(atr.iloc[-1])

        if pd.isna(curr_atr) or curr_atr <= 0:
            return None

        body = abs(curr_close - curr_open)
        if body < float(self._parameters["min_body_atr_ratio"]) * curr_atr:
            return None

        side: OrderSide | None = None
        if curr_close > prior_high and ctx.h4_bias != "bearish":
            side = OrderSide.BUY
        elif curr_close < prior_low and ctx.h4_bias != "bullish":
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
            sl = round(curr_close - sl_dist, spec.digits)
            tp = round(curr_close + tp_dist, spec.digits)
            breakout_pips = (curr_close - prior_high) / spec.pip_size
        else:
            sl = round(curr_close + sl_dist, spec.digits)
            tp = round(curr_close - tp_dist, spec.digits)
            breakout_pips = (prior_low - curr_close) / spec.pip_size

        quality = min(0.92, max(0.55, 0.55 + (body / curr_atr) * 0.15))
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
                f"Donchian-{lookback} {side.value} breakout (+{breakout_pips:.1f}p beyond channel, "
                f"body/ATR={body / curr_atr:.2f}, H4={ctx.h4_bias}, SL={sl_pips:.1f}p, R:R={rr:.2f})."
            ),
            market_context=ctx,
            strategy_parameters=self.parameters,
        )
