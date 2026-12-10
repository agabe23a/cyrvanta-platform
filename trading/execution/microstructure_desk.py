"""Institutional Microstructure Desk: VPIN Order-Flow Toxicity & TWAP/Limit Slicer.

Implements retail-missing institutional execution microstructure analytics:
1. VPIN Proxy (Volume-Synchronized Probability of Informed Trading, 0-100) via
   Bulk Volume Classification (BVC) on recent OHLCV bars.
2. Live Spread Shock Z-Score against rolling candle spread distribution.
3. Smart Parent-to-Child Execution Slicer (`INSTANT_MARKET`, `PASSIVE_LIMIT`,
   `TWAP_3_SLICE`, `HOLD_TOXIC_FLOW`) with concrete child lot schedule & limit offset.
"""

from __future__ import annotations

import math
from statistics import median, pstdev
from typing import Any

from shared.constants.markets import get_instrument_spec
from shared.models.trading import OHLCVBar
from shared.utilities.time_utils import utc_now


class MicrostructureDeskEngine:
    """Computes real-time VPIN order-flow toxicity, liquidity state, and optimal slicing."""

    def analyze(
        self,
        *,
        symbol: str,
        bars: list[OHLCVBar],
        live_spread_pips: float | None = None,
        requested_lots: float = 0.05,
        side: str = "buy",
    ) -> dict[str, Any]:
        sym = symbol.upper().replace("/", "")
        spec = get_instrument_spec(sym)
        pip_size = max(1e-9, spec.pip_size)
        lots = max(0.001, float(requested_lots))

        if len(bars) < 15:
            return {
                "symbol": sym,
                "vpin_score": 30.0,
                "toxicity_regime": "CALM_LIQUIDITY",
                "spread_shock_zscore": 0.0,
                "live_spread_pips": round(live_spread_pips or 1.0, 2),
                "median_spread_pips": round(live_spread_pips or 1.0, 2),
                "volatility_expansion_ratio": 1.0,
                "order_flow_imbalance_pct": 0.0,
                "recommended_style": "INSTANT_MARKET",
                "passive_limit_offset_pips": 0.0,
                "slices": [{"slice_index": 1, "lots": round(lots, 5), "delay_seconds": 0}],
                "guidance": "Insufficient intraday bars for deep VPIN; standard market routing ready.",
                "computed_at": utc_now().isoformat(),
            }

        window = bars[-40:] if len(bars) >= 40 else bars
        returns = [
            (window[i].close - window[i - 1].close) / max(1e-9, window[i - 1].close)
            for i in range(1, len(window))
        ]
        ret_sigma = max(1e-6, pstdev(returns) if len(returns) > 2 else 0.0008)

        # 1. Bulk Volume Classification (BVC) -> VPIN Toxicity Proxy (0-100)
        abs_imbalances: list[float] = []
        signed_flow = 0.0
        total_vol = 0.0
        for i in range(1, len(window)):
            b = window[i]
            vol = max(1.0, float(b.volume or 1.0))
            delta = (b.close - window[i - 1].close) / max(1e-9, window[i - 1].close)
            z = max(-4.0, min(4.0, delta / ret_sigma))
            # Smooth normal CDF approximation via logistic sigmoid (k=1.702)
            buy_prob = 1.0 / (1.0 + math.exp(-1.702 * z))
            buy_vol = vol * buy_prob
            sell_vol = vol * (1.0 - buy_prob)
            abs_imbalances.append(abs(buy_vol - sell_vol) / vol)
            signed_flow += buy_vol - sell_vol
            total_vol += vol

        raw_vpin = (sum(abs_imbalances[-20:]) / len(abs_imbalances[-20:])) if abs_imbalances else 0.3
        vpin_score = round(max(0.0, min(100.0, raw_vpin * 100.0)), 1)
        imbalance_pct = round((signed_flow / max(1.0, total_vol)) * 100.0, 1)

        # 2. Spread Shock Z-Score
        hist_spreads = [max(0.1, float(b.spread_pips or 1.0)) for b in window]
        med_sp = median(hist_spreads)
        sp_std = max(0.15, pstdev(hist_spreads) if len(hist_spreads) > 2 else 0.25)
        cur_sp = float(live_spread_pips) if live_spread_pips is not None else hist_spreads[-1]
        spread_z = round((cur_sp - med_sp) / sp_std, 2)

        # 3. Short vs Long ATR Expansion Ratio
        ranges = [max(pip_size * 0.2, b.high - b.low) for b in window]
        short_atr = sum(ranges[-5:]) / min(5, len(ranges))
        long_atr = sum(ranges) / len(ranges)
        vol_ratio = round(short_atr / max(1e-9, long_atr), 2)

        # 4. Classify Toxicity Regime & Smart Execution Slicing
        if vpin_score >= 76.0 or spread_z >= 2.8:
            regime = "TOXIC_FLOW_ALERT"
            style = "HOLD_TOXIC_FLOW"
            offset_pips = round(max(1.0, cur_sp * 0.8), 2)
            slices = [{"slice_index": 1, "lots": round(lots, 5), "delay_seconds": 30}]
            guidance = (
                f"Adverse selection risk elevated (VPIN {vpin_score}/100, spread z={spread_z:+.1f}). "
                "Delay aggressive market order 30s or rest passive limit."
            )
        elif vpin_score >= 60.0 or spread_z >= 1.5 or vol_ratio >= 1.6:
            regime = "ELEVATED_TOXICITY"
            if lots >= 0.03:
                style = "TWAP_3_SLICE"
                s1 = round(lots * 0.4, 5)
                s2 = round(lots * 0.35, 5)
                s3 = round(max(0.00001, lots - s1 - s2), 5)
                slices = [
                    {"slice_index": 1, "lots": s1, "delay_seconds": 0},
                    {"slice_index": 2, "lots": s2, "delay_seconds": 15},
                    {"slice_index": 3, "lots": s3, "delay_seconds": 30},
                ]
                offset_pips = round(max(0.4, cur_sp * 0.35), 2)
                guidance = (
                    f"Elevated order-flow toxicity ({vpin_score}/100) — split {lots} lots into "
                    "3 TWAP child slices (15s cadence) to reduce market impact & slippage."
                )
            else:
                style = "PASSIVE_LIMIT"
                offset_pips = round(max(0.5, cur_sp * 0.4), 2)
                slices = [{"slice_index": 1, "lots": round(lots, 5), "delay_seconds": 0}]
                guidance = (
                    f"Spread/flow heated ({vpin_score}/100) on micro size ({lots} lots) — "
                    f"use passive LIMIT {offset_pips}p inside bid/ask instead of paying spread."
                )
        elif vpin_score >= 42.0:
            regime = "BALANCED"
            style = "PASSIVE_LIMIT" if cur_sp > med_sp * 1.15 else "INSTANT_MARKET"
            offset_pips = round(max(0.3, cur_sp * 0.25), 2) if style == "PASSIVE_LIMIT" else 0.0
            slices = [{"slice_index": 1, "lots": round(lots, 5), "delay_seconds": 0}]
            guidance = (
                "Balanced institutional liquidity — immediate market fill or light passive limit is clean."
            )
        else:
            regime = "CALM_LIQUIDITY"
            style = "INSTANT_MARKET"
            offset_pips = 0.0
            slices = [{"slice_index": 1, "lots": round(lots, 5), "delay_seconds": 0}]
            guidance = (
                f"Calm deep liquidity (VPIN {vpin_score}/100, spread {cur_sp:.2f}p) — "
                "optimal window for instant scalping or market execution."
            )

        return {
            "symbol": sym,
            "side": side.lower(),
            "requested_lots": round(lots, 5),
            "vpin_score": vpin_score,
            "toxicity_regime": regime,
            "spread_shock_zscore": spread_z,
            "live_spread_pips": round(cur_sp, 2),
            "median_spread_pips": round(med_sp, 2),
            "volatility_expansion_ratio": vol_ratio,
            "order_flow_imbalance_pct": imbalance_pct,
            "recommended_style": style,
            "passive_limit_offset_pips": offset_pips,
            "slices": slices,
            "guidance": guidance,
            "computed_at": utc_now().isoformat(),
        }
