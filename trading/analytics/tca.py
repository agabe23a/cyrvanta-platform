"""Post-Trade Transaction Cost Analysis (TCA) & Implementation Shortfall Auditor.

Measures institutional execution quality across closed trades:
- Total execution drag USD (Spread + Commission + Slippage)
- Average Implementation Shortfall in basis points (bps) and pips
- Cost-to-Gross-Edge attribution (how much alpha is eaten by broker friction)
- Per-symbol and per-strategy efficiency grades (`A`, `B`, `C`, `D`)
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from shared.constants.markets import get_instrument_spec
from shared.models.trading import ClosedTrade
from shared.utilities.time_utils import utc_now


class TransactionCostAnalyzer:
    """Computes institutional Post-Trade TCA & Implementation Shortfall attribution."""

    def analyze(self, trades: list[ClosedTrade]) -> dict[str, Any]:
        if not trades:
            return {
                "trade_count": 0,
                "execution_grade": "N/A",
                "total_gross_pnl_usd": 0.0,
                "total_net_pnl_usd": 0.0,
                "total_cost_drag_usd": 0.0,
                "total_spread_cost_usd": 0.0,
                "total_commission_usd": 0.0,
                "total_slippage_cost_usd": 0.0,
                "avg_slippage_pips": 0.0,
                "avg_shortfall_bps": 0.0,
                "cost_share_pct": {"spread": 0.0, "commission": 0.0, "slippage": 0.0},
                "by_symbol": [],
                "by_strategy": [],
                "recommendations": [
                    "Execute demo or live trades to populate Post-Trade Implementation Shortfall TCA."
                ],
                "generated_at": utc_now().isoformat(),
            }

        total_gross = 0.0
        total_net = 0.0
        total_spread = 0.0
        total_comm = 0.0
        total_slip_usd = 0.0
        total_swap_usd = 0.0
        observed_count = 0
        estimated_count = 0
        slip_pips_samples: list[float] = []
        bps_samples: list[float] = []

        sym_buckets: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"count": 0, "cost_usd": 0.0, "slip_pips": 0.0, "net_pnl_usd": 0.0, "bps_sum": 0.0}
        )
        strat_buckets: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"count": 0, "cost_usd": 0.0, "net_pnl_usd": 0.0, "gross_pnl_usd": 0.0}
        )

        for t in trades:
            spec = get_instrument_spec(t.symbol)
            # Use true USD notional per standard lot (prevents 150x inflation on USDJPY / JPY crosses)
            notional = max(
                100.0,
                float(t.volume_lots) * spec.notional_usd_per_standard_lot(max(1e-6, t.entry_price)),
            )
            spread_c = max(0.0, float(t.spread_cost_usd))
            comm_c = max(0.0, float(t.commission_usd))
            slip_c = max(0.0, float(t.slippage_cost_usd))
            swap_c = abs(float(t.swap_cost_usd))
            drag = spread_c + comm_c + slip_c + swap_c
            shortfall_bps = (drag / notional) * 10_000.0

            if t.cost_basis == "observed_broker":
                observed_count += 1
            else:
                estimated_count += 1

            total_gross += float(t.gross_pnl_usd)
            total_net += float(t.net_pnl_usd)
            total_spread += spread_c
            total_comm += comm_c
            total_slip_usd += slip_c
            total_swap_usd += swap_c
            slip_pips_samples.append(float(t.slippage_pips))
            bps_samples.append(shortfall_bps)

            sb = sym_buckets[t.symbol]
            sb["count"] += 1
            sb["cost_usd"] += drag
            sb["slip_pips"] += float(t.slippage_pips)
            sb["net_pnl_usd"] += float(t.net_pnl_usd)
            sb["bps_sum"] += shortfall_bps

            stb = strat_buckets[t.strategy_id]
            stb["count"] += 1
            stb["cost_usd"] += drag
            stb["net_pnl_usd"] += float(t.net_pnl_usd)
            stb["gross_pnl_usd"] += float(t.gross_pnl_usd)

        total_drag = total_spread + total_comm + total_slip_usd + total_swap_usd
        avg_slip = sum(slip_pips_samples) / len(slip_pips_samples)
        avg_bps = sum(bps_samples) / len(bps_samples)

        if total_drag > 0:
            cost_share = {
                "spread": round((total_spread / total_drag) * 100.0, 1),
                "commission": round((total_comm / total_drag) * 100.0, 1),
                "slippage": round((total_slip_usd / total_drag) * 100.0, 1),
                "swap": round((total_swap_usd / total_drag) * 100.0, 1),
            }
        else:
            cost_share = {"spread": 0.0, "commission": 0.0, "slippage": 0.0, "swap": 0.0}

        if avg_bps <= 1.2 and avg_slip <= 0.35:
            grade = "A"
        elif avg_bps <= 2.5 and avg_slip <= 0.75:
            grade = "B"
        elif avg_bps <= 4.5 and avg_slip <= 1.3:
            grade = "C"
        else:
            grade = "D"

        by_symbol = sorted(
            [
                {
                    "symbol": sym,
                    "trade_count": b["count"],
                    "total_cost_usd": round(b["cost_usd"], 2),
                    "avg_slippage_pips": round(b["slip_pips"] / b["count"], 3),
                    "avg_shortfall_bps": round(b["bps_sum"] / b["count"], 2),
                    "net_pnl_usd": round(b["net_pnl_usd"], 2),
                }
                for sym, b in sym_buckets.items()
            ],
            key=lambda x: x["total_cost_usd"],
            reverse=True,
        )

        by_strategy = sorted(
            [
                {
                    "strategy_id": st,
                    "trade_count": b["count"],
                    "total_cost_usd": round(b["cost_usd"], 2),
                    "gross_pnl_usd": round(b["gross_pnl_usd"], 2),
                    "net_pnl_usd": round(b["net_pnl_usd"], 2),
                }
                for st, b in strat_buckets.items()
            ],
            key=lambda x: x["total_cost_usd"],
            reverse=True,
        )

        recs: list[str] = []
        if avg_slip > 0.6:
            recs.append(
                f"Average slippage is {avg_slip:.2f} pips — switch larger orders to "
                "PASSIVE_LIMIT or TWAP_3_SLICE during London/NY open."
            )
        if cost_share["spread"] > 55.0:
            recs.append(
                f"Spread represents {cost_share['spread']}% of execution drag — tighten "
                "max_spread_pips in Realistic Scalper Mode or use an Ultra Low / Raw ECN account."
            )
        if total_gross > 0 and (total_drag / total_gross) > 0.35:
            recs.append(
                f"Execution costs consumed {(total_drag / total_gross) * 100.0:.1f}% of gross profit "
                "— avoid sub-10 pip targets during wide spreads."
            )
        if not recs:
            recs.append(
                f"Execution quality is institutional-grade ({grade}: {avg_bps:.2f} bps avg shortfall, "
                f"{avg_slip:.2f}p avg slippage)."
            )

        return {
            "trade_count": len(trades),
            "execution_grade": grade,
            "total_gross_pnl_usd": round(total_gross, 2),
            "total_net_pnl_usd": round(total_net, 2),
            "total_cost_drag_usd": round(total_drag, 2),
            "total_spread_cost_usd": round(total_spread, 2),
            "total_commission_usd": round(total_comm, 2),
            "total_slippage_cost_usd": round(total_slip_usd, 2),
            "total_swap_cost_usd": round(total_swap_usd, 2),
            "cost_basis_breakdown": {
                "observed_broker_trades": observed_count,
                "estimated_model_trades": estimated_count,
            },
            "avg_slippage_pips": round(avg_slip, 3),
            "avg_shortfall_bps": round(avg_bps, 2),
            "cost_share_pct": cost_share,
            "by_symbol": by_symbol[:12],
            "by_strategy": by_strategy[:12],
            "recommendations": recs,
            "generated_at": utc_now().isoformat(),
        }
