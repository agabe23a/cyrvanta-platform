"""Risk-gated Execution Engine with bounded retries, slippage tracking, reconciliation & emergency stop."""

from __future__ import annotations

import threading
import time
from typing import Any

from shared.constants.markets import OrderSide, OrderStatus, get_instrument_spec
from shared.models.trading import (
    ClosedTrade,
    ExecutionReport,
    MarketContext,
    OrderRequest,
    ReconciliationReport,
    RiskApproval,
    TradeAuditRecord,
    TradeSignal,
)
from shared.utilities.exceptions import (
    BrokerConnectionError,
    EmergencyStopActiveError,
    RiskViolationError,
)
from shared.utilities.logging import get_logger
from shared.utilities.time_utils import utc_now
from trading.brokers.base import BrokerAdapter
from trading.execution.audit import TradeAuditLedger
from trading.execution.reconciler import PositionReconciler
from trading.execution.session_shield import SessionLiquidityShield
from trading.portfolio.manager import PortfolioManager
from trading.risk_engine.engine import RiskEngine

logger = get_logger(__name__)


class ExecutionEngine:
    """Executes ONLY RiskEngine-verified orders with strict idempotency and auditability."""

    def __init__(
        self,
        broker: BrokerAdapter,
        risk_engine: RiskEngine,
        portfolio: PortfolioManager,
        *,
        audit_ledger: TradeAuditLedger | None = None,
        session_shield: SessionLiquidityShield | None = None,
        max_retries: int = 3,
        retry_backoff_seconds: float = 0.05,
    ) -> None:
        self.broker = broker
        self.risk_engine = risk_engine
        self.portfolio = portfolio
        self.audit_ledger = audit_ledger or TradeAuditLedger()
        self.session_shield = session_shield
        self.reconciler = PositionReconciler()
        self.max_retries = max(1, min(max_retries, 5))
        self.retry_backoff_seconds = retry_backoff_seconds
        self._order_history: dict[str, ExecutionReport] = {}
        self._last_closed_by_position_id: dict[str, ClosedTrade] = {}
        self._lock = threading.RLock()

    def submit_with_risk_check(
        self,
        order: OrderRequest,
        *,
        signal: TradeSignal | None = None,
        market_context: MarketContext | None = None,
    ) -> tuple[RiskApproval, ExecutionReport, TradeAuditRecord]:
        """Standard safe pipeline: fetch account & tick -> RiskEngine -> ExecutionEngine -> Audit."""
        with self._lock:
            return self._submit_with_risk_check_locked(order, signal=signal, market_context=market_context)

    def _submit_with_risk_check_locked(
        self,
        order: OrderRequest,
        *,
        signal: TradeSignal | None = None,
        market_context: MarketContext | None = None,
    ) -> tuple[RiskApproval, ExecutionReport, TradeAuditRecord]:
        account = self.broker.get_account_snapshot(workspace_id=order.workspace_id)
        latest_tick = self.broker.get_latest_tick(order.symbol)
        try:
            symbol_terms = self.broker.get_symbol_trading_terms(order.symbol)
        except Exception:
            symbol_terms = None
        session_mult = 1.0
        if self.session_shield is not None and self.session_shield.config.enabled:
            shield_snap = self.session_shield.evaluate(symbol=order.symbol)
            session_mult = float(shield_snap.get("risk_multiplier", 1.0))
        approval = self.risk_engine.evaluate(
            order,
            account,
            latest_tick,
            symbol_terms=symbol_terms,
            session_risk_multiplier=session_mult,
        )

        if not approval.approved:
            rejected_report = ExecutionReport(
                client_order_id=order.client_order_id,
                symbol=order.symbol,
                side=order.side,
                status=OrderStatus.RISK_REJECTED,
                requested_lots=order.requested_lots or 0.0,
                filled_lots=0.0,
                requested_price=order.requested_price,
                stop_loss=order.stop_loss,
                take_profit=order.take_profit,
                error_message="; ".join(approval.rejection_reasons),
            )
            audit = self.audit_ledger.record_decision(
                order=order,
                approval=approval,
                signal=signal,
                market_context=market_context,
                execution=rejected_report,
            )
            self._order_history[order.client_order_id] = rejected_report
            return approval, rejected_report, audit

        report = self.execute_approved_order(order, approval)
        audit = self.audit_ledger.record_decision(
            order=order,
            approval=approval,
            signal=signal,
            market_context=market_context,
            execution=report,
        )
        return approval, report, audit

    def execute_approved_order(
        self,
        order: OrderRequest,
        approval: RiskApproval,
    ) -> ExecutionReport:
        """Execute an order ONLY when backed by a genuine, verified RiskApproval."""
        with self._lock:
            return self._execute_approved_order_locked(order, approval)

    def _execute_approved_order_locked(
        self,
        order: OrderRequest,
        approval: RiskApproval,
    ) -> ExecutionReport:
        if self.risk_engine.state.emergency_stop_active:
            raise EmergencyStopActiveError()
        if not approval.approved or not self.risk_engine.verify_approval(approval):
            raise RiskViolationError(
                "Execution blocked: missing or forged RiskEngine approval.",
                code="UNVERIFIED_RISK_APPROVAL",
            )

        # Idempotent local check
        if order.client_order_id in self._order_history:
            return self._order_history[order.client_order_id]

        last_error: str | None = None
        retries_used = 0

        for attempt in range(1, self.max_retries + 1):
            try:
                # Before retrying, check whether the broker already executed this client_order_id
                if attempt > 1:
                    existing = self.broker.find_order_by_client_id(order.client_order_id)
                    if existing is not None:
                        existing.retry_count = retries_used
                        self._order_history[order.client_order_id] = existing
                        self._sync_new_position()
                        return existing

                report = self.broker.submit_order(order, approved_lots=approval.approved_lots)
                report.retry_count = retries_used
                self._order_history[order.client_order_id] = report
                self._sync_new_position()
                if (
                    report.status == OrderStatus.FILLED
                    and abs(report.slippage_pips) > self.risk_engine.limits.max_slippage_warning_pips
                ):
                    logger.warning(
                        "High execution slippage detected",
                        extra={
                            "client_order_id": order.client_order_id,
                            "symbol": order.symbol,
                            "slippage_pips": report.slippage_pips,
                            "threshold_pips": self.risk_engine.limits.max_slippage_warning_pips,
                        },
                    )
                logger.info(
                    "Demo order executed",
                    extra={
                        "client_order_id": order.client_order_id,
                        "broker_order_id": report.broker_order_id,
                        "symbol": order.symbol,
                        "lots": report.filled_lots,
                        "slippage_pips": report.slippage_pips,
                    },
                )
                return report

            except BrokerConnectionError as exc:
                last_error = exc.message
                retries_used = attempt
                logger.warning(
                    "Transient broker failure during execution",
                    extra={
                        "client_order_id": order.client_order_id,
                        "attempt": attempt,
                        "max_retries": self.max_retries,
                    },
                )
                if not exc.retryable or attempt >= self.max_retries:
                    break
                if self.retry_backoff_seconds > 0:
                    time.sleep(self.retry_backoff_seconds * attempt)

        failed = ExecutionReport(
            client_order_id=order.client_order_id,
            symbol=order.symbol,
            side=order.side,
            status=OrderStatus.FAILED,
            requested_lots=approval.approved_lots,
            filled_lots=0.0,
            requested_price=order.requested_price,
            stop_loss=order.stop_loss,
            take_profit=order.take_profit,
            retry_count=retries_used,
            error_message=last_error or "Order failed after bounded retries.",
        )
        self._order_history[order.client_order_id] = failed
        return failed

    def _sync_new_position(self) -> None:
        try:
            self.portfolio.sync_from_broker(self.broker.get_open_positions())
        except Exception as exc:
            logger.error("Failed to sync portfolio after execution", extra={"error": str(exc)})

    def close_position(self, position_id: str, reason: str = "manual") -> ExecutionReport:
        with self._lock:
            pre_pos = next(
                (p for p in self.portfolio.get_positions() if p.position_id == position_id),
                None,
            )
            if pre_pos is None:
                try:
                    pre_pos = next(
                        (p for p in self.broker.get_open_positions() if p.position_id == position_id),
                        None,
                    )
                except Exception:
                    pre_pos = None
            report = self.broker.close_position(position_id, reason=reason)
            self.portfolio.remove_position(position_id)
            exit_px = report.fill_price or report.requested_price
            self.audit_ledger.attach_close_outcome(
                report.client_order_id,
                close_reason=reason,
                exit_price=exit_px,
            )
            if pre_pos is not None and exit_px > 0:
                spec = get_instrument_spec(pre_pos.symbol)
                pips = (
                    (exit_px - pre_pos.entry_price) / spec.pip_size
                    if pre_pos.side == OrderSide.BUY
                    else (pre_pos.entry_price - exit_px) / spec.pip_size
                )
                pip_val = spec.pip_value_per_standard_lot(exit_px)
                gross_pnl = round(pips * pip_val * pre_pos.volume_lots, 2)
                total_comm = round(pre_pos.commission_usd + report.commission_usd, 4)
                net_pnl = round(gross_pnl - total_comm, 2)
                risk_pips = (
                    abs(pre_pos.entry_price - pre_pos.stop_loss) / spec.pip_size
                    if pre_pos.stop_loss
                    else 0.0
                )
                risk_usd = risk_pips * pip_val * pre_pos.volume_lots if risk_pips > 0 else 0.0
                r_mult = round(net_pnl / risk_usd, 3) if risk_usd > 0 else 0.0
                self._last_closed_by_position_id[position_id] = ClosedTrade(
                    client_order_id=pre_pos.client_order_id or report.client_order_id,
                    symbol=pre_pos.symbol,
                    side=pre_pos.side,
                    strategy_id=pre_pos.strategy_id,
                    strategy_version=pre_pos.strategy_version,
                    volume_lots=pre_pos.volume_lots,
                    entry_price=pre_pos.entry_price,
                    exit_price=exit_px,
                    stop_loss=pre_pos.stop_loss,
                    take_profit=pre_pos.take_profit,
                    opened_at=pre_pos.opened_at,
                    closed_at=utc_now(),
                    close_reason=reason,
                    gross_pnl_usd=gross_pnl,
                    commission_usd=total_comm,
                    net_pnl_usd=net_pnl,
                    slippage_pips=report.slippage_pips,
                    r_multiple=r_mult,
                )
            return report

    def pop_closed_trade(self, position_id: str) -> ClosedTrade | None:
        with self._lock:
            return self._last_closed_by_position_id.pop(position_id, None)

    def reconcile_positions(self, *, halt_on_mismatch: bool = True) -> ReconciliationReport:
        with self._lock:
            broker_positions = self.broker.get_open_positions()
            internal_positions = self.portfolio.get_positions()
            report = self.reconciler.reconcile(internal_positions, broker_positions)
            if not report.is_clean and halt_on_mismatch:
                self.risk_engine.set_new_trades_disabled(True, actor="system.reconciler")
                logger.error(
                    "Position reconciliation discrepancy detected; new trades disabled",
                    extra={"discrepancy_count": len(report.discrepancies)},
                )
            return report

    def adopt_external_positions(self, *, actor: str = "operator") -> dict[str, Any]:
        """Adopt manual/external broker open positions cleanly into the internal portfolio ledger."""
        with self._lock:
            broker_positions = self.broker.get_open_positions()
            self.portfolio.sync_from_broker(broker_positions)
            if self.risk_engine.state.new_trades_disabled:
                self.risk_engine.set_new_trades_disabled(False, actor=f"reconcile_adopt:{actor}")
            report = self.reconciler.reconcile(self.portfolio.get_positions(), broker_positions)
            return {
                "adopted_count": len(broker_positions),
                "is_clean": report.is_clean,
                "new_trades_disabled": self.risk_engine.state.new_trades_disabled,
                "report": report.model_dump(mode="json"),
            }

    def trigger_emergency_stop(
        self,
        *,
        reason: str,
        actor: str,
        flatten_positions: bool = True,
    ) -> dict[str, Any]:
        """Immediately halt all trading, cancel pending orders, and optionally close open positions."""
        with self._lock:
            self.risk_engine.engage_emergency_stop(reason=reason, actor=actor)
            cancelled = 0
            closed_reports: list[ExecutionReport] = []
            errors: list[str] = []

            try:
                cancelled = self.broker.cancel_pending_orders()
            except Exception as exc:
                errors.append(f"cancel_pending_orders failed: {exc}")

            if flatten_positions:
                try:
                    open_positions = self.broker.get_open_positions()
                    for pos in open_positions:
                        try:
                            rep = self.close_position(pos.position_id, reason="emergency_stop")
                            closed_reports.append(rep)
                        except Exception as exc:
                            errors.append(f"close_position({pos.position_id}) failed: {exc}")
                except Exception as exc:
                    errors.append(f"get_open_positions failed: {exc}")

            return {
                "emergency_stop_active": True,
                "reason": reason,
                "actor": actor,
                "cancelled_pending_orders": cancelled,
                "closed_positions_count": len(closed_reports),
                "errors": errors,
            }

    def list_orders(self) -> list[ExecutionReport]:
        return list(self._order_history.values())
