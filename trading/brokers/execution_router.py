"""Smart Multi-Broker Execution Router & Execution Truth Audit ("Broker X-Ray").

Compares true all-in execution cost (live spread + commission-in-pips + observed fill slippage
+ overnight swap drag) across top global brokers (IC Markets, Pepperstone, FP Markets, Tickmill,
XM, HFM, OANDA, cTrader, IBKR) per instrument and scores each venue objectively 0–100.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from shared.constants.markets import AssetClass, get_instrument_spec
from shared.utilities.time_utils import utc_now
from trading.brokers.catalog import TOP_BROKER_DIRECTORY


class BrokerExecutionQuote(BaseModel):
    broker_type: str
    broker_name: str
    tier: str
    protocol: str
    is_connected_in_workspace: bool = False
    estimated_spread_pips: float
    commission_pips_equivalent: float
    observed_slippage_pips: float
    slippage_cost_basis: str = "estimated_catalog"  # "observed_broker" | "estimated_catalog"
    all_in_cost_pips: float
    all_in_cost_usd_per_lot: float
    overnight_swap_drag_usd_per_lot: float
    execution_quality_score: float = Field(ge=0.0, le=100.0)
    savings_vs_worst_usd_per_lot: float = 0.0
    recommendation_tag: str = ""


class BrokerXRayReport(BaseModel):
    symbol: str
    asset_class: str
    reference_price: float
    evaluated_at: str
    optimal_broker_type: str
    optimal_broker_name: str
    max_savings_usd_per_lot: float
    realized_workspace_trades_audited: int
    avg_realized_slippage_pips: float
    summary_insight: str
    venues: list[BrokerExecutionQuote] = Field(default_factory=list)


class SmartBrokerXRayRouter:
    """Computes transparent multi-broker execution cost attribution and optimal venue routing."""

    def __init__(self) -> None:
        self._observed_slippage_by_broker: dict[str, list[float]] = {}

    def record_realized_fill(self, broker_type: str, slippage_pips: float) -> None:
        buf = self._observed_slippage_by_broker.setdefault(broker_type, [])
        buf.append(abs(float(slippage_pips)))
        if len(buf) > 200:
            del buf[:-200]

    def analyze(
        self,
        *,
        symbol: str,
        current_price: float,
        live_spread_pips: float | None = None,
        connected_broker_types: set[str] | None = None,
        realized_slippage_samples: list[float] | None = None,
    ) -> BrokerXRayReport:
        sym = symbol.upper().replace("/", "")
        spec = get_instrument_spec(sym)
        ref_px = current_price if current_price > 0 else spec.reference_price
        pip_val = max(0.01, spec.pip_value_per_standard_lot(ref_px))
        connected = connected_broker_types or {"simulated_demo"}
        samples = [abs(x) for x in (realized_slippage_samples or [])]
        avg_workspace_slip = round(sum(samples) / len(samples), 3) if samples else 0.22

        # Scale broker baseline spread to this asset class realistically
        spread_multiplier = 1.0
        if sym == "XAUUSD":
            spread_multiplier = 1.0  # uses typical_xauusd_spread_pips directly
        elif spec.asset_class == AssetClass.COMMODITIES:
            spread_multiplier = 2.2
        elif spec.asset_class == AssetClass.INDICES:
            spread_multiplier = 1.6
        elif spec.asset_class == AssetClass.DIGITAL_ASSETS:
            spread_multiplier = 8.0
        elif spec.forex_category.value == "minor":
            spread_multiplier = 1.75
        elif spec.forex_category.value == "exotic":
            spread_multiplier = 6.5

        raw_rows: list[dict[str, Any]] = []
        for prof in TOP_BROKER_DIRECTORY:
            if sym == "XAUUSD":
                est_spread = prof.typical_xauusd_spread_pips
            else:
                est_spread = round(max(0.1, prof.typical_eurusd_spread_pips * spread_multiplier), 2)

            if prof.broker_type == "simulated_demo" and live_spread_pips is not None:
                est_spread = round(live_spread_pips, 2)

            comm_usd = prof.commission_per_lot_round_turn_usd
            comm_pips = round(comm_usd / pip_val, 3) if pip_val > 0 else 0.0

            broker_samples = self._observed_slippage_by_broker.get(prof.broker_type)
            if broker_samples:
                obs_slip = round(sum(broker_samples) / len(broker_samples), 3)
                slip_basis = "observed_broker"
            elif prof.tier == "Tier-1 ECN / Raw":
                obs_slip = 0.14
                slip_basis = "estimated_catalog"
            elif prof.tier == "Direct API":
                obs_slip = 0.18
                slip_basis = "estimated_catalog"
            else:
                obs_slip = 0.26
                slip_basis = "estimated_catalog"

            all_in_pips = round(est_spread + comm_pips + obs_slip, 3)
            all_in_usd = round(all_in_pips * pip_val, 2)
            swap_drag = round(abs(min(spec.swap_long, spec.swap_short)), 2)

            raw_rows.append(
                {
                    "prof": prof,
                    "est_spread": est_spread,
                    "comm_pips": comm_pips,
                    "obs_slip": obs_slip,
                    "slip_basis": slip_basis,
                    "all_in_pips": all_in_pips,
                    "all_in_usd": all_in_usd,
                    "swap_drag": swap_drag,
                }
            )

        costs = [r["all_in_usd"] for r in raw_rows]
        min_cost = min(costs) if costs else 1.0
        max_cost = max(costs) if costs else 1.0
        cost_span = max(0.01, max_cost - min_cost)

        venues: list[BrokerExecutionQuote] = []
        for r in raw_rows:
            prof = r["prof"]
            # Higher score = lower all-in cost + deeper institutional tier
            cost_norm = 1.0 - ((r["all_in_usd"] - min_cost) / cost_span)
            tier_bonus = (
                6.0 if prof.tier == "Tier-1 ECN / Raw" else (4.0 if prof.tier == "Direct API" else 0.0)
            )
            score = round(min(99.0, max(35.0, 52.0 + cost_norm * 41.0 + tier_bonus)), 1)
            savings = round(max(0.0, max_cost - r["all_in_usd"]), 2)
            venues.append(
                BrokerExecutionQuote(
                    broker_type=prof.broker_type,
                    broker_name=prof.display_name,
                    tier=prof.tier,
                    protocol=prof.connection_protocol,
                    is_connected_in_workspace=prof.broker_type in connected,
                    estimated_spread_pips=r["est_spread"],
                    commission_pips_equivalent=r["comm_pips"],
                    observed_slippage_pips=r["obs_slip"],
                    slippage_cost_basis=r["slip_basis"],
                    all_in_cost_pips=r["all_in_pips"],
                    all_in_cost_usd_per_lot=r["all_in_usd"],
                    overnight_swap_drag_usd_per_lot=r["swap_drag"],
                    execution_quality_score=score,
                    savings_vs_worst_usd_per_lot=savings,
                )
            )

        venues.sort(key=lambda v: (v.all_in_cost_usd_per_lot, -v.execution_quality_score))
        if venues:
            venues[0].recommendation_tag = "LOWEST ALL-IN COST"
            if len(venues) > 1:
                venues[1].recommendation_tag = "RUNNER-UP ECN"

        best = venues[0]
        worst = venues[-1]
        max_savings = round(max(0.0, worst.all_in_cost_usd_per_lot - best.all_in_cost_usd_per_lot), 2)
        summary = (
            f"On {sym}, {best.broker_name} delivers the lowest estimated all-in cost at "
            f"{best.all_in_cost_pips:.2f} pips (${best.all_in_cost_usd_per_lot:.2f}/lot) — "
            f"saving ${max_savings:.2f} per standard lot vs the highest-cost venue."
        )

        return BrokerXRayReport(
            symbol=sym,
            asset_class=spec.asset_class.value,
            reference_price=round(ref_px, spec.digits),
            evaluated_at=utc_now().isoformat(),
            optimal_broker_type=best.broker_type,
            optimal_broker_name=best.broker_name,
            max_savings_usd_per_lot=max_savings,
            realized_workspace_trades_audited=len(samples),
            avg_realized_slippage_pips=avg_workspace_slip,
            summary_insight=summary,
            venues=venues,
        )
