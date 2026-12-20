"""Automated Trading Bot Orchestrator: Session Filters, Assisted Proposal Queue & Autonomous Cycles."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from shared.constants.markets import AutonomyMode, OrderSide, TradingEnvironment
from shared.models.trading import OrderRequest
from shared.utilities.time_utils import utc_now
from trading.economic_calendar.service import EconomicCalendarService
from trading.execution.engine import ExecutionEngine
from trading.execution.position_manager import LivePositionManager, PositionManagementConfig
from trading.intelligence.global_markets import get_global_trading_sessions
from trading.intelligence.radar import CyrvantaRadar, RadarOpportunity


class BotAutomationConfig(BaseModel):
    enabled: bool = False
    cycle_interval_seconds: int = Field(default=60, ge=15, le=3600)
    allowed_sessions: list[str] = Field(default_factory=lambda: ["Sydney", "Tokyo", "London", "New York"])
    respect_session_filter: bool = False
    respect_economic_blackout: bool = True
    min_signal_quality: float = Field(default=60.0, ge=40.0, le=95.0)
    trading_style: Literal["normal_trading", "realistic_scalper"] = "normal_trading"
    scalping_mode_enabled: bool = False
    strict_a_plus_only: bool = True
    max_trades_per_day: int = Field(default=8, ge=1, le=50)
    auto_scalp_burst_on_a_plus: bool = False
    magic_number: int = Field(default=202601, ge=1, le=99999999)
    max_slippage_pips: float = Field(default=1.5, ge=0.1, le=15.0)
    position_management: PositionManagementConfig = Field(default_factory=PositionManagementConfig)


class PendingTradeProposal(BaseModel):
    """Staged trade candidate awaiting explicit human approval in ASSISTED mode."""

    proposal_id: str = Field(default_factory=lambda: f"prop-{uuid4().hex[:10]}")
    workspace_id: str
    symbol: str
    side: OrderSide
    timeframe: str
    strategy_id: str
    strategy_version: str
    entry_price: float
    stop_loss: float
    take_profit: float
    risk_reward_ratio: float
    signal_quality_score: float
    rationale: str
    status: str = "pending"  # "pending" | "approved_executed" | "rejected" | "expired"
    created_at: datetime = Field(default_factory=utc_now)
    resolution_note: str | None = None


class BotCycleReport(BaseModel):
    cycle_id: str = Field(default_factory=lambda: f"cyc-{uuid4().hex[:8]}")
    ran_at: datetime = Field(default_factory=utc_now)
    autonomy_mode: str
    active_sessions: list[str]
    skipped_reason: str | None = None
    opportunities_evaluated: int = 0
    proposals_staged: int = 0
    autonomous_orders_submitted: int = 0
    position_adjustments: int = 0
    notes: list[str] = Field(default_factory=list)


class AutomationBotOrchestrator:
    """Coordinates Radar scanning, Assisted trade proposals, Autonomous Risk-Gated cycles & SL management."""

    def __init__(
        self,
        *,
        workspace_id: str,
        radar: CyrvantaRadar,
        execution_engine: ExecutionEngine,
        calendar_service: EconomicCalendarService,
        position_manager: LivePositionManager | None = None,
        config: BotAutomationConfig | None = None,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
    ) -> None:
        self.workspace_id = workspace_id
        self.radar = radar
        self.execution_engine = execution_engine
        self.calendar_service = calendar_service
        self.config = config or BotAutomationConfig()
        self.position_manager = position_manager or LivePositionManager(self.config.position_management)
        self.environment = environment
        self._proposals: dict[str, PendingTradeProposal] = {}
        self._cycle_history: list[BotCycleReport] = []
        self._pending_executed_events: list[tuple[OrderRequest, Any, Any, Any]] = []
        self._pending_sl_tp_closed_ids: list[str] = []
        self._pending_limit_filled_count: int = 0
        self._auto_trades_by_day: dict[str, int] = {}

    def drain_executed_events(self) -> list[tuple[OrderRequest, Any, Any, Any]]:
        events = list(self._pending_executed_events)
        self._pending_executed_events.clear()
        return events

    def drain_sl_tp_closed_ids(self) -> list[str]:
        ids = list(self._pending_sl_tp_closed_ids)
        self._pending_sl_tp_closed_ids.clear()
        return ids

    def drain_pending_limit_fills(self) -> int:
        cnt = self._pending_limit_filled_count
        self._pending_limit_filled_count = 0
        return cnt

    def update_config(self, patch: dict[str, Any]) -> BotAutomationConfig:
        data = self.config.model_dump()
        if "position_management" in patch and isinstance(patch["position_management"], dict):
            pm_data = data["position_management"]
            pm_data.update(patch["position_management"])
            patch = {**patch, "position_management": pm_data}
        data.update(patch)
        self.config = BotAutomationConfig(**data)
        self.position_manager.config = self.config.position_management
        return self.config

    def list_proposals(self, *, only_pending: bool = False) -> list[PendingTradeProposal]:
        items = list(reversed(list(self._proposals.values())))
        if only_pending:
            return [p for p in items if p.status == "pending"]
        return items[:50]

    def stage_proposal(self, opp: RadarOpportunity) -> PendingTradeProposal:
        # Deduplicate pending proposals by symbol + side + strategy
        for existing in self._proposals.values():
            if (
                existing.status == "pending"
                and existing.symbol == opp.symbol
                and existing.strategy_id == opp.strategy_id
                and existing.side.value == ("buy" if opp.direction == "bullish" else "sell")
            ):
                return existing

        prop = PendingTradeProposal(
            workspace_id=self.workspace_id,
            symbol=opp.symbol,
            side=OrderSide.BUY if opp.direction == "bullish" else OrderSide.SELL,
            timeframe=opp.timeframe,
            strategy_id=opp.strategy_id,
            strategy_version=opp.strategy_version,
            entry_price=opp.entry_price,
            stop_loss=opp.stop_loss,
            take_profit=opp.take_profit,
            risk_reward_ratio=opp.risk_reward_ratio,
            signal_quality_score=opp.signal_quality_score,
            rationale=opp.explanation,
        )
        self._proposals[prop.proposal_id] = prop
        return prop

    def approve_proposal(self, proposal_id: str, user_id: str) -> dict[str, Any]:
        prop = self._proposals.get(proposal_id)
        if prop is None:
            raise KeyError(f"Proposal '{proposal_id}' not found.")
        if prop.status != "pending":
            raise ValueError(f"Proposal '{proposal_id}' is already {prop.status}.")

        active_env = (
            TradingEnvironment.LIVE
            if (
                self.environment == TradingEnvironment.LIVE
                and self.execution_engine.risk_engine.limits.allow_live_trading
            )
            else TradingEnvironment.DEMO
        )
        order = OrderRequest(
            workspace_id=self.workspace_id,
            symbol=prop.symbol,
            side=prop.side,
            requested_price=prop.entry_price,
            stop_loss=prop.stop_loss,
            take_profit=prop.take_profit,
            trailing_stop=self.config.position_management.trailing_stop_enabled,
            strategy_id=prop.strategy_id,
            strategy_version=prop.strategy_version,
            approved_by_user_id=user_id,
            environment=active_env,
            metadata={"magic_number": self.config.magic_number, "proposal_id": prop.proposal_id},
        )
        approval, report, audit = self.execution_engine.submit_with_risk_check(order)
        self._pending_executed_events.append((order, approval, report, audit))
        if approval.approved:
            prop.status = "approved_executed"
            prop.resolution_note = f"Approved by {user_id}; broker order {report.broker_order_id}."
        else:
            prop.status = "rejected"
            prop.resolution_note = "; ".join(approval.rejection_reasons)
        return {
            "proposal": prop.model_dump(mode="json"),
            "risk_approval": approval.model_dump(mode="json"),
            "execution": report.model_dump(mode="json"),
            "audit_id": audit.audit_id,
        }

    def reject_proposal(self, proposal_id: str, reason: str = "Rejected by trader") -> PendingTradeProposal:
        prop = self._proposals.get(proposal_id)
        if prop is None:
            raise KeyError(f"Proposal '{proposal_id}' not found.")
        prop.status = "rejected"
        prop.resolution_note = reason
        return prop

    def run_cycle(self) -> BotCycleReport:
        """Execute one complete deterministic bot orchestration cycle."""
        mode = self.execution_engine.risk_engine.state.autonomy_mode
        sessions = get_global_trading_sessions()
        active_sessions: list[str] = sessions["active_sessions"]
        notes: list[str] = []

        # 1. Enforce resting pending order fills + SL/TP hits + manage open positions
        adjustments = 0
        broker = self.execution_engine.broker
        if hasattr(broker, "evaluate_pending_orders") and broker.health_check():
            try:
                filled_pending = broker.evaluate_pending_orders()
                if filled_pending:
                    self._pending_limit_filled_count += len(filled_pending)
                    adjustments += len(filled_pending)
                    self.execution_engine.portfolio.sync_from_broker(broker.get_open_positions())
            except Exception as exc:
                notes.append(f"Pending order check skipped: {exc}")
        if hasattr(broker, "evaluate_sl_tp_triggers") and broker.health_check():
            try:
                hit_ids = broker.evaluate_sl_tp_triggers()
                if hit_ids:
                    self._pending_sl_tp_closed_ids.extend(hit_ids)
                    adjustments += len(hit_ids)
                    self.execution_engine.portfolio.sync_from_broker(broker.get_open_positions())
            except Exception as exc:
                notes.append(f"SL/TP check skipped: {exc}")

        open_positions = (
            broker.get_open_positions()
            if broker.health_check()
            else []
        )
        for pos in open_positions:
            try:
                if self.position_manager.is_time_expired(pos):
                    self.execution_engine.close_position(pos.position_id, reason="scalp_max_hold_exit")
                    self._pending_sl_tp_closed_ids.append(pos.position_id)
                    adjustments += 1
                    notes.append(
                        f"Time-stop exit on {pos.symbol} ({pos.position_id}) after "
                        f"{self.position_manager.config.max_hold_minutes}m scalper limit."
                    )
                    continue
                tick = self.execution_engine.broker.get_latest_tick(pos.symbol)
                evts = self.position_manager.evaluate_position(pos, tick)
                if evts:
                    try:
                        self.execution_engine.modify_position(
                            pos.position_id,
                            stop_loss=pos.stop_loss,
                            take_profit=pos.take_profit,
                            trailing_stop=pos.trailing_stop,
                        )
                    except Exception as mod_exc:
                        notes.append(f"Broker SL/TP modify skipped on {pos.symbol}: {mod_exc}")
                adjustments += len(evts)
            except Exception as exc:
                notes.append(f"Position maintenance error on {pos.symbol}: {exc}")

        if self.execution_engine.risk_engine.state.emergency_stop_active:
            rep = BotCycleReport(
                autonomy_mode=mode.value,
                active_sessions=active_sessions,
                skipped_reason="Emergency Stop is active.",
                position_adjustments=adjustments,
                notes=notes,
            )
            self._cycle_history.append(rep)
            return rep

        if self.config.respect_session_filter and not any(
            s in self.config.allowed_sessions for s in active_sessions
        ):
            rep = BotCycleReport(
                autonomy_mode=mode.value,
                active_sessions=active_sessions,
                skipped_reason="Outside configured trading session schedule.",
                position_adjustments=adjustments,
                notes=notes,
            )
            self._cycle_history.append(rep)
            return rep

        scan = self.radar.scan(open_positions=open_positions)
        proposals_staged = 0
        auto_submitted = 0

        today_key = utc_now().strftime("%Y-%m-%d")
        active_env = self.environment
        for opp in scan.opportunities:
            if opp.signal_quality_score < self.config.min_signal_quality:
                continue
            if self.config.strict_a_plus_only and opp.setup_grade != "A+":
                continue
            if self.config.respect_economic_blackout:
                blackouts = self.calendar_service.get_active_blackout_events(opp.symbol)
                if blackouts:
                    notes.append(f"Skipped {opp.symbol}: economic blackout ({', '.join(blackouts)}).")
                    continue

            if mode == AutonomyMode.MANUAL:
                notes.append(
                    f"Manual mode: logged opportunity {opp.symbol} ({opp.strategy_id}) without staging."
                )
            elif mode == AutonomyMode.ASSISTED:
                self.stage_proposal(opp)
                proposals_staged += 1
            elif mode == AutonomyMode.AUTONOMOUS:
                day_count = self._auto_trades_by_day.get(today_key, 0)
                if day_count >= self.config.max_trades_per_day:
                    notes.append(
                        f"Daily auto cap reached ({day_count}/{self.config.max_trades_per_day}) "
                        "— strict capital preservation."
                    )
                    break
                order = OrderRequest(
                    workspace_id=self.workspace_id,
                    symbol=opp.symbol,
                    side=OrderSide.BUY if opp.direction == "bullish" else OrderSide.SELL,
                    requested_price=opp.entry_price,
                    stop_loss=opp.stop_loss,
                    take_profit=opp.take_profit,
                    trailing_stop=self.config.position_management.trailing_stop_enabled,
                    strategy_id=opp.strategy_id,
                    strategy_version=opp.strategy_version,
                    environment=active_env,
                    metadata={
                        "magic_number": self.config.magic_number,
                        "source": "bot_orchestrator",
                        "scalping_mode": self.config.scalping_mode_enabled,
                    },
                )
                approval, report, audit = self.execution_engine.submit_with_risk_check(order)
                self._pending_executed_events.append((order, approval, report, audit))
                if approval.approved:
                    auto_submitted += 1
                    self._auto_trades_by_day[today_key] = day_count + 1
                else:
                    notes.append(
                        f"Autonomous {opp.symbol} blocked by Risk Engine: "
                        f"{approval.rejection_reasons[0] if approval.rejection_reasons else 'rejected'}."
                    )

        rep = BotCycleReport(
            autonomy_mode=mode.value,
            active_sessions=active_sessions,
            opportunities_evaluated=len(scan.opportunities),
            proposals_staged=proposals_staged,
            autonomous_orders_submitted=auto_submitted,
            position_adjustments=adjustments,
            notes=notes,
        )
        self._cycle_history.append(rep)
        return rep

    def recent_cycles(self, limit: int = 20) -> list[BotCycleReport]:
        return list(reversed(self._cycle_history[-limit:]))
