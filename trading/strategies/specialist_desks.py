"""Specialist Desks Coordinator: 6 Specialist Trading Desks sharing account risk rules,
tagging every trade by `desk_id`, tracking per-desk P&L (strictly Demo vs Live isolated),
and auto-resting any desk after a configurable losing streak.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field

from shared.constants.markets import TradingEnvironment
from shared.models.trading import OHLCVBar, Tick
from shared.utilities.time_utils import ensure_utc, utc_now
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.strategies.registry import StrategyCoordinator


class SpecialistDeskDefinition(BaseModel):
    desk_id: str
    display_name: str
    mandate: str
    strategy_ids: list[str]
    is_house_fallback: bool = False
    max_consecutive_losses: int = 3
    rest_cooldown_minutes: int = 90


SPECIALIST_DESK_DEFINITIONS: list[SpecialistDeskDefinition] = [
    SpecialistDeskDefinition(
        desk_id="desk_trend",
        display_name="Trend Desk",
        mandate="Higher-timeframe directional pullbacks and sustained trend continuation.",
        strategy_ids=["multi_pair_trend_following", "eurusd_trend_following"],
    ),
    SpecialistDeskDefinition(
        desk_id="desk_reversal",
        display_name="Reversal Desk",
        mandate="Range-bound mean-reversion fading stretched RSI/Bollinger extremes.",
        strategy_ids=["mean_reversion"],
    ),
    SpecialistDeskDefinition(
        desk_id="desk_smart_money",
        display_name="Smart-Money Desk",
        mandate="Order Blocks, buy/sell-side Liquidity Sweeps, BOS & PDH/PDL mitigations.",
        strategy_ids=["smc_orderblock_liquidity", "smc_structure_pullback"],
    ),
    SpecialistDeskDefinition(
        desk_id="desk_institutional",
        display_name="Institutional Macro Desk",
        mandate="Post-catalyst fundamental drift & H4 institutional momentum regimes.",
        strategy_ids=["news_fundamental_catalyst", "macd_momentum"],
    ),
    SpecialistDeskDefinition(
        desk_id="desk_breakout",
        display_name="Breakout Desk",
        mandate="Volatility range expansion and Donchian channel breakouts.",
        strategy_ids=["breakout_strategy"],
    ),
    SpecialistDeskDefinition(
        desk_id="desk_house",
        display_name="House Fallback Desk",
        mandate="Conservative fallback engaged only when specialist desks stand aside or rest.",
        strategy_ids=["ema_scalping"],
        is_house_fallback=True,
    ),
]

DESK_DEF_MAP: dict[str, SpecialistDeskDefinition] = {d.desk_id: d for d in SPECIALIST_DESK_DEFINITIONS}


def resolve_desk_for_strategy(strategy_id: str) -> str:
    for d in SPECIALIST_DESK_DEFINITIONS:
        if strategy_id in d.strategy_ids:
            return d.desk_id
    return "desk_house"


class SpecialistDeskStatus(BaseModel):
    desk_id: str
    display_name: str
    mandate: str
    environment: str = TradingEnvironment.DEMO.value
    is_house_fallback: bool = False
    strategy_ids: list[str] = Field(default_factory=list)
    status: str = "ACTIVE"  # "ACTIVE" | "RESTING" | "PAUSED"
    resting_until: datetime | None = None
    rest_reason: str | None = None
    trades: int = 0
    wins: int = 0
    losses: int = 0
    consecutive_losses: int = 0
    realized_pnl_usd: float = 0.0
    cumulative_r: float = 0.0

    @property
    def win_rate_pct(self) -> float:
        return round((self.wins / self.trades) * 100.0, 1) if self.trades > 0 else 0.0


class DeskSignalCandidate(BaseModel):
    desk_id: str
    desk_name: str
    is_house_fallback: bool
    desk_status: str
    strategy_id: str
    verdict: str  # "BUY" | "SELL" | "WAIT"
    confidence: float
    entry_price: float = 0.0
    stop_loss: float = 0.0
    take_profit: float = 0.0
    risk_reward_ratio: float = 0.0
    rationale: str


class SpecialistDesksCoordinator:
    """Manages the 6 Specialist Desks with strict Demo vs Live state isolation & losing-streak auto-rest."""

    def __init__(self) -> None:
        # Keyed by (environment, desk_id) for strict Demo vs Live isolation
        self._state: dict[tuple[str, str], SpecialistDeskStatus] = {}
        for env in (TradingEnvironment.DEMO.value, TradingEnvironment.LIVE.value):
            for d in SPECIALIST_DESK_DEFINITIONS:
                self._state[(env, d.desk_id)] = SpecialistDeskStatus(
                    desk_id=d.desk_id,
                    display_name=d.display_name,
                    mandate=d.mandate,
                    environment=env,
                    is_house_fallback=d.is_house_fallback,
                    strategy_ids=list(d.strategy_ids),
                )

    def _get(self, desk_id: str, environment: TradingEnvironment) -> SpecialistDeskStatus:
        key = (environment.value, desk_id)
        if key not in self._state:
            raise KeyError(f"Unknown specialist desk_id: {desk_id}")
        return self._state[key]

    def _refresh_rest_timer(self, desk: SpecialistDeskStatus, ref_now: datetime) -> None:
        if (
            desk.status == "RESTING"
            and desk.resting_until is not None
            and ref_now >= ensure_utc(desk.resting_until)
        ):
            desk.status = "ACTIVE"
            desk.resting_until = None
            desk.rest_reason = None
            desk.consecutive_losses = 0

    def record_trade_outcome(
        self,
        *,
        desk_id: str,
        net_pnl_usd: float,
        r_multiple: float,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
        now: datetime | None = None,
    ) -> SpecialistDeskStatus:
        ref_now = ensure_utc(now) if now is not None else utc_now()
        desk = self._get(desk_id, environment)
        defn = DESK_DEF_MAP[desk_id]

        desk.trades += 1
        desk.realized_pnl_usd = round(desk.realized_pnl_usd + float(net_pnl_usd), 2)
        desk.cumulative_r = round(desk.cumulative_r + float(r_multiple), 3)

        if net_pnl_usd > 0 or r_multiple > 0:
            desk.wins += 1
            desk.consecutive_losses = 0
        else:
            desk.losses += 1
            desk.consecutive_losses += 1
            if desk.consecutive_losses >= defn.max_consecutive_losses:
                desk.status = "RESTING"
                desk.resting_until = ref_now + timedelta(minutes=defn.rest_cooldown_minutes)
                desk.rest_reason = (
                    f"Auto-resting after {desk.consecutive_losses} consecutive losses "
                    f"(cooldown {defn.rest_cooldown_minutes}m)."
                )
        return desk

    def resume_desk(
        self,
        desk_id: str,
        *,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
    ) -> SpecialistDeskStatus:
        desk = self._get(desk_id, environment)
        desk.status = "ACTIVE"
        desk.resting_until = None
        desk.rest_reason = None
        desk.consecutive_losses = 0
        return desk

    def list_desks(
        self,
        *,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
        now: datetime | None = None,
    ) -> list[dict[str, Any]]:
        ref_now = ensure_utc(now) if now is not None else utc_now()
        rows: list[dict[str, Any]] = []
        for d in SPECIALIST_DESK_DEFINITIONS:
            st = self._get(d.desk_id, environment)
            self._refresh_rest_timer(st, ref_now)
            item = st.model_dump(mode="json")
            item["win_rate_pct"] = st.win_rate_pct
            rows.append(item)
        return rows

    def evaluate_symbol(
        self,
        *,
        symbol: str,
        tick: Tick,
        m15_bars: list[OHLCVBar],
        h4_bars: list[OHLCVBar],
        coordinator: StrategyCoordinator,
        intelligence: MarketIntelligenceEngine,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Evaluate 6 Specialist Desks under shared risk rules; House Fallback runs if others wait."""
        ref_now = ensure_utc(now) if now is not None else utc_now()
        sym = symbol.upper().replace("/", "")
        ctx = intelligence.analyze(sym, m15_bars, h4_bars)
        candidates: list[DeskSignalCandidate] = []
        specialist_triggered = False

        for defn in SPECIALIST_DESK_DEFINITIONS:
            st = self._get(defn.desk_id, environment)
            self._refresh_rest_timer(st, ref_now)

            if st.status != "ACTIVE":
                candidates.append(
                    DeskSignalCandidate(
                        desk_id=st.desk_id,
                        desk_name=st.display_name,
                        is_house_fallback=st.is_house_fallback,
                        desk_status=st.status,
                        strategy_id=defn.strategy_ids[0],
                        verdict="WAIT",
                        confidence=0.0,
                        rationale=st.rest_reason or f"{st.display_name} is resting.",
                    )
                )
                continue

            if defn.is_house_fallback and specialist_triggered:
                candidates.append(
                    DeskSignalCandidate(
                        desk_id=st.desk_id,
                        desk_name=st.display_name,
                        is_house_fallback=True,
                        desk_status="STANDBY",
                        strategy_id=defn.strategy_ids[0],
                        verdict="WAIT",
                        confidence=0.0,
                        rationale="Standing by — a primary specialist desk already produced a setup.",
                    )
                )
                continue

            sigs = coordinator.collect_signals(sym, m15_bars, h4_bars, strategy_ids=defn.strategy_ids)
            if sigs:
                top = max(sigs, key=lambda s: s.confidence)
                if not defn.is_house_fallback:
                    specialist_triggered = True
                candidates.append(
                    DeskSignalCandidate(
                        desk_id=st.desk_id,
                        desk_name=st.display_name,
                        is_house_fallback=defn.is_house_fallback,
                        desk_status="ACTIVE",
                        strategy_id=top.strategy_id,
                        verdict=top.side.value.upper(),
                        confidence=round(top.confidence * 100.0, 1),
                        entry_price=top.entry_price,
                        stop_loss=top.stop_loss,
                        take_profit=top.take_profit,
                        risk_reward_ratio=round(top.risk_reward_ratio, 2),
                        rationale=top.rationale,
                    )
                )
            else:
                candidates.append(
                    DeskSignalCandidate(
                        desk_id=st.desk_id,
                        desk_name=st.display_name,
                        is_house_fallback=defn.is_house_fallback,
                        desk_status="ACTIVE",
                        strategy_id=defn.strategy_ids[0],
                        verdict="WAIT",
                        confidence=0.0,
                        rationale=(
                            f"No trigger at {tick.mid} — Regime {ctx.regime.value.replace('_', ' ')} "
                            f"(H4 {ctx.h4_bias.upper()}, ADX {ctx.h4_adx:.1f})."
                        ),
                    )
                )

        active_lead = next((c for c in candidates if c.verdict in ("BUY", "SELL")), None)
        return {
            "symbol": sym,
            "environment": environment.value,
            "lead_desk_id": active_lead.desk_id if active_lead else None,
            "lead_verdict": active_lead.verdict if active_lead else "WAIT",
            "desks": self.list_desks(environment=environment, now=ref_now),
            "candidates": [c.model_dump(mode="json") for c in candidates],
        }

    def export_state(self) -> dict[str, Any]:
        return {"desks": [s.model_dump(mode="json") for s in self._state.values()]}

    def import_state(self, state: dict[str, Any]) -> None:
        if not state:
            return
        for raw in state.get("desks") or []:
            st = SpecialistDeskStatus.model_validate(raw)
            self._state[(st.environment, st.desk_id)] = st
