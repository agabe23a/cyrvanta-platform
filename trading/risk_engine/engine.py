"""Independent Deterministic Risk Engine — authoritative gatekeeper before execution."""

from __future__ import annotations

from datetime import datetime

from shared.constants.markets import (
    AutonomyMode,
    OrderSide,
    RiskStatus,
    TradingEnvironment,
    get_instrument_spec,
)
from shared.models.trading import (
    AccountSnapshot,
    OrderRequest,
    RiskApproval,
    RiskRuleCheck,
    Tick,
)
from shared.utilities.logging import get_logger
from shared.utilities.time_utils import ensure_utc, utc_now
from trading.risk_engine.limits import KillSwitchState, RiskLimits
from trading.risk_engine.sizer import PositionSizer

logger = get_logger(__name__)


class RiskEngine:
    """Evaluates every order intent against deterministic safety rules.

    Strategies and AI insights CANNOT bypass this engine. Only `RiskEngine.evaluate()`
    produces verified `RiskApproval` instances accepted by `ExecutionEngine`.
    """

    def __init__(
        self,
        limits: RiskLimits | None = None,
        kill_switch: KillSwitchState | None = None,
    ) -> None:
        self.limits = limits or RiskLimits()
        self.state = kill_switch or KillSwitchState()
        self.sizer = PositionSizer()
        self._seen_client_order_ids: set[str] = set()
        self._last_trade_by_symbol_side: dict[tuple[str, str], datetime] = {}
        self._issued_approvals: dict[str, RiskApproval] = {}

    def verify_approval(self, approval: RiskApproval) -> bool:
        """Verify that a RiskApproval was legitimately issued by this RiskEngine instance."""
        stored = self._issued_approvals.get(approval.approval_id)
        return (
            stored is not None
            and stored.approved
            and stored.client_order_id == approval.client_order_id
            and stored.approved_lots == approval.approved_lots
        )

    def engage_emergency_stop(self, reason: str, actor: str) -> KillSwitchState:
        self.state.emergency_stop_active = True
        self.state.emergency_stop_reason = reason
        self.state.emergency_stop_triggered_at = utc_now()
        self.state.emergency_stop_triggered_by = actor
        self.state.new_trades_disabled = True
        logger.warning(
            "Emergency Stop ENGAGED",
            extra={"reason": reason, "actor": actor},
        )
        return self.state

    def reset_emergency_stop(self, actor: str, *, reenable_new_trades: bool = False) -> KillSwitchState:
        self.state.emergency_stop_active = False
        self.state.emergency_stop_reason = None
        self.state.new_trades_disabled = not reenable_new_trades
        logger.info(
            "Emergency Stop RESET",
            extra={"actor": actor, "reenable_new_trades": reenable_new_trades},
        )
        return self.state

    def set_new_trades_disabled(self, disabled: bool, actor: str) -> KillSwitchState:
        self.state.new_trades_disabled = disabled
        logger.info("Updated new_trades_disabled", extra={"disabled": disabled, "actor": actor})
        return self.state

    def set_autonomy_mode(
        self,
        mode: AutonomyMode,
        *,
        authorized_strategies: set[str] | None = None,
    ) -> KillSwitchState:
        self.state.autonomy_mode = mode
        if authorized_strategies is not None:
            self.state.authorized_autonomous_strategies = set(authorized_strategies)
        return self.state

    def compute_risk_status(self, account: AccountSnapshot) -> RiskStatus:
        """Compute live Risk Centre badge status (SAFE / ELEVATED / BREACHED / HALTED)."""
        if self.state.emergency_stop_active:
            return RiskStatus.HALTED
        if (
            account.daily_loss_pct >= self.limits.max_daily_loss_pct
            or account.drawdown_pct >= self.limits.max_drawdown_pct
        ):
            return RiskStatus.BREACHED
        daily_ratio = account.daily_loss_pct / self.limits.max_daily_loss_pct
        dd_ratio = account.drawdown_pct / self.limits.max_drawdown_pct
        exp_ratio = account.exposure_pct / self.limits.max_exposure_pct
        if max(daily_ratio, dd_ratio, exp_ratio) >= 0.70 or self.state.new_trades_disabled:
            return RiskStatus.ELEVATED
        return RiskStatus.SAFE

    def evaluate(
        self,
        order: OrderRequest,
        account: AccountSnapshot,
        latest_tick: Tick,
        *,
        now: datetime | None = None,
    ) -> RiskApproval:
        """Run all deterministic risk checks and issue a RiskApproval verdict."""
        ref_now = ensure_utc(now) if now is not None else utc_now()
        checks: list[RiskRuleCheck] = []
        rejections: list[str] = []

        def record(
            code: str,
            passed: bool,
            msg: str,
            observed: object = None,
            threshold: object = None,
        ) -> None:
            checks.append(
                RiskRuleCheck(
                    rule_code=code,
                    passed=passed,
                    message=msg,
                    observed_value=observed,
                    threshold_value=threshold,
                )
            )
            if not passed:
                rejections.append(f"{code}: {msg}")

        # 1. Emergency Stop
        record(
            "EMERGENCY_STOP_ACTIVE",
            not self.state.emergency_stop_active,
            "Emergency Stop is active; all new trading is halted."
            if self.state.emergency_stop_active
            else "Emergency Stop inactive.",
            observed=self.state.emergency_stop_active,
            threshold=False,
        )

        # 2. New trades disabled
        record(
            "NEW_TRADES_DISABLED",
            not self.state.new_trades_disabled,
            "New trades are currently disabled by operator control."
            if self.state.new_trades_disabled
            else "New trades enabled.",
            observed=self.state.new_trades_disabled,
            threshold=False,
        )

        # 3. Demo-only safety guard
        live_requested = (
            order.environment != TradingEnvironment.DEMO or account.environment != TradingEnvironment.DEMO
        )
        demo_ok = (not live_requested) or self.limits.allow_live_trading
        record(
            "LIVE_TRADING_BLOCKED",
            demo_ok,
            "Live trading is blocked unless explicitly authorized."
            if not demo_ok
            else "Demo environment verified.",
            observed=order.environment.value,
            threshold=TradingEnvironment.DEMO.value,
        )

        # 4. Autonomy Mode permission check
        mode = self.state.autonomy_mode
        if mode in (AutonomyMode.MANUAL, AutonomyMode.ASSISTED):
            autonomy_ok = bool(order.approved_by_user_id)
            autonomy_msg = (
                f"{mode.value.upper()} mode requires explicit user approval."
                if not autonomy_ok
                else f"Approved by user {order.approved_by_user_id} in {mode.value} mode."
            )
        else:
            # AUTONOMOUS mode requires strategy to be explicitly authorized (or user-approved)
            autonomy_ok = order.strategy_id in self.state.authorized_autonomous_strategies or bool(
                order.approved_by_user_id
            )
            autonomy_msg = (
                f"Strategy '{order.strategy_id}' is not authorized for AUTONOMOUS execution."
                if not autonomy_ok
                else f"Strategy '{order.strategy_id}' authorized for AUTONOMOUS mode."
            )
        record("AUTONOMY_PERMISSION", autonomy_ok, autonomy_msg, observed=mode.value)

        # 5. Stale market data check
        tick_age = (ref_now - ensure_utc(latest_tick.timestamp)).total_seconds()
        fresh_ok = -5.0 <= tick_age <= self.limits.max_data_age_seconds
        record(
            "STALE_MARKET_DATA",
            fresh_ok,
            f"Tick age {tick_age:.1f}s exceeds limit {self.limits.max_data_age_seconds}s."
            if not fresh_ok
            else f"Market data fresh ({tick_age:.1f}s).",
            observed=round(tick_age, 2),
            threshold=self.limits.max_data_age_seconds,
        )

        # 6. Spread check
        spec = get_instrument_spec(order.symbol)
        spread_limit = min(self.limits.max_spread_pips, spec.default_max_spread_pips)
        spread_ok = latest_tick.spread_pips <= spread_limit
        record(
            "EXCESSIVE_SPREAD",
            spread_ok,
            f"Spread {latest_tick.spread_pips:.2f} pips exceeds limit {spread_limit:.2f} pips."
            if not spread_ok
            else f"Spread within limit ({latest_tick.spread_pips:.2f} pips).",
            observed=round(latest_tick.spread_pips, 3),
            threshold=spread_limit,
        )

        # 7. Stop-loss presence, direction validity, and Risk:Reward floor
        sl_valid = False
        rr_ratio = 0.0
        if order.stop_loss is not None:
            if order.side == OrderSide.BUY:
                sl_valid = order.stop_loss < order.requested_price
            else:
                sl_valid = order.stop_loss > order.requested_price
        record(
            "INVALID_STOP_LOSS",
            sl_valid,
            "Order must specify a valid directional Stop Loss."
            if not sl_valid
            else "Directional Stop Loss verified.",
            observed=order.stop_loss,
        )

        rr_valid = False
        if sl_valid and order.stop_loss is not None:
            if order.take_profit is None:
                rr_valid = False
                rr_msg = "Order must specify a Take Profit to validate Risk:Reward ratio."
            else:
                tp_dir_ok = (
                    order.take_profit > order.requested_price
                    if order.side == OrderSide.BUY
                    else order.take_profit < order.requested_price
                )
                sl_dist = abs(order.requested_price - order.stop_loss)
                tp_dist = abs(order.take_profit - order.requested_price)
                rr_ratio = round(tp_dist / sl_dist, 3) if sl_dist > 0 else 0.0
                rr_valid = tp_dir_ok and rr_ratio >= self.limits.min_risk_reward
                rr_msg = (
                    f"Reward:Risk {rr_ratio:.2f} below minimum {self.limits.min_risk_reward:.2f}."
                    if not rr_valid
                    else f"Reward:Risk {rr_ratio:.2f} meets minimum."
                )
        else:
            rr_msg = "Cannot compute Reward:Risk without valid Stop Loss."
        record(
            "INSUFFICIENT_RISK_REWARD",
            rr_valid,
            rr_msg,
            observed=rr_ratio,
            threshold=self.limits.min_risk_reward,
        )

        # 8. Duplicate order & symbol-side cooldown check
        dup_ok = order.client_order_id not in self._seen_client_order_ids
        record(
            "DUPLICATE_ORDER",
            dup_ok,
            f"Duplicate client_order_id '{order.client_order_id}' detected."
            if not dup_ok
            else "Unique client_order_id verified.",
            observed=order.client_order_id,
        )

        cooldown_key = (order.symbol, order.side.value)
        last_ts = self._last_trade_by_symbol_side.get(cooldown_key)
        cooldown_ok = True
        elapsed_cd = None
        if last_ts is not None and self.limits.duplicate_cooldown_seconds > 0:
            elapsed_cd = (ref_now - last_ts).total_seconds()
            cooldown_ok = elapsed_cd >= self.limits.duplicate_cooldown_seconds
        record(
            "COOLDOWN_ACTIVE",
            cooldown_ok,
            (
                f"Cooldown active for {order.symbol} {order.side.value} "
                f"({elapsed_cd:.0f}s < {self.limits.duplicate_cooldown_seconds}s)."
            )
            if not cooldown_ok and elapsed_cd is not None
            else "Cooldown satisfied.",
            observed=round(elapsed_cd, 1) if elapsed_cd is not None else None,
            threshold=self.limits.duplicate_cooldown_seconds,
        )

        # 9. Daily loss limit check
        daily_ok = account.daily_loss_pct < self.limits.max_daily_loss_pct
        record(
            "DAILY_LOSS_LIMIT_BREACHED",
            daily_ok,
            (
                f"Daily loss {account.daily_loss_pct:.2f}% reached/exceeded limit "
                f"{self.limits.max_daily_loss_pct:.2f}%."
            )
            if not daily_ok
            else f"Daily loss {account.daily_loss_pct:.2f}% within limit.",
            observed=round(account.daily_loss_pct, 2),
            threshold=self.limits.max_daily_loss_pct,
        )

        # 10. Maximum drawdown check
        dd_ok = account.drawdown_pct < self.limits.max_drawdown_pct
        record(
            "MAX_DRAWDOWN_BREACHED",
            dd_ok,
            (
                f"Drawdown {account.drawdown_pct:.2f}% reached/exceeded limit "
                f"{self.limits.max_drawdown_pct:.2f}%."
            )
            if not dd_ok
            else f"Drawdown {account.drawdown_pct:.2f}% within limit.",
            observed=round(account.drawdown_pct, 2),
            threshold=self.limits.max_drawdown_pct,
        )

        # 11. Max concurrent open positions
        pos_ok = account.open_positions_count < self.limits.max_open_positions
        record(
            "MAX_OPEN_POSITIONS_REACHED",
            pos_ok,
            f"Open positions ({account.open_positions_count}) at limit ({self.limits.max_open_positions})."
            if not pos_ok
            else f"Open positions ({account.open_positions_count}) below limit.",
            observed=account.open_positions_count,
            threshold=self.limits.max_open_positions,
        )

        # 12. Position Sizing (Fixed Fractional Risk bounded by exposure headroom on auto-size)
        if sl_valid and order.stop_loss is not None:
            rem_total_exp = max(
                0.0,
                (account.equity_usd * (self.limits.max_exposure_pct / 100.0)) - account.total_exposure_usd,
            )
            rem_sym_exp = max(
                0.0,
                (account.equity_usd * (self.limits.max_single_instrument_exposure_pct / 100.0))
                - account.exposure_by_symbol_usd.get(order.symbol, 0.0),
            )
            max_add_exp = min(rem_total_exp, rem_sym_exp)

            size = self.sizer.calculate(
                symbol=order.symbol,
                equity_usd=account.equity_usd,
                entry_price=order.requested_price,
                stop_loss=order.stop_loss,
                risk_pct=self.limits.max_per_trade_pct,
                max_position_lots=self.limits.max_position_lots,
                leverage=self.limits.leverage,
                requested_lots=order.requested_lots,
                max_additional_exposure_usd=max_add_exp if order.requested_lots is None else None,
            )
            # Also reject if user explicitly demanded lots that would violate per-trade risk limit
            if order.requested_lots is not None:
                sl_pips = abs(order.requested_price - order.stop_loss) / spec.pip_size
                req_risk_usd = (
                    order.requested_lots * sl_pips * spec.pip_value_per_standard_lot(order.requested_price)
                )
                req_risk_pct = (
                    (req_risk_usd / account.equity_usd) * 100.0 if account.equity_usd > 0 else 100.0
                )
                req_within_risk = (
                    req_risk_pct <= self.limits.max_per_trade_pct + 1e-6
                    and order.requested_lots <= self.limits.max_position_lots
                )
                record(
                    "EXCESSIVE_POSITION_SIZE",
                    req_within_risk,
                    f"Requested {order.requested_lots} lots risks {req_risk_pct:.2f}% "
                    f"(limit {self.limits.max_per_trade_pct:.2f}%, max {self.limits.max_position_lots} lots)."
                    if not req_within_risk
                    else f"Requested {order.requested_lots} lots within risk bounds ({req_risk_pct:.2f}%).",
                    observed=round(req_risk_pct, 2),
                    threshold=self.limits.max_per_trade_pct,
                )
        else:
            from trading.risk_engine.sizer import PositionSizeResult

            size = PositionSizeResult(0.0, 0.0, 0.0, 0.0, 0.0)

        size_ok = size.lots >= spec.min_lot
        record(
            "POSITION_SIZE_TOO_SMALL",
            size_ok,
            f"Computed safe lot size {size.lots} is below broker minimum {spec.min_lot}."
            if not size_ok
            else f"Approved lot size {size.lots} (risk ${size.risk_usd:.2f} / {size.risk_pct:.2f}%).",
            observed=size.lots,
            threshold=spec.min_lot,
        )

        # 13. Exposure Caps (Total & Single-Instrument)
        projected_total_usd = account.total_exposure_usd + size.notional_exposure_usd
        projected_total_pct = (
            round((projected_total_usd / account.equity_usd) * 100.0, 2) if account.equity_usd > 0 else 100.0
        )
        projected_sym_usd = account.exposure_by_symbol_usd.get(order.symbol, 0.0) + size.notional_exposure_usd
        projected_sym_pct = (
            round((projected_sym_usd / account.equity_usd) * 100.0, 2) if account.equity_usd > 0 else 100.0
        )

        total_exp_ok = projected_total_pct <= self.limits.max_exposure_pct
        record(
            "MAX_EXPOSURE_EXCEEDED",
            total_exp_ok,
            (
                f"Projected total exposure {projected_total_pct:.2f}% exceeds limit "
                f"{self.limits.max_exposure_pct:.2f}%."
            )
            if not total_exp_ok
            else f"Projected total exposure {projected_total_pct:.2f}% within cap.",
            observed=projected_total_pct,
            threshold=self.limits.max_exposure_pct,
        )

        sym_exp_ok = projected_sym_pct <= self.limits.max_single_instrument_exposure_pct
        record(
            "MAX_INSTRUMENT_EXPOSURE_EXCEEDED",
            sym_exp_ok,
            (
                f"Projected {order.symbol} exposure {projected_sym_pct:.2f}% exceeds limit "
                f"{self.limits.max_single_instrument_exposure_pct:.2f}%."
            )
            if not sym_exp_ok
            else f"Projected {order.symbol} exposure {projected_sym_pct:.2f}% within cap.",
            observed=projected_sym_pct,
            threshold=self.limits.max_single_instrument_exposure_pct,
        )

        approved = len(rejections) == 0
        risk_status = self.compute_risk_status(account)

        approval = RiskApproval(
            client_order_id=order.client_order_id,
            approved=approved,
            approved_lots=size.lots if approved else 0.0,
            estimated_risk_usd=size.risk_usd if approved else 0.0,
            estimated_risk_pct=size.risk_pct if approved else 0.0,
            projected_exposure_pct=projected_total_pct,
            stop_loss_pips=size.stop_loss_pips,
            risk_reward_ratio=rr_ratio,
            risk_status=risk_status,
            autonomy_mode=self.state.autonomy_mode,
            environment=order.environment,
            rule_checks=checks,
            rejection_reasons=rejections,
            evaluated_at=ref_now,
        )

        if approved:
            self._seen_client_order_ids.add(order.client_order_id)
            self._last_trade_by_symbol_side[cooldown_key] = ref_now
            self._issued_approvals[approval.approval_id] = approval

        return approval
