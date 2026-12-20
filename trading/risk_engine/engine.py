"""Independent Deterministic Risk Engine — authoritative gatekeeper before execution."""

from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timedelta
from typing import Any

from shared.constants.markets import (
    AssetClass,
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
from trading.risk_engine.drawdown_throttle import DrawdownThrottle, DrawdownThrottleSnapshot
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
        self.drawdown_throttle = DrawdownThrottle(
            enabled=self.limits.drawdown_throttle_enabled,
            trigger_dd_pct=self.limits.drawdown_throttle_trigger_pct,
            min_scale=self.limits.drawdown_throttle_min_scale_pct / 100.0,
        )
        # Environment-isolated loss streak trackers (Demo state NEVER contaminates Live state)
        self._consecutive_losses_by_env: dict[str, int] = {
            TradingEnvironment.DEMO.value: 0,
            TradingEnvironment.LIVE.value: 0,
        }
        self._loss_pause_until_by_env: dict[str, datetime | None] = {
            TradingEnvironment.DEMO.value: None,
            TradingEnvironment.LIVE.value: None,
        }
        self._max_tracked_orders: int = 10_000
        self._seen_client_order_ids: OrderedDict[str, None] = OrderedDict()
        self._last_trade_by_symbol_side: dict[tuple[str, str, str], datetime] = {}
        self._issued_approvals: OrderedDict[str, RiskApproval] = OrderedDict()

    def hydrate_seen_order_ids(self, client_order_ids: list[str]) -> None:
        """Restore persisted client_order_ids from DB on startup so duplicate prevention survives restarts."""
        for cid in client_order_ids[-self._max_tracked_orders :]:
            if cid:
                self._seen_client_order_ids[cid] = None
                self._seen_client_order_ids.move_to_end(cid)
        while len(self._seen_client_order_ids) > self._max_tracked_orders:
            self._seen_client_order_ids.popitem(last=False)

    def _remember_order_and_approval(
        self,
        client_order_id: str,
        cooldown_key: tuple[str, str, str],
        evaluated_at: datetime,
        approval: RiskApproval,
    ) -> None:
        self._seen_client_order_ids[client_order_id] = None
        self._seen_client_order_ids.move_to_end(client_order_id)
        while len(self._seen_client_order_ids) > self._max_tracked_orders:
            self._seen_client_order_ids.popitem(last=False)

        self._last_trade_by_symbol_side[cooldown_key] = evaluated_at

        self._issued_approvals[approval.approval_id] = approval
        self._issued_approvals.move_to_end(approval.approval_id)
        while len(self._issued_approvals) > self._max_tracked_orders:
            self._issued_approvals.popitem(last=False)

    def record_trade_outcome(
        self,
        *,
        is_win: bool,
        current_drawdown_pct: float = 0.0,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
        now: datetime | None = None,
    ) -> dict[str, object]:
        """Update environment-isolated loss-streak counter & advance drawdown throttle recovery on wins."""
        ref_now = ensure_utc(now) if now is not None else utc_now()
        env_key = environment.value
        if is_win:
            self._consecutive_losses_by_env[env_key] = 0
            self._loss_pause_until_by_env[env_key] = None
            throttle = self.drawdown_throttle.record_winning_recovery(
                current_drawdown_pct,
                self.limits.max_per_trade_pct,
                environment=env_key,
            )
        else:
            streak = self._consecutive_losses_by_env.get(env_key, 0) + 1
            self._consecutive_losses_by_env[env_key] = streak
            if streak >= self.limits.max_consecutive_losses and self.limits.loss_streak_pause_minutes > 0:
                self._loss_pause_until_by_env[env_key] = ref_now + timedelta(
                    minutes=self.limits.loss_streak_pause_minutes
                )
            throttle = self.drawdown_throttle.evaluate(
                drawdown_pct=current_drawdown_pct,
                configured_max_risk_pct=self.limits.max_per_trade_pct,
                environment=env_key,
            )
        paused_dt = self._loss_pause_until_by_env.get(env_key)
        return {
            "environment": env_key,
            "consecutive_losses": self._consecutive_losses_by_env[env_key],
            "paused_until": paused_dt.isoformat() if paused_dt is not None else None,
            "throttle": throttle.model_dump(mode="json"),
        }

    def clear_loss_streak_pause(
        self,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
    ) -> None:
        self._consecutive_losses_by_env[environment.value] = 0
        self._loss_pause_until_by_env[environment.value] = None

    def get_guardrail_telemetry(
        self,
        account: AccountSnapshot,
        *,
        now: datetime | None = None,
    ) -> dict[str, object]:
        """Return live Drawdown Throttle + Loss-Streak status strictly for `account.environment`."""
        ref_now = ensure_utc(now) if now is not None else utc_now()
        env_key = account.environment.value
        self.drawdown_throttle.enabled = self.limits.drawdown_throttle_enabled
        self.drawdown_throttle.trigger_dd_pct = self.limits.drawdown_throttle_trigger_pct
        self.drawdown_throttle.min_scale = self.limits.drawdown_throttle_min_scale_pct / 100.0
        snap: DrawdownThrottleSnapshot = self.drawdown_throttle.evaluate(
            drawdown_pct=account.drawdown_pct,
            configured_max_risk_pct=self.limits.max_per_trade_pct,
            environment=env_key,
        )
        pause_until = self._loss_pause_until_by_env.get(env_key)
        pause_active = bool(pause_until is not None and ref_now < pause_until)
        return {
            "environment": env_key,
            "drawdown_throttle": snap.model_dump(mode="json"),
            "consecutive_losses": self._consecutive_losses_by_env.get(env_key, 0),
            "max_consecutive_losses": self.limits.max_consecutive_losses,
            "loss_streak_pause_active": pause_active,
            "loss_streak_pause_until": pause_until.isoformat() if pause_active and pause_until else None,
            "max_total_open_risk_pct": self.limits.max_total_open_risk_pct,
            "max_currency_concentration_pct": self.limits.max_currency_concentration_pct,
            "account_currency": self.limits.account_currency,
        }

    def verify_approval(self, approval: RiskApproval) -> bool:
        """Verify that a RiskApproval was legitimately issued by this RiskEngine instance."""
        stored = self._issued_approvals.get(approval.approval_id)
        return (
            stored is not None
            and stored.approved
            and stored.client_order_id == approval.client_order_id
            and stored.approved_lots == approval.approved_lots
        )

    def engage_emergency_stop(
        self,
        reason: str,
        actor: str,
        *,
        scope: str = "workspace",
        scope_target: str | None = None,
    ) -> KillSwitchState:
        if scope == "symbol" and scope_target:
            self.state.halted_symbols.add(scope_target.upper().replace("/", ""))
        elif scope == "strategy" and scope_target:
            self.state.halted_strategies.add(scope_target.strip())
        elif scope == "desk" and scope_target:
            self.state.halted_desks.add(scope_target.strip())
        else:
            self.state.emergency_stop_active = True
            self.state.emergency_stop_reason = reason
            self.state.emergency_stop_triggered_at = utc_now()
            self.state.emergency_stop_triggered_by = actor
            self.state.new_trades_disabled = True
        logger.warning(
            "Emergency Stop ENGAGED",
            extra={"reason": reason, "actor": actor, "scope": scope, "scope_target": scope_target},
        )
        return self.state

    def reset_emergency_stop(
        self,
        actor: str,
        *,
        reenable_new_trades: bool = False,
        clear_scoped_halts: bool = True,
    ) -> KillSwitchState:
        self.state.emergency_stop_active = False
        self.state.emergency_stop_reason = None
        self.state.new_trades_disabled = not reenable_new_trades
        if clear_scoped_halts:
            self.state.halted_symbols.clear()
            self.state.halted_strategies.clear()
            self.state.halted_desks.clear()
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
        active_blackout_events: list[str] | None = None,
        symbol_correlations: dict[str, float] | None = None,
        strategy_exposure_usd: float = 0.0,
        current_open_risk_pct: float = 0.0,
        account_to_usd_rate: float = 1.0,
        symbol_terms: dict[str, Any] | None = None,
        session_risk_multiplier: float = 1.0,
        custom_guardrail_blocks: list[str] | None = None,
        volatility_atr_ratio: float | None = None,
        portfolio_risk_multiplier: float = 1.0,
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

        # 1. Emergency Stop & Scoped Halts (symbol / strategy / desk)
        record(
            "EMERGENCY_STOP_ACTIVE",
            not self.state.emergency_stop_active,
            "Emergency Stop is active; all new trading is halted."
            if self.state.emergency_stop_active
            else "Emergency Stop inactive.",
            observed=self.state.emergency_stop_active,
            threshold=False,
        )
        desk_tag = str(order.metadata.get("desk_id", "")).strip()
        scoped_halt_reasons: list[str] = []
        if order.symbol in self.state.halted_symbols:
            scoped_halt_reasons.append(f"symbol:{order.symbol}")
        if order.strategy_id in self.state.halted_strategies:
            scoped_halt_reasons.append(f"strategy:{order.strategy_id}")
        if desk_tag and desk_tag in self.state.halted_desks:
            scoped_halt_reasons.append(f"desk:{desk_tag}")
        if scoped_halt_reasons:
            record(
                "SCOPED_HALT_ACTIVE",
                False,
                f"Scoped trading halt active for {', '.join(scoped_halt_reasons)}.",
                observed=scoped_halt_reasons,
                threshold=[],
            )

        # 1B. Central Custom Risk Guardrails (cannot be bypassed by any route/worker)
        if custom_guardrail_blocks:
            record(
                "CUSTOM_GUARDRAIL_VIOLATION",
                False,
                " | ".join(custom_guardrail_blocks),
                observed=custom_guardrail_blocks,
                threshold=[],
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

        # 6. Spread check (always honors tighter user/scalper caps below 3.0p; allows wider natural
        # spreads on exotics/commodities/indices/crypto when user leaves default >= 3.0p)
        spec = get_instrument_spec(order.symbol)
        if self.limits.max_spread_pips < 3.0 or order.symbol == "EURUSD":
            spread_limit = min(self.limits.max_spread_pips, spec.default_max_spread_pips)
        else:
            spread_limit = (
                spec.default_max_spread_pips
                if spec.default_max_spread_pips > self.limits.max_spread_pips
                else min(self.limits.max_spread_pips, spec.default_max_spread_pips)
            )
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

        # 7B. Microstructure guard: spread-to-SL ratio & optional daily rollover liquidity gate
        if sl_valid and order.stop_loss is not None:
            sl_pips_for_ratio = abs(order.requested_price - order.stop_loss) / spec.pip_size
            spread_sl_ratio = (
                round(latest_tick.spread_pips / sl_pips_for_ratio, 3) if sl_pips_for_ratio > 0 else 1.0
            )
            ratio_ok = spread_sl_ratio <= self.limits.max_spread_to_sl_ratio
            record(
                "SPREAD_TO_SL_RATIO",
                ratio_ok,
                f"Spread consumes {spread_sl_ratio:.2f}x of SL "
                f"({latest_tick.spread_pips:.2f}p / {sl_pips_for_ratio:.1f}p), "
                f"exceeding max {self.limits.max_spread_to_sl_ratio:.2f}x."
                if not ratio_ok
                else f"Spread-to-SL ratio {spread_sl_ratio:.2f}x within safe threshold.",
                observed=spread_sl_ratio,
                threshold=self.limits.max_spread_to_sl_ratio,
            )

        ref_utc = ensure_utc(ref_now)
        minute_of_day = ref_utc.hour * 60 + ref_utc.minute
        in_rollover = (21 * 60 + 50) <= minute_of_day <= (22 * 60 + 15)
        is_24_7_crypto = spec.asset_class == AssetClass.DIGITAL_ASSETS
        rollover_ok = (not self.limits.rollover_guard_enabled) or is_24_7_crypto or (not in_rollover)
        record(
            "ROLLOVER_LIQUIDITY_GUARD",
            rollover_ok,
            "Order blocked during 21:50-22:15 UTC daily rollover liquidity trough."
            if not rollover_ok
            else "Outside restricted daily rollover window.",
            observed=f"{ref_utc.hour:02d}:{ref_utc.minute:02d} UTC",
            threshold="21:50-22:15 UTC",
        )

        # 7C. Market-hours / weekend closure gate (24/7 digital assets exempt)
        if self.limits.market_hours_guard_enabled and not is_24_7_crypto:
            wd = ref_utc.weekday()  # Mon=0 .. Sun=6
            market_closed = (
                (wd == 4 and minute_of_day >= 22 * 60)  # Friday >= 22:00 UTC
                or wd == 5  # Saturday
                or (wd == 6 and minute_of_day < 22 * 60)  # Sunday < 22:00 UTC
            )
            record(
                "MARKET_HOURS_CLOSED",
                not market_closed,
                f"Market closed for {order.symbol} ({spec.asset_class.value}) during weekend closure."
                if market_closed
                else "Within active market trading hours.",
                observed=f"weekday={wd} {ref_utc.hour:02d}:{ref_utc.minute:02d} UTC",
                threshold="Sun 22:00 - Fri 22:00 UTC",
            )

        session_mult = max(0.0, min(1.0, float(session_risk_multiplier)))
        session_ok = session_mult > 0.0
        if session_mult < 1.0 or not session_ok:
            record(
                "SESSION_LIQUIDITY_GUARD",
                session_ok,
                "Blocked by active Session & Liquidity Shield window."
                if not session_ok
                else f"Session & Liquidity Shield active ({session_mult:.2f}x size scaling).",
                observed=session_mult,
                threshold=1.0,
            )

        is_scalp_burst_leg = bool(
            order.metadata.get("scalp_burst_id") and order.metadata.get("scalp_burst_grade") == "A+"
        )
        burst_leg_index = int(order.metadata.get("scalp_burst_leg_index", 1))
        min_rr_req = 0.55 if is_scalp_burst_leg else self.limits.min_risk_reward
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
                rr_valid = tp_dir_ok and rr_ratio >= min_rr_req
                rr_msg = (
                    f"Reward:Risk {rr_ratio:.2f} below minimum {min_rr_req:.2f}."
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
            threshold=min_rr_req,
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

        cooldown_key = (order.environment.value, order.symbol, order.side.value)
        last_ts = self._last_trade_by_symbol_side.get(cooldown_key)
        cooldown_ok = True
        elapsed_cd = None
        if (
            last_ts is not None
            and self.limits.duplicate_cooldown_seconds > 0
            and not (is_scalp_burst_leg and burst_leg_index > 1)
        ):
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

        # 9. Daily & Weekly loss limit checks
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

        weekly_loss_pct = account.weekly_loss_pct
        weekly_ok = weekly_loss_pct < self.limits.max_weekly_loss_pct
        record(
            "WEEKLY_LOSS_LIMIT_BREACHED",
            weekly_ok,
            (
                f"Weekly loss {weekly_loss_pct:.2f}% reached/exceeded limit "
                f"{self.limits.max_weekly_loss_pct:.2f}%."
            )
            if not weekly_ok
            else f"Weekly loss {weekly_loss_pct:.2f}% within limit.",
            observed=round(weekly_loss_pct, 2),
            threshold=self.limits.max_weekly_loss_pct,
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

        # 11. Max concurrent open positions (A+ Scalp Burst legs share 1 logical risk unit slot)
        burst_existing_legs = int(order.metadata.get("scalp_burst_existing_legs", 0))
        effective_open_slots = (
            max(0, account.open_positions_count - burst_existing_legs)
            if is_scalp_burst_leg
            else account.open_positions_count
        )
        pos_ok = effective_open_slots < self.limits.max_open_positions
        record(
            "MAX_OPEN_POSITIONS_REACHED",
            pos_ok,
            f"Open risk slots ({effective_open_slots}) at limit ({self.limits.max_open_positions})."
            if not pos_ok
            else f"Open positions ({account.open_positions_count}) below limit.",
            observed=effective_open_slots,
            threshold=self.limits.max_open_positions,
        )

        # 11B. Environment-Isolated Loss-Streak Pause Check
        env_key = order.environment.value
        pause_until = self._loss_pause_until_by_env.get(env_key)
        loss_streak_ok = pause_until is None or ref_now >= pause_until
        if pause_until is not None and ref_now >= pause_until:
            self._loss_pause_until_by_env[env_key] = None
            self._consecutive_losses_by_env[env_key] = 0
        record(
            "LOSS_STREAK_PAUSE",
            loss_streak_ok,
            (
                f"Loss-streak pause active ({self._consecutive_losses_by_env.get(env_key, 0)} "
                f"consecutive losses in {env_key.upper()}) until {pause_until.isoformat()}."
            )
            if not loss_streak_ok and pause_until is not None
            else "No loss-streak pause active.",
            observed=self._consecutive_losses_by_env.get(env_key, 0),
            threshold=self.limits.max_consecutive_losses,
        )

        # 12. Automatic Drawdown Throttle + Volatility Scaling + Portfolio Risk Budget (never scales > 1.0x)
        self.drawdown_throttle.enabled = self.limits.drawdown_throttle_enabled
        self.drawdown_throttle.trigger_dd_pct = self.limits.drawdown_throttle_trigger_pct
        self.drawdown_throttle.min_scale = self.limits.drawdown_throttle_min_scale_pct / 100.0
        throttle_snap = self.drawdown_throttle.evaluate(
            drawdown_pct=account.drawdown_pct,
            configured_max_risk_pct=self.limits.max_per_trade_pct,
            environment=env_key,
        )
        vol_scale = 1.0
        if (
            self.limits.volatility_scaling_enabled
            and volatility_atr_ratio is not None
            and volatility_atr_ratio > self.limits.volatility_target_atr_ratio
        ):
            vol_scale = max(
                0.35,
                min(1.0, self.limits.volatility_target_atr_ratio / volatility_atr_ratio),
            )
            record(
                "VOLATILITY_RISK_SCALING",
                True,
                f"Elevated volatility (ATR ratio {volatility_atr_ratio:.2f}x) "
                f"scaled risk to {vol_scale:.2f}x.",
                observed=round(volatility_atr_ratio, 2),
                threshold=self.limits.volatility_target_atr_ratio,
            )

        port_mult = max(0.0, min(1.0, float(portfolio_risk_multiplier)))
        if port_mult <= 0.0:
            record(
                "PORTFOLIO_RISK_BUDGET_EXHAUSTED",
                False,
                "Portfolio allocation engine exhausted risk budget for this strategy/instrument.",
                observed=port_mult,
                threshold=0.01,
            )
        elif port_mult < 1.0:
            record(
                "PORTFOLIO_RISK_BUDGET_SCALING",
                True,
                f"Portfolio allocation engine scaled risk budget to {port_mult:.2f}x.",
                observed=port_mult,
                threshold=1.0,
            )

        effective_per_trade_risk_pct = round(
            throttle_snap.effective_risk_pct
            * max(0.0, min(1.0, float(session_risk_multiplier)))
            * vol_scale
            * port_mult,
            4,
        )
        record(
            "DRAWDOWN_THROTTLE",
            True,
            throttle_snap.explanation,
            observed=throttle_snap.active_scale_pct,
            threshold=100.0,
        )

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
            # Remaining headroom across total exposure, single-instrument, and currency legs
            cur_ccy_exp: dict[str, float] = {}
            for o_sym, o_usd in account.exposure_by_symbol_usd.items():
                try:
                    ospec = get_instrument_spec(o_sym)
                    cur_ccy_exp[ospec.base_currency] = cur_ccy_exp.get(ospec.base_currency, 0.0) + o_usd
                    cur_ccy_exp[ospec.quote_currency] = cur_ccy_exp.get(ospec.quote_currency, 0.0) + o_usd
                except KeyError:
                    continue
            ccy_cap_usd = account.equity_usd * (self.limits.max_currency_concentration_pct / 100.0)
            rem_ccy_exp = max(
                0.0,
                ccy_cap_usd
                - max(
                    cur_ccy_exp.get(spec.base_currency, 0.0),
                    cur_ccy_exp.get(spec.quote_currency, 0.0),
                ),
            )
            rem_strat_exp = max(
                0.0,
                (account.equity_usd * (self.limits.max_strategy_exposure_pct / 100.0))
                - strategy_exposure_usd,
            )
            max_add_exp = min(rem_total_exp, rem_sym_exp, rem_ccy_exp, rem_strat_exp)

            size = self.sizer.calculate(
                symbol=order.symbol,
                equity_usd=account.equity_usd,
                entry_price=order.requested_price,
                stop_loss=order.stop_loss,
                risk_pct=effective_per_trade_risk_pct,
                max_position_lots=self.limits.max_position_lots,
                leverage=self.limits.leverage,
                requested_lots=order.requested_lots,
                max_additional_exposure_usd=max_add_exp if order.requested_lots is None else None,
                account_lot_mode=self.limits.account_lot_mode,
                adaptive_micro_sizing=self.limits.adaptive_micro_sizing,
                account_currency=self.limits.account_currency,
                account_to_usd_rate=account_to_usd_rate,
            )
            # Also reject if user explicitly demanded lots that would violate throttled per-trade risk limit
            if order.requested_lots is not None:
                fx_rate = float(account_to_usd_rate) if account_to_usd_rate > 0 else 1.0
                eff_equity_usd = (
                    account.equity_usd
                    if self.limits.account_currency.upper() == "USD"
                    else (account.equity_usd * fx_rate)
                )
                sl_pips = abs(order.requested_price - order.stop_loss) / spec.pip_size
                req_risk_usd = (
                    order.requested_lots * sl_pips * spec.pip_value_per_standard_lot(order.requested_price)
                )
                req_risk_pct = (
                    (req_risk_usd / eff_equity_usd) * 100.0 if eff_equity_usd > 0 else 100.0
                )
                req_within_risk = (
                    req_risk_pct <= effective_per_trade_risk_pct + 1e-6
                    and order.requested_lots <= self.limits.max_position_lots
                )
                record(
                    "EXCESSIVE_POSITION_SIZE",
                    req_within_risk,
                    f"Requested {order.requested_lots} lots risks {req_risk_pct:.2f}% "
                    f"(limit {effective_per_trade_risk_pct:.2f}%, max {self.limits.max_position_lots} lots)."
                    if not req_within_risk
                    else f"Requested {order.requested_lots} lots within risk bounds ({req_risk_pct:.2f}%).",
                    observed=round(req_risk_pct, 2),
                    threshold=effective_per_trade_risk_pct,
                )
        else:
            from trading.risk_engine.sizer import PositionSizeResult

            size = PositionSizeResult(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, self.limits.account_lot_mode)

        # 12B. Total Open Risk Cap across concurrent stop-loss distances
        projected_open_risk_pct = round(max(0.0, float(current_open_risk_pct)) + size.risk_pct, 3)
        open_risk_ok = projected_open_risk_pct <= self.limits.max_total_open_risk_pct + 1e-6
        record(
            "MAX_TOTAL_OPEN_RISK_EXCEEDED",
            open_risk_ok,
            (
                f"Projected total open SL risk {projected_open_risk_pct:.2f}% exceeds cap "
                f"{self.limits.max_total_open_risk_pct:.2f}%."
            )
            if not open_risk_ok
            else f"Total open SL risk {projected_open_risk_pct:.2f}% within cap.",
            observed=projected_open_risk_pct,
            threshold=self.limits.max_total_open_risk_pct,
        )

        effective_min_lot = min(spec.min_lot, size.effective_lot_mode.min_standard_lot_equivalent)
        size_ok = size.lots >= effective_min_lot
        record(
            "POSITION_SIZE_TOO_SMALL",
            size_ok,
            size.guidance or f"Computed safe lot size {size.lots} is below minimum {effective_min_lot}."
            if not size_ok
            else (
                f"Approved {size.lots} lots ({size.units:.0f} units, {size.effective_lot_mode.value} mode; "
                f"risk ${size.risk_usd:.2f} / {size.risk_pct:.2f}%)."
            ),
            observed=size.lots,
            threshold=effective_min_lot,
        )

        # 12C. Broker Margin Sufficiency Check (accounts for symbol leverage & free margin buffer)
        if size.lots > 0 and account.equity_usd > 0:
            terms = symbol_terms or {}
            eff_margin_rate = float(terms.get("margin_rate") or (1.0 / max(1.0, self.limits.leverage)))
            contract_mult = float(terms.get("contract_size") or spec.contract_size)
            notional_usd = (
                size.lots * contract_mult * order.requested_price
                if spec.quote_currency == "USD"
                else (
                    size.lots * contract_mult
                    if spec.base_currency == "USD"
                    else size.lots * spec.notional_usd_per_standard_lot(order.requested_price)
                )
            )
            req_margin_usd = round(notional_usd * eff_margin_rate, 2)
            eff_free_margin = (
                account.free_margin_usd
                if (account.free_margin_usd > 0.0 or account.margin_used_usd > 0.0)
                else max(0.0, account.equity_usd - account.total_exposure_usd)
            )
            max_usable_margin = round(max(0.0, eff_free_margin) * 0.92, 2)
            margin_ok = (not self.limits.enforce_margin_sufficiency) or (req_margin_usd <= max_usable_margin)
            record(
                "MARGIN_SUFFICIENCY_CHECK",
                margin_ok,
                f"Required margin ${req_margin_usd:.2f} exceeds 92% of free margin (${eff_free_margin:.2f})."
                if not margin_ok
                else f"Margin check passed (req ${req_margin_usd:.2f} <= buffer ${max_usable_margin:.2f}).",
                observed=req_margin_usd,
                threshold=max_usable_margin,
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

        # 14. Currency Concentration Risk (decompose FX pairs into base & quote currency legs)
        currency_exp: dict[str, float] = {}
        for open_sym, open_usd in account.exposure_by_symbol_usd.items():
            try:
                ospec = get_instrument_spec(open_sym)
                currency_exp[ospec.base_currency] = currency_exp.get(ospec.base_currency, 0.0) + open_usd
                currency_exp[ospec.quote_currency] = currency_exp.get(ospec.quote_currency, 0.0) + open_usd
            except KeyError:
                continue
        proj_base_usd = currency_exp.get(spec.base_currency, 0.0) + size.notional_exposure_usd
        proj_quote_usd = currency_exp.get(spec.quote_currency, 0.0) + size.notional_exposure_usd
        max_ccy_pct = (
            round((max(proj_base_usd, proj_quote_usd) / account.equity_usd) * 100.0, 2)
            if account.equity_usd > 0
            else 100.0
        )
        ccy_ok = max_ccy_pct <= self.limits.max_currency_concentration_pct
        record(
            "MAX_CURRENCY_CONCENTRATION_EXCEEDED",
            ccy_ok,
            (
                f"Projected currency concentration ({spec.base_currency}/{spec.quote_currency}) "
                f"{max_ccy_pct:.2f}% exceeds limit {self.limits.max_currency_concentration_pct:.2f}%."
            )
            if not ccy_ok
            else f"Currency concentration {max_ccy_pct:.2f}% within cap.",
            observed=max_ccy_pct,
            threshold=self.limits.max_currency_concentration_pct,
        )

        # 15. Strategy-Specific Exposure Cap
        proj_strat_pct = (
            round(((strategy_exposure_usd + size.notional_exposure_usd) / account.equity_usd) * 100.0, 2)
            if account.equity_usd > 0
            else 100.0
        )
        strat_exp_ok = proj_strat_pct <= self.limits.max_strategy_exposure_pct
        record(
            "MAX_STRATEGY_EXPOSURE_EXCEEDED",
            strat_exp_ok,
            (
                f"Projected exposure for strategy '{order.strategy_id}' ({proj_strat_pct:.2f}%) "
                f"exceeds limit {self.limits.max_strategy_exposure_pct:.2f}%."
            )
            if not strat_exp_ok
            else f"Strategy exposure {proj_strat_pct:.2f}% within cap.",
            observed=proj_strat_pct,
            threshold=self.limits.max_strategy_exposure_pct,
        )

        # 16. Correlation Risk Check against currently open positions
        corr_conflict: list[str] = []
        if symbol_correlations:
            for open_sym, open_usd in account.exposure_by_symbol_usd.items():
                if open_usd <= 0 or open_sym == order.symbol:
                    continue
                corr_val = symbol_correlations.get(open_sym, 0.0)
                if abs(corr_val) >= self.limits.max_correlation_threshold:
                    corr_conflict.append(f"{open_sym} (r={corr_val:+.2f})")
        corr_ok = len(corr_conflict) == 0
        record(
            "CORRELATED_EXPOSURE_EXCEEDED",
            corr_ok,
            (
                f"High correlation conflict with open position(s): {', '.join(corr_conflict)} "
                f"(threshold {self.limits.max_correlation_threshold:.2f})."
            )
            if not corr_ok
            else "Correlation exposure check passed.",
            observed=corr_conflict,
            threshold=self.limits.max_correlation_threshold,
        )

        # 17. Economic Calendar Pre/Post-Event Blackout Window
        blackout_events = active_blackout_events or []
        blackout_ok = (not self.limits.economic_blackout_enabled) or len(blackout_events) == 0
        record(
            "ECONOMIC_EVENT_BLACKOUT",
            blackout_ok,
            (f"Trading restricted during high-impact economic event blackout: {', '.join(blackout_events)}.")
            if not blackout_ok
            else "No active economic blackout window.",
            observed=blackout_events,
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
            self._remember_order_and_approval(order.client_order_id, cooldown_key, ref_now, approval)

        return approval
