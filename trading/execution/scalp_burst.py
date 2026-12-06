"""Smart & Strict A+ Multi-Leg Scalp Burst Engine (Up to 4 Same-Pair Micro-Legs + Immediate Cut).

Enforces strict institutional discipline for veteran scalpers:
- ONLY allowed on strict verified A+ setups (grade == "A+" and confluence >= 80%) with zero hard blocks.
- Risk-Split Conservation Law: Total risk across ALL legs combined NEVER exceeds 100% of the
  Drawdown-Throttled single-trade risk limit (e.g., 4 legs each receive 1/4 of the single-trade budget).
- Staggered quick scalp take-profits (0.6R / 1.0R / 1.5R / 2.2R) + automatic Break-Even lock after Leg 1.
- Immediate Cut Guard: Cuts ALL legs of the burst atomically if adverse snap exceeds `immediate_cut_adverse_r`
  (before full SL), spread spikes past threshold, hold timer expires, or trader triggers 1-click Cut Now.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from shared.constants.markets import OrderSide, TradingEnvironment, get_instrument_spec
from shared.models.trading import Position, Tick
from shared.utilities.time_utils import ensure_utc, utc_now


class ScalpBurstLegPlan(BaseModel):
    leg_index: int
    role: str  # QUICK_LOCK | CORE_SCALP | MOMENTUM | RUNNER
    lots: float
    stop_loss: float
    take_profit: float
    target_r: float
    risk_pct_share: float


class ScalpBurstPlan(BaseModel):
    burst_id: str = Field(default_factory=lambda: f"burst_{uuid4().hex[:10]}")
    symbol: str
    side: str
    environment: str = "demo"
    setup_grade: str
    confluence_pct: float
    entry_price: float
    stop_loss: float
    total_lots: float
    total_risk_pct: float
    legs: list[ScalpBurstLegPlan]
    immediate_cut_adverse_r: float = 0.45
    max_hold_seconds: int = 600
    entry_spread_pips: float = 1.0
    max_spread_multiplier: float = 2.0
    status: str = "PLANNED"  # PLANNED | ACTIVE | CUT_IMMEDIATELY | COMPLETED
    position_ids: list[str] = Field(default_factory=list)
    cut_reason: str | None = None
    created_at: datetime = Field(default_factory=utc_now)


class SmartScalpBurstEngine:
    """Strictly gated 2–4 leg same-pair A+ scalp burst orchestrator with atomic Immediate-Cut guard."""

    LEG_TEMPLATES: tuple[tuple[str, float], ...] = (
        ("QUICK_LOCK", 0.6),
        ("CORE_SCALP", 1.0),
        ("MOMENTUM", 1.5),
        ("RUNNER", 2.2),
    )

    def __init__(self) -> None:
        self._bursts: dict[str, ScalpBurstPlan] = {}

    def plan_burst(
        self,
        *,
        symbol: str,
        side: OrderSide,
        entry_price: float,
        stop_loss: float,
        total_approved_lots: float,
        total_risk_pct: float,
        setup_grade: str,
        confluence_pct: float,
        entry_spread_pips: float,
        legs_count: int = 4,
        immediate_cut_adverse_r: float = 0.45,
        max_hold_seconds: int = 600,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
        min_lot_override: float | None = None,
        lot_step_override: float | None = None,
    ) -> ScalpBurstPlan:
        """Validate strict A+ eligibility and split the single-trade risk budget across 2–4 scalp legs."""
        if setup_grade.upper() != "A+" or confluence_pct < 80.0:
            raise ValueError(
                f"Smart 4-Leg Scalp Burst requires strict A+ confluence (>= 80%). "
                f"Received grade={setup_grade} ({confluence_pct:.1f}%)."
            )
        count = max(2, min(4, int(legs_count)))
        sym = symbol.upper().replace("/", "")
        spec = get_instrument_spec(sym)
        sl_dist = abs(entry_price - stop_loss)
        if sl_dist <= 0:
            raise ValueError("Stop loss must differ from entry price for Scalp Burst.")
        if total_approved_lots <= 0:
            raise ValueError("Risk Engine approved 0 lots — equity or risk cap insufficient for Scalp Burst.")

        # Split single-trade lot budget strictly evenly so SUM(leg lots) <= total_approved_lots
        eff_min_lot = (
            min_lot_override if (min_lot_override is not None and min_lot_override > 0) else spec.min_lot
        )
        step = (
            lot_step_override
            if (lot_step_override is not None and lot_step_override > 0)
            else (spec.lot_step if spec.lot_step > 0 else 0.01)
        )
        raw_per_leg = total_approved_lots / count
        per_leg = round(int((raw_per_leg / step) + 1e-9) * step, 5)
        if per_leg < eff_min_lot:
            # Auto-reduce leg count if account size only supports 2–3 legs at effective min_lot
            affordable = int((total_approved_lots / eff_min_lot) + 1e-9)
            if affordable < 2:
                raise ValueError(
                    f"Single-trade safe lot size ({total_approved_lots}) is below "
                    f"2× min lot ({eff_min_lot}); use standard single-entry execution."
                )
            count = min(count, affordable)
            per_leg = round(int(((total_approved_lots / count) / step) + 1e-9) * step, 5)

        legs: list[ScalpBurstLegPlan] = []
        for idx in range(count):
            role, target_r = self.LEG_TEMPLATES[idx]
            tp = (
                round(entry_price + sl_dist * target_r, spec.digits)
                if side == OrderSide.BUY
                else round(entry_price - sl_dist * target_r, spec.digits)
            )
            legs.append(
                ScalpBurstLegPlan(
                    leg_index=idx + 1,
                    role=role,
                    lots=per_leg,
                    stop_loss=round(stop_loss, spec.digits),
                    take_profit=tp,
                    target_r=target_r,
                    risk_pct_share=round(total_risk_pct / count, 4),
                )
            )

        plan = ScalpBurstPlan(
            symbol=sym,
            side=side.value,
            environment=environment.value,
            setup_grade="A+",
            confluence_pct=round(confluence_pct, 1),
            entry_price=round(entry_price, spec.digits),
            stop_loss=round(stop_loss, spec.digits),
            total_lots=round(sum(leg.lots for leg in legs), 5),
            total_risk_pct=round(total_risk_pct, 4),
            legs=legs,
            immediate_cut_adverse_r=max(0.2, min(0.95, float(immediate_cut_adverse_r))),
            max_hold_seconds=max(60, min(3600, int(max_hold_seconds))),
            entry_spread_pips=round(entry_spread_pips, 2),
            status="PLANNED",
        )
        return plan

    def register_active(self, plan: ScalpBurstPlan, position_ids: list[str]) -> ScalpBurstPlan:
        plan.position_ids = list(position_ids)
        plan.status = "ACTIVE" if position_ids else "COMPLETED"
        self._bursts[plan.burst_id] = plan
        return plan

    def check_immediate_cut(
        self,
        *,
        burst_id: str,
        tick: Tick,
        open_positions: list[Position],
        now: datetime | None = None,
    ) -> tuple[bool, str | None]:
        """Evaluate whether a live scalp burst must be cut IMMEDIATELY to protect scalp edge."""
        burst = self._bursts.get(burst_id)
        if burst is None or burst.status != "ACTIVE":
            return False, None
        ref_now = ensure_utc(now) if now is not None else utc_now()
        active_ids = {p.position_id for p in open_positions}
        live_legs = [pid for pid in burst.position_ids if pid in active_ids]
        if not live_legs:
            burst.status = "COMPLETED"
            return False, None

        # 1. Spread blowout cut
        if (
            burst.entry_spread_pips > 0
            and tick.spread_pips >= burst.entry_spread_pips * burst.max_spread_multiplier
        ):
            return (
                True,
                f"Spread spiked to {tick.spread_pips:.2f}p "
                f"(>={burst.max_spread_multiplier:.1f}× entry) — immediate scalp cut.",
            )

        # 2. Micro-invalidation adverse snap before full SL
        sl_dist = abs(burst.entry_price - burst.stop_loss)
        if sl_dist > 0:
            cur = tick.bid if burst.side == "buy" else tick.ask
            adverse = (burst.entry_price - cur) if burst.side == "buy" else (cur - burst.entry_price)
            adverse_r = adverse / sl_dist
            if adverse_r >= burst.immediate_cut_adverse_r:
                return (
                    True,
                    f"Adverse snap reached -{adverse_r:.2f}R "
                    f"(>= -{burst.immediate_cut_adverse_r:.2f}R cut guard) — immediate cut.",
                )

        # 3. Scalp time-stop expiration (if momentum stalled)
        elapsed = (ref_now - ensure_utc(burst.created_at)).total_seconds()
        if elapsed >= burst.max_hold_seconds:
            return (
                True,
                f"Scalp hold timer expired ({int(elapsed)}s >= {burst.max_hold_seconds}s) "
                "— cutting stale burst.",
            )

        return False, None

    def mark_cut(self, burst_id: str, reason: str) -> ScalpBurstPlan | None:
        burst = self._bursts.get(burst_id)
        if burst is not None:
            burst.status = "CUT_IMMEDIATELY"
            burst.cut_reason = reason
        return burst

    def list_bursts(
        self, *, environment: TradingEnvironment = TradingEnvironment.DEMO
    ) -> list[dict[str, Any]]:
        return [
            b.model_dump(mode="json") for b in self._bursts.values() if b.environment == environment.value
        ][-12:][::-1]

    def export_state(self) -> dict[str, Any]:
        return {"bursts": [b.model_dump(mode="json") for b in self._bursts.values()][-40:]}

    def import_state(self, state: dict[str, Any]) -> None:
        if not state:
            return
        for raw in state.get("bursts") or []:
            plan = ScalpBurstPlan.model_validate(raw)
            self._bursts[plan.burst_id] = plan
