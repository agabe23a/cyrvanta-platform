"""Automatic Drawdown Throttle: Scales per-trade risk smoothly from 100% down to 40% past 2% DD.

- Drawdown <= 2.0%: 100% of configured risk limit (multiplier = 1.00).
- Drawdown > 2.0%: Linearly steps down from 1.00 at 2.0% DD to 0.40 (40%) at >= 6.0% DD.
- Recovery Hysteresis: When drawdown recovers, multiplier restores gradually (+15% per recovery step)
  and NEVER exceeds 1.00 (100% of configured risk limit).
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class DrawdownThrottleSnapshot(BaseModel):
    enabled: bool = True
    current_drawdown_pct: float = 0.0
    trigger_drawdown_pct: float = 2.0
    floor_drawdown_pct: float = 6.0
    min_scale_pct: float = 40.0
    raw_target_scale_pct: float = 100.0
    active_scale_pct: float = Field(default=100.0, ge=40.0, le=100.0)
    effective_risk_pct: float = 1.0
    configured_max_risk_pct: float = 1.0
    status: str = "FULL_RISK"  # "FULL_RISK" | "THROTTLED" | "RECOVERING" | "FLOOR_40PCT"
    explanation: str = ""


class DrawdownThrottle:
    """Deterministic drawdown risk-scaling governor with gradual recovery hysteresis."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        trigger_dd_pct: float = 2.0,
        floor_dd_pct: float = 6.0,
        min_scale: float = 0.40,
        recovery_step: float = 0.15,
    ) -> None:
        self.enabled = enabled
        self.trigger_dd_pct = float(trigger_dd_pct)
        self.floor_dd_pct = max(self.trigger_dd_pct + 0.5, float(floor_dd_pct))
        self.min_scale = max(0.10, min(1.0, float(min_scale)))
        self.recovery_step = max(0.05, min(0.50, float(recovery_step)))
        # Track active scale strictly per environment ("demo" vs "live") so Demo never affects Live
        self._active_scale_by_env: dict[str, float] = {"demo": 1.0, "live": 1.0}
        self._active_scale: float = 1.0

    def compute_target_scale(self, drawdown_pct: float) -> float:
        """Pure deterministic curve: 1.00 for DD <= 2%, linear to 0.40 at >= 6% DD, never > 1.00."""
        dd = max(0.0, float(drawdown_pct))
        if not self.enabled or dd <= self.trigger_dd_pct:
            return 1.0
        if dd >= self.floor_dd_pct:
            return self.min_scale
        span = self.floor_dd_pct - self.trigger_dd_pct
        ratio = (dd - self.trigger_dd_pct) / span
        scaled = 1.0 - ratio * (1.0 - self.min_scale)
        return round(max(self.min_scale, min(1.0, scaled)), 4)

    def evaluate(
        self,
        *,
        drawdown_pct: float,
        configured_max_risk_pct: float,
        advance_recovery: bool = False,
        environment: str = "demo",
    ) -> DrawdownThrottleSnapshot:
        """Compute current active throttle multiplier & effective per-trade risk %.

        When drawdown worsens, the throttle tightens IMMEDIATELY.
        When drawdown improves, the throttle recovers gradually (+15% per recovery step)
        whenever `advance_recovery=True` (e.g., after a winning trade or equity rebound),
        never exceeding 100% of `configured_max_risk_pct`.
        """
        env_key = environment.lower() if environment else "demo"
        cur_scale = self._active_scale_by_env.get(env_key, 1.0)
        dd = max(0.0, round(float(drawdown_pct), 2))
        target = self.compute_target_scale(dd)

        if not self.enabled:
            cur_scale = 1.0
        elif target < cur_scale:
            # Immediate defensive step-down when drawdown increases
            cur_scale = target
        elif target > cur_scale and advance_recovery:
            # Gradual recovery step-up, capped strictly at target (and <= 1.0)
            cur_scale = round(min(1.0, target, cur_scale + self.recovery_step), 4)
        elif dd == 0.0 and cur_scale < 1.0 and advance_recovery:
            cur_scale = round(min(1.0, cur_scale + self.recovery_step), 4)

        self._active_scale_by_env[env_key] = cur_scale
        self._active_scale = cur_scale
        active = min(1.0, max(self.min_scale, cur_scale)) if self.enabled else 1.0
        eff_risk = round(min(configured_max_risk_pct, configured_max_risk_pct * active), 4)

        if active < 0.999 and target > active + 1e-4:
            status = "RECOVERING"
            explanation = (
                f"Drawdown improving ({dd:.2f}%) — risk restoring gradually at "
                f"{active * 100:.0f}% ({eff_risk:.2f}% per trade) until sustained recovery."
            )
        elif active <= self.min_scale + 1e-4:
            status = "FLOOR_40PCT"
            explanation = (
                f"Drawdown {dd:.2f}% reached throttle floor — per-trade risk locked at "
                f"{active * 100:.0f}% ({eff_risk:.2f}% vs {configured_max_risk_pct:.2f}% base)."
            )
        elif active < 0.999:
            status = "THROTTLED"
            explanation = (
                f"Drawdown {dd:.2f}% > {self.trigger_dd_pct:.1f}% trigger — risk automatically "
                f"throttled to {active * 100:.0f}% ({eff_risk:.2f}% vs {configured_max_risk_pct:.2f}%)."
            )
        else:
            status = "FULL_RISK"
            explanation = (
                f"Drawdown {dd:.2f}% <= {self.trigger_dd_pct:.1f}% — full configured risk permitted "
                f"(100% = {eff_risk:.2f}% per trade)."
            )

        return DrawdownThrottleSnapshot(
            enabled=self.enabled,
            current_drawdown_pct=dd,
            trigger_drawdown_pct=self.trigger_dd_pct,
            floor_drawdown_pct=self.floor_dd_pct,
            min_scale_pct=round(self.min_scale * 100.0, 1),
            raw_target_scale_pct=round(target * 100.0, 1),
            active_scale_pct=round(active * 100.0, 1),
            effective_risk_pct=eff_risk,
            configured_max_risk_pct=configured_max_risk_pct,
            status=status,
            explanation=explanation,
        )

    def record_winning_recovery(
        self,
        current_drawdown_pct: float,
        configured_max_risk_pct: float,
        *,
        environment: str = "demo",
    ) -> DrawdownThrottleSnapshot:
        """Advance gradual recovery step after a realized winning trade."""
        return self.evaluate(
            drawdown_pct=current_drawdown_pct,
            configured_max_risk_pct=configured_max_risk_pct,
            advance_recovery=True,
            environment=environment,
        )

    def reset(self, environment: str | None = None) -> None:
        if environment is None:
            self._active_scale_by_env = {"demo": 1.0, "live": 1.0}
            self._active_scale = 1.0
        else:
            self._active_scale_by_env[environment.lower()] = 1.0
