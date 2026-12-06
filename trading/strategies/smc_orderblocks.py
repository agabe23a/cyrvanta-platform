"""Smart-Money Order Blocks, Liquidity Sweeps & PDH/PDL Institutional Strategy (Additive)."""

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


class SmartMoneyOrderBlockLiquidityStrategy(BaseStrategy):
    """Detects institutional Order Blocks, Liquidity Sweeps & Previous-Day High/Low (PDH/PDL) rejections."""

    strategy_id = "smc_orderblock_liquidity"
    version = "1.0.0"
    supported_symbols: tuple[str, ...] = ALL_GLOBAL_INSTRUMENTS
    entry_timeframe = Timeframe.M15
    context_timeframe = Timeframe.H4

    @classmethod
    def default_parameters(cls) -> dict[str, Any]:
        return {
            "session_bars": 96,  # ~24h of M15 bars for PDH/PDL reference
            "sweep_lookback": 18,
            "atr_period": 14,
            "ob_impulse_atr": 1.35,
            "atr_sl_multiplier": 1.5,
            "min_sl_pips": 8.0,
            "max_sl_pips": 85.0,
            "reward_risk_ratio": 2.2,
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
        session_bars = int(self._parameters["session_bars"])
        sweep_lb = int(self._parameters["sweep_lookback"])
        if len(m15_bars) < max(session_bars + 4, sweep_lb + 20):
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

        # Previous Day High / Low (PDH / PDL) from prior 24h rolling window
        prev_day = df.iloc[-(session_bars + 1) : -1]
        pdh = float(prev_day["high"].max())
        pdl = float(prev_day["low"].min())

        # Local liquidity pool prior to latest 2 candles
        liq_window = df.iloc[-(sweep_lb + 2) : -2]
        liq_high = float(liq_window["high"].max())
        liq_low = float(liq_window["low"].min())

        c_open = float(df["open"].iloc[-1])
        c_high = float(df["high"].iloc[-1])
        c_low = float(df["low"].iloc[-1])
        c_close = float(df["close"].iloc[-1])

        # Detect recent bullish / bearish Order Block (last opposite candle before impulse)
        bull_ob_zone: tuple[float, float] | None = None
        bear_ob_zone: tuple[float, float] | None = None
        impulse_min = curr_atr * float(self._parameters["ob_impulse_atr"])
        for i in range(len(df) - 18, len(df) - 2):
            if i < 1:
                continue
            o_i, c_i = float(df["open"].iloc[i]), float(df["close"].iloc[i])
            h_i, l_i = float(df["high"].iloc[i]), float(df["low"].iloc[i])
            next_move = float(df["close"].iloc[i + 1]) - float(df["open"].iloc[i + 1])
            if c_i < o_i and next_move >= impulse_min:
                bull_ob_zone = (l_i, h_i)
            elif c_i > o_i and -next_move >= impulse_min:
                bear_ob_zone = (l_i, h_i)

        side: OrderSide | None = None
        reasons: list[str] = []

        # Bullish liquidity sweep of local low or PDL + close back above
        swept_low = c_low < min(liq_low, pdl + curr_atr * 0.25) and c_close > liq_low and c_close > c_open
        in_bull_ob = bull_ob_zone is not None and (
            c_low <= bull_ob_zone[1] and c_close >= bull_ob_zone[0] and c_close > c_open
        )
        near_pdl_reclaim = c_low <= pdl + curr_atr * 0.35 and c_close > pdl and c_close > c_open

        # Bearish liquidity sweep of local high or PDH + close back below
        swept_high = c_high > max(liq_high, pdh - curr_atr * 0.25) and c_close < liq_high and c_close < c_open
        in_bear_ob = bear_ob_zone is not None and (
            c_high >= bear_ob_zone[0] and c_close <= bear_ob_zone[1] and c_close < c_open
        )
        near_pdh_reject = c_high >= pdh - curr_atr * 0.35 and c_close < pdh and c_close < c_open

        if (swept_low or in_bull_ob or near_pdl_reclaim) and ctx.h4_bias != "bearish":
            side = OrderSide.BUY
            if swept_low:
                reasons.append("sell-side liquidity sweep")
            if in_bull_ob:
                reasons.append("bullish order block retest")
            if near_pdl_reclaim:
                reasons.append("PDL reclaim")
        elif (swept_high or in_bear_ob or near_pdh_reject) and ctx.h4_bias != "bullish":
            side = OrderSide.SELL
            if swept_high:
                reasons.append("buy-side liquidity sweep")
            if in_bear_ob:
                reasons.append("bearish order block mitigation")
            if near_pdh_reject:
                reasons.append("PDH rejection")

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

        conf = min(0.88, 0.72 + 0.06 * len(reasons))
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
            confidence=round(conf, 2),
            rationale=(
                f"Smart-Money {side.value.upper()} via {' + '.join(reasons)} "
                f"(PDH {pdh:.{spec.digits}f} / PDL {pdl:.{spec.digits}f}, H4 {ctx.h4_bias}, "
                f"SL {sl_pips:.1f}p, target {rr:.1f}R)."
            ),
            market_context=ctx,
            strategy_parameters=self.parameters,
        )
