"""Shadow Playbook Counterfactual Twin & Live Tick MAE/MFE Forensics.

Every real trade spawns an invisible Rule-Compliant Shadow Twin evaluated against market prices
to quantify exact emotional leakage (early exits, widened stops, manual cuts) alongside
automatic Maximum Adverse Excursion (MAE), Maximum Favorable Excursion (MFE), Exit Efficiency %,
and Skipped A+ Setup Opportunity Cost — strictly isolated by TradingEnvironment (Demo vs. Live).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from shared.constants.markets import OrderSide, TradingEnvironment, get_instrument_spec
from shared.utilities.time_utils import utc_now


class ShadowTradeRecord(BaseModel):
    trade_id: str
    environment: str = "demo"
    symbol: str
    side: str
    entry_price: float
    initial_sl: float
    initial_tp: float
    lots: float
    status: str = "OPEN"  # OPEN | CLOSED
    # Live / final excursions (always >= 0)
    mae_pips: float = 0.0
    mfe_pips: float = 0.0
    mae_r: float = 0.0
    mfe_r: float = 0.0
    # Realized vs Rule-Compliant Shadow Twin outcomes
    actual_exit_price: float | None = None
    realized_pnl_usd: float = 0.0
    shadow_exit_price: float | None = None
    shadow_pnl_usd: float = 0.0
    emotional_delta_usd: float = 0.0  # realized - shadow (negative => emotional cost)
    exit_efficiency_pct: float = 0.0  # actual_favorable / mfe * 100
    deviation_tag: str = "RULE_COMPLIANT"  # RULE_COMPLIANT | EARLY_EXIT | STOP_WIDENED | MANUAL_CUT
    opened_at: datetime = Field(default_factory=utc_now)
    closed_at: datetime | None = None


class SkippedAPlusRecord(BaseModel):
    symbol: str
    side: str
    environment: str = "demo"
    entry_price: float
    stop_loss: float
    take_profit: float
    confluence_pct: float
    potential_rr: float
    recorded_at: datetime = Field(default_factory=utc_now)


class ShadowPlaybookEngine:
    """Counterfactual twin ledger & MAE/MFE forensic engine (strictly Demo vs. Live isolated)."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, str], ShadowTradeRecord] = {}
        self._skipped_a_plus: list[SkippedAPlusRecord] = []

    def register_entry(
        self,
        *,
        trade_id: str,
        symbol: str,
        side: OrderSide | str,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
        lots: float,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
    ) -> ShadowTradeRecord:
        sym = symbol.upper().replace("/", "")
        side_str = side.value if isinstance(side, OrderSide) else str(side).lower()
        rec = ShadowTradeRecord(
            trade_id=trade_id,
            environment=environment.value,
            symbol=sym,
            side=side_str,
            entry_price=entry_price,
            initial_sl=stop_loss,
            initial_tp=take_profit,
            lots=lots,
        )
        self._records[(environment.value, trade_id)] = rec
        return rec

    def update_excursion(
        self,
        *,
        trade_id: str,
        current_price: float,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
    ) -> ShadowTradeRecord | None:
        rec = self._records.get((environment.value, trade_id))
        if rec is None or rec.status != "OPEN":
            return rec
        spec = get_instrument_spec(rec.symbol)
        sl_dist = abs(rec.entry_price - rec.initial_sl)
        if sl_dist <= 0:
            return rec
        move = (current_price - rec.entry_price) if rec.side == "buy" else (rec.entry_price - current_price)
        pips = move / spec.pip_size
        r_val = move / sl_dist
        if pips >= 0:
            rec.mfe_pips = round(max(rec.mfe_pips, pips), 2)
            rec.mfe_r = round(max(rec.mfe_r, r_val), 3)
        else:
            rec.mae_pips = round(max(rec.mae_pips, abs(pips)), 2)
            rec.mae_r = round(max(rec.mae_r, abs(r_val)), 3)
        return rec

    def close_trade(
        self,
        *,
        trade_id: str,
        actual_exit_price: float,
        realized_pnl_usd: float,
        shadow_exit_price: float | None = None,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
    ) -> ShadowTradeRecord | None:
        rec = self._records.get((environment.value, trade_id))
        if rec is None:
            return None
        self.update_excursion(trade_id=trade_id, current_price=actual_exit_price, environment=environment)
        spec = get_instrument_spec(rec.symbol)
        pip_val = spec.pip_value_per_standard_lot(rec.entry_price) * rec.lots
        sl_dist = abs(rec.entry_price - rec.initial_sl)
        tp_dist = abs(rec.initial_tp - rec.entry_price)

        # Determine Rule-Compliant Shadow Twin exit if not explicitly supplied:
        # If MFE reached TP target -> Shadow Twin banked full TP; if MAE hit SL -> Shadow hit exact SL.
        if shadow_exit_price is None:
            tp_pips = tp_dist / spec.pip_size if tp_dist > 0 else 0.0
            sl_pips = sl_dist / spec.pip_size if sl_dist > 0 else 0.0
            if tp_pips > 0 and rec.mfe_pips >= tp_pips * 0.95:
                shadow_exit_price = rec.initial_tp
            elif sl_pips > 0 and rec.mae_pips >= sl_pips * 0.95:
                shadow_exit_price = rec.initial_sl
            else:
                shadow_exit_price = actual_exit_price

        shadow_move = (
            (shadow_exit_price - rec.entry_price)
            if rec.side == "buy"
            else (rec.entry_price - shadow_exit_price)
        )
        shadow_pips = shadow_move / spec.pip_size
        shadow_pnl = round(shadow_pips * pip_val, 2)

        actual_move = (
            (actual_exit_price - rec.entry_price)
            if rec.side == "buy"
            else (rec.entry_price - actual_exit_price)
        )
        actual_pips = actual_move / spec.pip_size

        # Classify behavioral deviation factually
        sl_pips = sl_dist / spec.pip_size if sl_dist > 0 else 1.0
        if actual_pips < -(sl_pips * 1.05):
            deviation = "STOP_WIDENED"
        elif shadow_pnl > realized_pnl_usd + 1.0 and realized_pnl_usd > 0:
            deviation = "EARLY_EXIT"
        elif abs(shadow_pnl - realized_pnl_usd) > 1.0 and realized_pnl_usd <= 0:
            deviation = "MANUAL_CUT"
        else:
            deviation = "RULE_COMPLIANT"

        exit_eff = 0.0
        if rec.mfe_pips > 0.1:
            exit_eff = round(max(0.0, min(100.0, (actual_pips / rec.mfe_pips) * 100.0)), 1)

        rec.status = "CLOSED"
        rec.actual_exit_price = actual_exit_price
        rec.realized_pnl_usd = round(realized_pnl_usd, 2)
        rec.shadow_exit_price = shadow_exit_price
        rec.shadow_pnl_usd = shadow_pnl
        rec.emotional_delta_usd = round(rec.realized_pnl_usd - shadow_pnl, 2)
        rec.exit_efficiency_pct = exit_eff
        rec.deviation_tag = deviation
        rec.closed_at = utc_now()
        return rec

    def record_skipped_a_plus(
        self,
        *,
        symbol: str,
        side: str,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
        confluence_pct: float,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
    ) -> SkippedAPlusRecord:
        sl_d = abs(entry_price - stop_loss)
        tp_d = abs(take_profit - entry_price)
        rr = round(tp_d / sl_d, 2) if sl_d > 0 else 0.0
        item = SkippedAPlusRecord(
            symbol=symbol.upper().replace("/", ""),
            side=side.lower(),
            environment=environment.value,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            confluence_pct=round(confluence_pct, 1),
            potential_rr=rr,
        )
        self._skipped_a_plus.append(item)
        if len(self._skipped_a_plus) > 100:
            self._skipped_a_plus = self._skipped_a_plus[-100:]
        return item

    def list_records(
        self,
        *,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
    ) -> list[dict[str, Any]]:
        env = environment.value
        return [r.model_dump(mode="json") for (e, _), r in self._records.items() if e == env]

    def summary(self, *, environment: TradingEnvironment = TradingEnvironment.DEMO) -> dict[str, Any]:
        env = environment.value
        all_recs = [r for (e, _), r in self._records.items() if e == env]
        closed = [r for r in all_recs if r.status == "CLOSED"]
        skipped = [s for s in self._skipped_a_plus if s.environment == env]

        realized_total = round(sum(r.realized_pnl_usd for r in closed), 2)
        shadow_total = round(sum(r.shadow_pnl_usd for r in closed), 2)
        emotional_cost = round(realized_total - shadow_total, 2)
        avg_mfe_r = round(sum(r.mfe_r for r in closed) / len(closed), 2) if closed else 0.0
        avg_mae_r = round(sum(r.mae_r for r in closed) / len(closed), 2) if closed else 0.0
        avg_eff = round(sum(r.exit_efficiency_pct for r in closed) / len(closed), 1) if closed else 0.0

        early_exits = sum(1 for r in closed if r.deviation_tag == "EARLY_EXIT")
        widened_stops = sum(1 for r in closed if r.deviation_tag == "STOP_WIDENED")
        rule_compliant = sum(1 for r in closed if r.deviation_tag == "RULE_COMPLIANT")

        insights: list[str] = []
        if not closed:
            insights.append(
                f"Zero closed {env.upper()} trades recorded yet. Open & close Demo trades to compare "
                "Realized P&L against your Rule-Compliant Shadow Twin and tick-level MAE/MFE."
            )
        else:
            if emotional_cost < -1.0:
                insights.append(
                    f"Emotional deviation cost ${abs(emotional_cost):.2f} vs. your written rules "
                    f"({early_exits} early exit(s), {widened_stops} widened stop(s))."
                )
            else:
                insights.append(
                    f"Strong rule execution: {rule_compliant}/{len(closed)} closed trades stayed "
                    "aligned with your Shadow Playbook."
                )
            if avg_mfe_r > 1.2 and avg_eff < 55.0:
                insights.append(
                    f"Setups reached +{avg_mfe_r:.2f}R avg MFE while Exit Efficiency was {avg_eff:.1f}% — "
                    "consider widening your trailing stop or enabling Hybrid Copilot 3-stage Multi-TP."
                )
        if skipped:
            insights.append(
                f"{len(skipped)} verified A+ setup(s) were skipped/hesitated on "
                f"(avg {skipped[-1].potential_rr}R)."
            )

        return {
            "environment": env,
            "open_shadow_twins": sum(1 for r in all_recs if r.status == "OPEN"),
            "closed_shadow_twins": len(closed),
            "realized_pnl_usd": realized_total,
            "shadow_rules_pnl_usd": shadow_total,
            "emotional_delta_usd": emotional_cost,
            "avg_mfe_r": avg_mfe_r,
            "avg_mae_r": avg_mae_r,
            "avg_exit_efficiency_pct": avg_eff,
            "early_exit_count": early_exits,
            "stop_widened_count": widened_stops,
            "rule_compliant_count": rule_compliant,
            "skipped_a_plus_count": len(skipped),
            "insights": insights,
            "recent_records": [r.model_dump(mode="json") for r in all_recs[-15:]][::-1],
        }

    def export_state(self) -> dict[str, Any]:
        return {
            "records": [r.model_dump(mode="json") for r in self._records.values()],
            "skipped_a_plus": [s.model_dump(mode="json") for s in self._skipped_a_plus],
        }

    def import_state(self, state: dict[str, Any]) -> None:
        if not state:
            return
        for raw in state.get("records") or []:
            rec = ShadowTradeRecord.model_validate(raw)
            self._records[(rec.environment, rec.trade_id)] = rec
        self._skipped_a_plus = [
            SkippedAPlusRecord.model_validate(s) for s in (state.get("skipped_a_plus") or [])
        ]
