"""Risk-gated Execution Engine with centralized risk inputs, bounded retries & safe kill switch."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from shared.constants.markets import OrderSide, OrderStatus, Timeframe, get_instrument_spec
from shared.models.trading import (
    AccountSnapshot,
    ClosedTrade,
    ExecutionReport,
    MarketContext,
    OHLCVBar,
    OrderRequest,
    Position,
    ReconciliationReport,
    RiskApproval,
    TradeAuditRecord,
    TradeSignal,
)
from shared.utilities.exceptions import (
    BrokerConnectionError,
    DataValidationError,
    EmergencyStopActiveError,
    ExecutionError,
    RiskViolationError,
    StaleDataError,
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
    """Executes ONLY RiskEngine-verified orders with strict idempotency and centralized controls."""

    def __init__(
        self,
        broker: BrokerAdapter,
        risk_engine: RiskEngine,
        portfolio: PortfolioManager,
        *,
        audit_ledger: TradeAuditLedger | None = None,
        session_shield: SessionLiquidityShield | None = None,
        calendar_service: Any | None = None,
        correlation_shield: Any | None = None,
        guardrails: Any | None = None,
        fx_converter: Any | None = None,
        bar_fetcher: Callable[[str, Timeframe, int], list[OHLCVBar]] | None = None,
        data_validator: Any | None = None,
        portfolio_allocator: Any | None = None,
        intelligence: Any | None = None,
        observatory: Any | None = None,
        account_enricher: Callable[[str, AccountSnapshot], AccountSnapshot] | None = None,
        max_retries: int = 3,
        retry_backoff_seconds: float = 0.05,
        max_order_history: int = 5000,
    ) -> None:
        self.broker = broker
        self.risk_engine = risk_engine
        self.portfolio = portfolio
        self.audit_ledger = audit_ledger or TradeAuditLedger()
        self.session_shield = session_shield
        self.calendar_service = calendar_service
        self.correlation_shield = correlation_shield
        self.guardrails = guardrails
        self.fx_converter = fx_converter
        self.bar_fetcher = bar_fetcher
        self.data_validator = data_validator
        self.portfolio_allocator = portfolio_allocator
        self.intelligence = intelligence
        self.observatory = observatory
        self.account_enricher = account_enricher
        self.reconciler = PositionReconciler()
        self.max_retries = max(1, min(max_retries, 5))
        self.retry_backoff_seconds = retry_backoff_seconds
        self._max_order_history = max(100, max_order_history)
        self._order_history: OrderedDict[str, ExecutionReport] = OrderedDict()
        self._last_closed_by_position_id: OrderedDict[str, ClosedTrade] = OrderedDict()
        self._lock = threading.RLock()

    def _store_order_history(self, client_order_id: str, report: ExecutionReport) -> None:
        self._order_history[client_order_id] = report
        self._order_history.move_to_end(client_order_id)
        while len(self._order_history) > self._max_order_history:
            self._order_history.popitem(last=False)

    def _resolve_account_to_usd_rate(self) -> float:
        acct_ccy = self.risk_engine.limits.account_currency.upper()
        if acct_ccy == "USD":
            return 1.0
        if self.fx_converter is not None:
            try:
                conv = self.fx_converter.convert(1.0, acct_ccy, "USD")
                rate = float(conv.get("rate") or conv.get("converted_amount") or 0.0)
                if rate > 0:
                    return rate
            except Exception as exc:
                logger.debug("FX converter rate lookup skipped for %s: %s", acct_ccy, exc)
        for pair, invert in ((f"{acct_ccy}USD", False), (f"USD{acct_ccy}", True)):
            try:
                t_fx = self.broker.get_latest_tick(pair)
                if t_fx.mid > 0:
                    return (1.0 / t_fx.mid) if invert else t_fx.mid
            except Exception as exc:
                logger.debug("FX tick lookup skipped for %s: %s", pair, exc)
                continue
        return 1.0

    def _fetch_bars_safe(self, symbol: str, timeframe: Timeframe, limit: int) -> list[OHLCVBar]:
        if self.bar_fetcher is not None:
            try:
                return self.bar_fetcher(symbol, timeframe, limit)
            except Exception as exc:
                logger.debug("bar_fetcher skipped for %s: %s", symbol, exc)
        try:
            return self.broker.get_historical_bars(symbol, timeframe, limit=limit)
        except Exception as exc:
            logger.debug("broker.get_historical_bars skipped for %s: %s", symbol, exc)
            return []

    def submit_with_risk_check(
        self,
        order: OrderRequest,
        *,
        signal: TradeSignal | None = None,
        market_context: MarketContext | None = None,
    ) -> tuple[RiskApproval, ExecutionReport, TradeAuditRecord]:
        """Standard safe pipeline: live state + central RiskEngine -> ExecutionEngine -> Audit."""
        with self._lock:
            return self._submit_with_risk_check_locked(order, signal=signal, market_context=market_context)

    def _submit_with_risk_check_locked(
        self,
        order: OrderRequest,
        *,
        signal: TradeSignal | None = None,
        market_context: MarketContext | None = None,
    ) -> tuple[RiskApproval, ExecutionReport, TradeAuditRecord]:
        t0 = time.perf_counter()
        account = self.broker.get_account_snapshot(workspace_id=order.workspace_id)
        if self.account_enricher is not None:
            try:
                account = self.account_enricher(order.workspace_id, account)
            except Exception as exc:
                logger.debug("Account watermark enrichment skipped: %s", exc)
        latest_tick = self.broker.get_latest_tick(order.symbol)

        # Keep portfolio mirror current with broker open positions before computing risk inputs
        try:
            open_positions = self.broker.get_open_positions()
            if open_positions or not self.portfolio.get_positions():
                self.portfolio.sync_from_broker(open_positions)
        except Exception as exc:
            logger.debug("Pre-trade portfolio sync skipped: %s", exc)
            open_positions = self.portfolio.get_positions()

        # Enrich account snapshot exposure from open positions if external broker returned 0/empty
        if open_positions and (account.total_exposure_usd <= 0.0 or not account.exposure_by_symbol_usd):
            exp_by_sym: dict[str, float] = {}
            for pos in open_positions:
                spec_p = get_instrument_spec(pos.symbol)
                margin_usd = (
                    pos.volume_lots * spec_p.notional_usd_per_standard_lot(pos.current_price)
                ) / max(1.0, self.risk_engine.limits.leverage)
                exp_by_sym[pos.symbol] = round(exp_by_sym.get(pos.symbol, 0.0) + margin_usd, 2)
            total_exp = round(sum(exp_by_sym.values()), 2)
            account = account.model_copy(
                update={
                    "open_positions_count": max(account.open_positions_count, len(open_positions)),
                    "total_exposure_usd": max(account.total_exposure_usd, total_exp),
                    "exposure_by_symbol_usd": account.exposure_by_symbol_usd or exp_by_sym,
                }
            )

        # 1. Tick data validation (malformed/stale market data never silently enters execution)
        data_blocks: list[str] = []
        if self.data_validator is not None:
            try:
                spec_o = get_instrument_spec(order.symbol)
                spread_cap = (
                    min(self.risk_engine.limits.max_spread_pips, spec_o.default_max_spread_pips)
                    if (self.risk_engine.limits.max_spread_pips < 3.0 or order.symbol == "EURUSD")
                    else max(self.risk_engine.limits.max_spread_pips, spec_o.default_max_spread_pips)
                )
                self.data_validator.validate_tick(
                    latest_tick,
                    max_age_seconds=self.risk_engine.limits.max_data_age_seconds,
                    max_spread_pips=spread_cap,
                )
            except (StaleDataError, DataValidationError) as exc:
                data_blocks.append(f"DATA_QUALITY_GATE: {exc.message}")

        try:
            symbol_terms = self.broker.get_symbol_trading_terms(order.symbol)
        except Exception:
            symbol_terms = None

        # 2. Session & Liquidity Shield
        session_mult = 1.0
        if self.session_shield is not None and self.session_shield.config.enabled:
            shield_snap = self.session_shield.evaluate(symbol=order.symbol)
            session_mult = float(shield_snap.get("risk_multiplier", 1.0))

        # 3. Live Economic Calendar Blackout Events
        active_blackouts: list[str] = []
        if self.calendar_service is not None and self.risk_engine.limits.economic_blackout_enabled:
            try:
                active_blackouts = list(
                    self.calendar_service.get_active_blackout_events(
                        order.symbol,
                        pre_minutes=self.risk_engine.limits.economic_pre_event_minutes,
                        post_minutes=self.risk_engine.limits.economic_post_event_minutes,
                    )
                )
            except Exception as exc:
                logger.debug("Economic calendar blackout lookup skipped: %s", exc)

        # 4. Live Strategy Exposure & Total Open SL Risk %
        strategy_exposure_usd = float(
            self.portfolio.exposure_by_strategy_usd().get(order.strategy_id, 0.0)
        )
        current_open_risk_pct = self.portfolio.total_open_risk_pct(account.equity_usd)

        # 5. Live Timestamp-Aligned Cross-Asset Correlations
        symbol_correlations: dict[str, float] | None = None
        corr_scale = 1.0
        if self.correlation_shield is not None and open_positions:
            try:
                syms_needed = {p.symbol for p in open_positions} | {order.symbol}
                bars_by_sym: dict[str, list[OHLCVBar]] = {}
                for s in syms_needed:
                    bars_by_sym[s] = self._fetch_bars_safe(s, Timeframe.M15, 100)
                symbol_correlations = self.correlation_shield.pairwise_correlations_for_symbol(
                    target_symbol=order.symbol,
                    open_positions=open_positions,
                    bars_by_symbol=bars_by_sym,
                )
                corr_report = self.correlation_shield.analyze(
                    open_positions=open_positions,
                    equity_usd=account.equity_usd,
                    bars_by_symbol=bars_by_sym,
                    proposed_symbol=order.symbol,
                    proposed_side=order.side,
                    proposed_risk_pct=self.risk_engine.limits.max_per_trade_pct,
                )
                corr_scale = float(corr_report.recommended_lot_scaling_factor)
            except Exception as exc:
                logger.debug("Correlation shield lookup skipped: %s", exc)

        # 6. Central Custom Guardrails (cannot be bypassed by any route, bot, webhook, or burst)
        guardrail_blocks: list[str] = list(data_blocks)
        resolved_ctx = market_context
        if self.guardrails is not None and self.guardrails.list_rules(order.workspace_id):
            if resolved_ctx is None and self.intelligence is not None:
                try:
                    m15_b = self._fetch_bars_safe(order.symbol, Timeframe.M15, 120)
                    h4_b = self._fetch_bars_safe(order.symbol, Timeframe.H4, 80)
                    if m15_b and h4_b:
                        resolved_ctx = self.intelligence.analyze(order.symbol, m15_b, h4_b)
                except Exception as exc:
                    logger.debug("Context analysis for guardrails skipped: %s", exc)
            try:
                guardrail_blocks.extend(
                    self.guardrails.evaluate(
                        workspace_id=order.workspace_id,
                        symbol=order.symbol,
                        tick=latest_tick,
                        context=resolved_ctx,
                    )
                )
            except Exception as exc:
                logger.debug("Custom guardrails evaluation skipped: %s", exc)

        # 7. Portfolio Allocation Risk Budget (auditable allocation decision)
        portfolio_mult = 1.0
        if self.portfolio_allocator is not None:
            try:
                alloc_dec = self.portfolio_allocator.evaluate_order_allocation(
                    order=order,
                    portfolio=self.portfolio,
                    account=account,
                    correlation_scaling_factor=corr_scale,
                    per_trade_risk_pct=self.risk_engine.limits.max_per_trade_pct,
                )
                portfolio_mult = float(alloc_dec.approved_risk_multiplier)
            except Exception as exc:
                logger.debug("Portfolio allocation evaluation skipped: %s", exc)

        # 8. Live Account Currency -> USD Conversion Rate & Volatility Ratio
        account_to_usd_rate = self._resolve_account_to_usd_rate()
        vol_ratio = resolved_ctx.atr_to_median_ratio if resolved_ctx is not None else None

        approval = self.risk_engine.evaluate(
            order,
            account,
            latest_tick,
            active_blackout_events=active_blackouts,
            symbol_correlations=symbol_correlations,
            strategy_exposure_usd=strategy_exposure_usd,
            current_open_risk_pct=current_open_risk_pct,
            account_to_usd_rate=account_to_usd_rate,
            symbol_terms=symbol_terms,
            session_risk_multiplier=session_mult,
            custom_guardrail_blocks=guardrail_blocks or None,
            volatility_atr_ratio=vol_ratio,
            portfolio_risk_multiplier=portfolio_mult,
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
                market_context=resolved_ctx,
                execution=rejected_report,
            )
            self._store_order_history(order.client_order_id, rejected_report)
            if self.observatory is not None:
                self.observatory.record_execution((time.perf_counter() - t0) * 1000.0, failed=False)
            return approval, rejected_report, audit

        report = self.execute_approved_order(order, approval)
        audit = self.audit_ledger.record_decision(
            order=order,
            approval=approval,
            signal=signal,
            market_context=resolved_ctx,
            execution=report,
        )
        if self.observatory is not None:
            is_fail = report.status in (OrderStatus.FAILED, OrderStatus.REJECTED_BY_BROKER)
            self.observatory.record_execution((time.perf_counter() - t0) * 1000.0, failed=is_fail)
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
                        self._store_order_history(order.client_order_id, existing)
                        self._sync_new_position()
                        return existing

                report = self.broker.submit_order(order, approved_lots=approval.approved_lots)
                report.retry_count = retries_used
                self._store_order_history(order.client_order_id, report)
                self._sync_new_position()
                if (
                    report.status in (OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED)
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
                    "Order executed",
                    extra={
                        "client_order_id": order.client_order_id,
                        "broker_order_id": report.broker_order_id,
                        "status": report.status.value,
                        "symbol": order.symbol,
                        "lots": report.filled_lots,
                        "slippage_pips": report.slippage_pips,
                    },
                )
                return report

            except ExecutionError as exc:
                # Deterministic broker rejection (insufficient margin, invalid price/SL, etc.) — never retry!
                rejected = ExecutionReport(
                    client_order_id=order.client_order_id,
                    symbol=order.symbol,
                    side=order.side,
                    status=OrderStatus.REJECTED_BY_BROKER,
                    requested_lots=approval.approved_lots,
                    filled_lots=0.0,
                    requested_price=order.requested_price,
                    stop_loss=order.stop_loss,
                    take_profit=order.take_profit,
                    retry_count=retries_used,
                    error_message=exc.message,
                )
                self._store_order_history(order.client_order_id, rejected)
                logger.warning(
                    "Broker deterministically rejected order",
                    extra={
                        "client_order_id": order.client_order_id,
                        "symbol": order.symbol,
                        "error": exc.message,
                    },
                )
                return rejected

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
        self._store_order_history(order.client_order_id, failed)
        return failed

    def _sync_new_position(self) -> None:
        try:
            self.portfolio.sync_from_broker(self.broker.get_open_positions())
        except Exception as exc:
            logger.error("Failed to sync portfolio after execution", extra={"error": str(exc)})

    def modify_position(
        self,
        position_id: str,
        *,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        trailing_stop: bool | None = None,
    ) -> Position:
        """Modify SL/TP/trailing stop via the BrokerAdapter and sync internal portfolio state."""
        with self._lock:
            updated = self.broker.modify_position(
                position_id,
                stop_loss=stop_loss,
                take_profit=take_profit,
                trailing_stop=trailing_stop,
            )
            self.portfolio.record_open_position(updated)
            return updated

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
                exec_source = (
                    "simulated_demo"
                    if self.broker.broker_name == "simulated_demo"
                    else (
                        "live_broker"
                        if self.broker.environment.value == "live"
                        else "paper_broker"
                    )
                )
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
                    environment=self.broker.environment.value,
                    execution_source=exec_source,
                    cost_basis="observed_broker" if exec_source != "simulated_demo" else "estimated_model",
                )
                while len(self._last_closed_by_position_id) > 1000:
                    self._last_closed_by_position_id.popitem(last=False)
            return report

    def pop_closed_trade(self, position_id: str) -> ClosedTrade | None:
        with self._lock:
            return self._last_closed_by_position_id.pop(position_id, None)

    def reconcile_positions(self, *, halt_on_mismatch: bool = True) -> ReconciliationReport:
        with self._lock:
            broker_positions = self.broker.get_open_positions()
            internal_positions = self.portfolio.get_positions()
            broker_account = None
            try:
                broker_account = self.broker.get_account_snapshot()
            except Exception as exc:
                logger.debug("Account snapshot unavailable during reconciliation: %s", exc)
            report = self.reconciler.reconcile(
                internal_positions,
                broker_positions,
                broker_account=broker_account,
            )
            if not report.is_clean and halt_on_mismatch:
                self.risk_engine.set_new_trades_disabled(True, actor="system.reconciler")
                logger.error(
                    "Position/account reconciliation discrepancy detected; new trades disabled",
                    extra={
                        "discrepancy_count": len(report.discrepancies),
                        "account_discrepancy_count": len(report.account_discrepancies),
                    },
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
        flatten_positions: bool = False,
        scope: str = "workspace",
        scope_target: str | None = None,
    ) -> dict[str, Any]:
        """Halt new orders across the requested scope; only liquidate open positions if explicitly enabled."""
        with self._lock:
            self.risk_engine.engage_emergency_stop(
                reason=reason,
                actor=actor,
                scope=scope,
                scope_target=scope_target,
            )
            cancelled = 0
            closed_reports: list[ExecutionReport] = []
            closed_position_ids: list[str] = []
            errors: list[str] = []

            if scope == "workspace":
                try:
                    cancelled = self.broker.cancel_pending_orders()
                except Exception as exc:
                    errors.append(f"cancel_pending_orders failed: {exc}")

            if flatten_positions:
                try:
                    open_positions = self.broker.get_open_positions()
                    target_norm = (scope_target or "").strip()
                    for pos in open_positions:
                        if (
                            scope == "symbol"
                            and target_norm
                            and pos.symbol != target_norm.upper().replace("/", "")
                        ):
                            continue
                        if scope == "strategy" and target_norm and pos.strategy_id != target_norm:
                            continue
                        try:
                            rep = self.close_position(pos.position_id, reason="emergency_stop")
                            closed_reports.append(rep)
                            closed_position_ids.append(pos.position_id)
                        except Exception as exc:
                            errors.append(f"close_position({pos.position_id}) failed: {exc}")
                except Exception as exc:
                    errors.append(f"get_open_positions failed: {exc}")

            return {
                "emergency_stop_active": self.risk_engine.state.emergency_stop_active,
                "scope": scope,
                "scope_target": scope_target,
                "reason": reason,
                "actor": actor,
                "flatten_positions_requested": flatten_positions,
                "cancelled_pending_orders": cancelled,
                "closed_positions_count": len(closed_reports),
                "closed_position_ids": closed_position_ids,
                "errors": errors,
            }

    def list_orders(self) -> list[ExecutionReport]:
        return list(self._order_history.values())
