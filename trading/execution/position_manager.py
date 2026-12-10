"""Live Position Management Engine: Trailing Stops, Break-Even Auto-Move, Partial TP & SL/TP Edits."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from shared.constants.markets import OrderSide, get_instrument_spec
from shared.models.trading import Position, Tick
from shared.utilities.time_utils import utc_now


class PositionManagementConfig(BaseModel):
    trailing_stop_enabled: bool = True
    trailing_distance_pips: float = Field(default=18.0, ge=5.0, le=200.0)
    trailing_step_pips: float = Field(default=4.0, ge=1.0, le=50.0)
    break_even_enabled: bool = True
    break_even_trigger_r: float = Field(default=1.0, ge=0.5, le=5.0)
    break_even_buffer_pips: float = Field(default=2.0, ge=0.0, le=20.0)
    partial_tp_enabled: bool = False
    partial_tp_trigger_r: float = Field(default=1.2, ge=0.5, le=5.0)
    partial_tp_close_fraction: float = Field(default=0.5, ge=0.1, le=0.9)
    # Institutional Smart-Trade Upgrades (Multi-TP Ladder & Daily Equity Lock)
    multi_tp_ladder_enabled: bool = False
    tp1_r_multiple: float = Field(default=1.0, ge=0.5, le=5.0)
    tp2_r_multiple: float = Field(default=2.0, ge=1.0, le=8.0)
    tp3_r_multiple: float = Field(default=3.0, ge=1.5, le=12.0)
    daily_profit_lock_pct: float | None = Field(default=None, ge=0.5, le=20.0)
    session_killzone_only: bool = False
    # Realistic Scalper Time-Stop (automatically closes stagnant scalps after N minutes)
    max_hold_minutes: int | None = Field(default=None, ge=5, le=1440)


class PositionAdjustmentEvent(BaseModel):
    position_id: str
    symbol: str
    action: str  # "break_even" | "trailing_stop" | "partial_tp" | "manual_modify"
    old_stop_loss: float | None = None
    new_stop_loss: float | None = None
    old_take_profit: float | None = None
    new_take_profit: float | None = None
    closed_fraction: float | None = None
    details: str
    timestamp: datetime = Field(default_factory=utc_now)


class LivePositionManager:
    """Evaluates open positions against live ticks to tighten risk (never widens stops)."""

    def __init__(self, config: PositionManagementConfig | None = None) -> None:
        self.config = config or PositionManagementConfig()
        self._partial_taken: set[str] = set()
        self._initial_risk_dist: dict[str, float] = {}
        self._events: list[PositionAdjustmentEvent] = []

    def is_time_expired(self, position: Position, now: datetime | None = None) -> bool:
        """Return True when scalping max_hold_minutes time-stop has elapsed."""
        if self.config.max_hold_minutes is None:
            return False
        ref = now or utc_now()
        elapsed_min = (ref - position.opened_at).total_seconds() / 60.0
        return elapsed_min >= float(self.config.max_hold_minutes)

    def history(self) -> list[PositionAdjustmentEvent]:
        return list(reversed(self._events[-100:]))

    def modify_sl_tp(
        self,
        position: Position,
        *,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        trailing_stop: bool | None = None,
        actor: str = "trader",
    ) -> PositionAdjustmentEvent:
        spec = get_instrument_spec(position.symbol)
        old_sl, old_tp = position.stop_loss, position.take_profit

        if stop_loss is not None:
            if position.side == OrderSide.BUY and stop_loss >= position.current_price:
                raise ValueError("BUY stop loss must be strictly below current market price.")
            if position.side == OrderSide.SELL and stop_loss <= position.current_price:
                raise ValueError("SELL stop loss must be strictly above current market price.")
            position.stop_loss = round(stop_loss, spec.digits)

        if take_profit is not None:
            if position.side == OrderSide.BUY and take_profit <= position.current_price:
                raise ValueError("BUY take profit must be strictly above current market price.")
            if position.side == OrderSide.SELL and take_profit >= position.current_price:
                raise ValueError("SELL take profit must be strictly below current market price.")
            position.take_profit = round(take_profit, spec.digits)

        if trailing_stop is not None:
            position.trailing_stop = trailing_stop

        evt = PositionAdjustmentEvent(
            position_id=position.position_id,
            symbol=position.symbol,
            action="manual_modify",
            old_stop_loss=old_sl,
            new_stop_loss=position.stop_loss,
            old_take_profit=old_tp,
            new_take_profit=position.take_profit,
            details=(
                f"Modified by {actor}: SL {old_sl} -> {position.stop_loss}, "
                f"TP {old_tp} -> {position.take_profit}."
            ),
        )
        self._events.append(evt)
        return evt

    def evaluate_position(
        self,
        position: Position,
        tick: Tick,
    ) -> list[PositionAdjustmentEvent]:
        """Apply deterministic Break-Even, Trailing Stop & Partial TP rules safely."""
        if position.stop_loss is None:
            return []

        spec = get_instrument_spec(position.symbol)
        if position.position_id not in self._initial_risk_dist:
            self._initial_risk_dist[position.position_id] = max(
                spec.pip_size, abs(position.entry_price - position.stop_loss)
            )
        init_risk = self._initial_risk_dist[position.position_id]

        mark = tick.bid if position.side == OrderSide.BUY else tick.ask
        profit_dist = (
            (mark - position.entry_price) if position.side == OrderSide.BUY else (position.entry_price - mark)
        )
        r_achieved = profit_dist / init_risk if init_risk > 0 else 0.0
        triggered: list[PositionAdjustmentEvent] = []

        # 1. Break-Even Auto-Move
        if self.config.break_even_enabled and r_achieved >= self.config.break_even_trigger_r:
            buf = self.config.break_even_buffer_pips * spec.pip_size
            if position.side == OrderSide.BUY:
                be_sl = round(position.entry_price + buf, spec.digits)
                if be_sl > position.stop_loss and be_sl < mark:
                    old = position.stop_loss
                    position.stop_loss = be_sl
                    evt = PositionAdjustmentEvent(
                        position_id=position.position_id,
                        symbol=position.symbol,
                        action="break_even",
                        old_stop_loss=old,
                        new_stop_loss=be_sl,
                        details=f"Break-even triggered at +{r_achieved:.2f}R; SL moved {old} -> {be_sl}.",
                    )
                    self._events.append(evt)
                    triggered.append(evt)
            else:
                be_sl = round(position.entry_price - buf, spec.digits)
                if be_sl < position.stop_loss and be_sl > mark:
                    old = position.stop_loss
                    position.stop_loss = be_sl
                    evt = PositionAdjustmentEvent(
                        position_id=position.position_id,
                        symbol=position.symbol,
                        action="break_even",
                        old_stop_loss=old,
                        new_stop_loss=be_sl,
                        details=f"Break-even triggered at +{r_achieved:.2f}R; SL moved {old} -> {be_sl}.",
                    )
                    self._events.append(evt)
                    triggered.append(evt)

        # 2. Trailing Stop Ratchet (only tightens stop, never loosens)
        if self.config.trailing_stop_enabled and position.trailing_stop:
            trail_dist = self.config.trailing_distance_pips * spec.pip_size
            step_dist = self.config.trailing_step_pips * spec.pip_size
            if position.side == OrderSide.BUY:
                candidate_sl = round(mark - trail_dist, spec.digits)
                if candidate_sl >= position.stop_loss + step_dist and candidate_sl < mark:
                    old = position.stop_loss
                    position.stop_loss = candidate_sl
                    evt = PositionAdjustmentEvent(
                        position_id=position.position_id,
                        symbol=position.symbol,
                        action="trailing_stop",
                        old_stop_loss=old,
                        new_stop_loss=candidate_sl,
                        details=(
                            f"Trailing stop ratcheted ({self.config.trailing_distance_pips}p): "
                            f"{old} -> {candidate_sl}."
                        ),
                    )
                    self._events.append(evt)
                    triggered.append(evt)
            else:
                candidate_sl = round(mark + trail_dist, spec.digits)
                if candidate_sl <= position.stop_loss - step_dist and candidate_sl > mark:
                    old = position.stop_loss
                    position.stop_loss = candidate_sl
                    evt = PositionAdjustmentEvent(
                        position_id=position.position_id,
                        symbol=position.symbol,
                        action="trailing_stop",
                        old_stop_loss=old,
                        new_stop_loss=candidate_sl,
                        details=(
                            f"Trailing stop ratcheted ({self.config.trailing_distance_pips}p): "
                            f"{old} -> {candidate_sl}."
                        ),
                    )
                    self._events.append(evt)
                    triggered.append(evt)

        # 3. Partial Take-Profit Signal (scales out fraction cleanly once per position)
        if (
            self.config.partial_tp_enabled
            and position.position_id not in self._partial_taken
            and r_achieved >= self.config.partial_tp_trigger_r
            and position.volume_lots >= 0.0002
        ):
            self._partial_taken.add(position.position_id)
            frac = self.config.partial_tp_close_fraction
            new_vol = round(position.volume_lots * (1.0 - frac), 5)
            if new_vol > 0:
                position.volume_lots = new_vol
                evt = PositionAdjustmentEvent(
                    position_id=position.position_id,
                    symbol=position.symbol,
                    action="partial_tp",
                    closed_fraction=frac,
                    details=(
                        f"Scaled out {int(frac * 100)}% at +{r_achieved:.2f}R; "
                        f"remaining {new_vol} lots trailing."
                    ),
                )
                self._events.append(evt)
                triggered.append(evt)

        return triggered
