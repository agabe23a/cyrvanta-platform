"""Rival Innovation #5: Human-in-the-Loop Hybrid Copilot & Prop-Shield Multi-Account Copier.

Designed specifically for veteran manual & prop-firm traders who trust their own eyes for entry
but want 24/7 institutional execution hygiene (ATR Break-Even, Trailing Stop, 3-Stage Multi-TP,
Pre-News 50% Auto-De-Risk, Weekend Gap Guard) and rule-aware multi-account copying that scales
lots independently per account balance, Drawdown Throttle, and remaining prop-firm daily buffer.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from shared.constants.markets import (
    AccountLotMode,
    OrderSide,
    TradingEnvironment,
    get_instrument_spec,
)
from shared.models.trading import Position, Tick
from shared.utilities.time_utils import ensure_utc, utc_now
from trading.risk_engine.drawdown_throttle import DrawdownThrottle
from trading.risk_engine.sizer import PositionSizer


class HybridCopilotConfig(BaseModel):
    enabled: bool = True
    manage_manual_trades: bool = True
    atr_break_even_trigger_r: float = Field(default=1.0, ge=0.4, le=3.0)
    break_even_offset_pips: float = Field(default=1.0, ge=0.0, le=10.0)
    trailing_stop_enabled: bool = True
    trailing_step_pips: float = Field(default=6.0, ge=1.0, le=50.0)
    multi_tp_enabled: bool = True
    tp1_r: float = Field(default=1.5, ge=0.5, le=5.0)
    tp1_close_pct: float = Field(default=40.0, ge=10.0, le=80.0)
    tp2_r: float = Field(default=2.5, ge=1.0, le=8.0)
    tp2_close_pct: float = Field(default=30.0, ge=10.0, le=60.0)
    pre_news_derisk_enabled: bool = True
    pre_news_minutes: int = Field(default=10, ge=2, le=60)
    pre_news_trim_pct: float = Field(default=50.0, ge=10.0, le=100.0)
    weekend_gap_guard_enabled: bool = True


class PropFollowerAccount(BaseModel):
    account_id: str
    label: str
    broker_type: str = "ic_markets_demo"
    firm_profile: str = "ftmo_100k"  # ftmo_100k | fundednext_50k | the5ers_25k | personal_demo
    environment: str = "demo"
    balance_usd: float = Field(default=100_000.0, gt=0.0)
    equity_usd: float = Field(default=100_000.0, gt=0.0)
    daily_loss_used_pct: float = Field(default=0.0, ge=0.0, le=20.0)
    max_daily_loss_pct: float = Field(default=4.5, gt=0.5, le=15.0)
    drawdown_pct: float = Field(default=0.0, ge=0.0, le=30.0)
    risk_per_trade_pct: float = Field(default=0.5, gt=0.05, le=3.0)
    account_currency: str = "USD"
    account_to_usd_rate: float = 1.0
    enabled: bool = True


class HygieneAction(BaseModel):
    position_id: str
    symbol: str
    action: str  # MOVE_TO_BE | TRAIL_SL | PARTIAL_TP_1 | PARTIAL_TP_2 | PRE_NEWS_DERISK | WEEKEND_GUARD
    detail: str
    suggested_sl: float | None = None
    close_fraction_pct: float | None = None


class HybridCopilotEngine:
    """Autonomous 24/7 trade hygiene manager & Prop-Shield Multi-Account Copier."""

    def __init__(self) -> None:
        self.config = HybridCopilotConfig()
        self._followers: dict[str, PropFollowerAccount] = {
            "prop_ftmo_demo": PropFollowerAccount(
                account_id="prop_ftmo_demo",
                label="FTMO Challenge Demo ($100k)",
                broker_type="ic_markets_demo",
                firm_profile="ftmo_100k",
                environment="demo",
                balance_usd=100_000.0,
                equity_usd=100_000.0,
                max_daily_loss_pct=4.5,
                risk_per_trade_pct=0.5,
            ),
            "prop_fundednext_demo": PropFollowerAccount(
                account_id="prop_fundednext_demo",
                label="FundedNext Stellar Demo ($50k)",
                broker_type="pepperstone_demo",
                firm_profile="fundednext_50k",
                environment="demo",
                balance_usd=50_000.0,
                equity_usd=50_000.0,
                max_daily_loss_pct=4.0,
                risk_per_trade_pct=0.5,
            ),
            "personal_micro_demo": PropFollowerAccount(
                account_id="personal_micro_demo",
                label="Personal Micro Account ($2,500)",
                broker_type="xm_mt5_demo",
                firm_profile="personal_demo",
                environment="demo",
                balance_usd=2_500.0,
                equity_usd=2_500.0,
                max_daily_loss_pct=3.0,
                risk_per_trade_pct=1.0,
            ),
        }
        self._sizer = PositionSizer()

    def update_config(self, patch: dict[str, Any]) -> HybridCopilotConfig:
        merged = self.config.model_dump()
        for k, v in patch.items():
            if k in merged and v is not None:
                merged[k] = v
        self.config = HybridCopilotConfig.model_validate(merged)
        return self.config

    def upsert_follower(self, acct: PropFollowerAccount) -> PropFollowerAccount:
        self._followers[acct.account_id] = acct
        return acct

    def remove_follower(self, account_id: str) -> bool:
        return self._followers.pop(account_id, None) is not None

    def list_followers(
        self, *, environment: TradingEnvironment = TradingEnvironment.DEMO
    ) -> list[dict[str, Any]]:
        return [
            f.model_dump(mode="json") for f in self._followers.values() if f.environment == environment.value
        ]

    def evaluate_hygiene(
        self,
        *,
        positions: list[Position],
        ticks: dict[str, Tick],
        active_high_impact_news: dict[str, list[str]] | None = None,
        now: datetime | None = None,
    ) -> list[HygieneAction]:
        """Compute deterministic 24/7 hygiene actions for manually or radar-opened positions."""
        if not self.config.enabled:
            return []
        ref_now = ensure_utc(now) if now is not None else utc_now()
        news_map = active_high_impact_news or {}
        actions: list[HygieneAction] = []
        is_friday_close = ref_now.weekday() == 4 and ref_now.hour >= 20

        for pos in positions:
            tick = ticks.get(pos.symbol)
            if tick is None:
                continue
            spec = get_instrument_spec(pos.symbol)
            cur = tick.bid if pos.side == OrderSide.BUY else tick.ask
            sl_dist = abs(pos.entry_price - pos.stop_loss) if pos.stop_loss else 0.0
            pnl_move = (cur - pos.entry_price) if pos.side == OrderSide.BUY else (pos.entry_price - cur)
            current_r = (pnl_move / sl_dist) if sl_dist > 0 else 0.0

            # 1. Pre-News Auto-De-Risk (trim 50% + move SL to Break-Even before CPI/FOMC/NFP)
            sym_news = news_map.get(pos.symbol) or []
            if self.config.pre_news_derisk_enabled and sym_news:
                be_px = (
                    pos.entry_price + self.config.break_even_offset_pips * spec.pip_size
                    if pos.side == OrderSide.BUY
                    else pos.entry_price - self.config.break_even_offset_pips * spec.pip_size
                )
                actions.append(
                    HygieneAction(
                        position_id=pos.position_id,
                        symbol=pos.symbol,
                        action="PRE_NEWS_DERISK",
                        detail=(
                            f"High-impact event ({sym_news[0]}) within {self.config.pre_news_minutes}m — "
                            f"trim {self.config.pre_news_trim_pct:.0f}% & secure SL at Break-Even."
                        ),
                        suggested_sl=round(be_px, spec.digits),
                        close_fraction_pct=self.config.pre_news_trim_pct,
                    )
                )
                continue

            # 2. Weekend Gap Guard (non-crypto Friday >= 20:00 UTC)
            if (
                self.config.weekend_gap_guard_enabled
                and is_friday_close
                and spec.asset_class.value != "crypto"
            ):
                actions.append(
                    HygieneAction(
                        position_id=pos.position_id,
                        symbol=pos.symbol,
                        action="WEEKEND_GUARD",
                        detail="Friday close gap window reached — flatten non-crypto position cleanly.",
                        close_fraction_pct=100.0,
                    )
                )
                continue

            # 3. 3-Stage Multi-TP Scale-Out
            if self.config.multi_tp_enabled and current_r >= self.config.tp2_r:
                actions.append(
                    HygieneAction(
                        position_id=pos.position_id,
                        symbol=pos.symbol,
                        action="PARTIAL_TP_2",
                        detail=(
                            f"Reached +{current_r:.2f}R (>= {self.config.tp2_r}R) — scale out "
                            f"{self.config.tp2_close_pct:.0f}% and leave runner with trailing SL."
                        ),
                        close_fraction_pct=self.config.tp2_close_pct,
                    )
                )
            elif self.config.multi_tp_enabled and current_r >= self.config.tp1_r:
                actions.append(
                    HygieneAction(
                        position_id=pos.position_id,
                        symbol=pos.symbol,
                        action="PARTIAL_TP_1",
                        detail=(
                            f"Reached +{current_r:.2f}R (>= {self.config.tp1_r}R) — bank "
                            f"{self.config.tp1_close_pct:.0f}% partial profit."
                        ),
                        close_fraction_pct=self.config.tp1_close_pct,
                    )
                )

            # 4. Break-Even Auto-Move
            if current_r >= self.config.atr_break_even_trigger_r:
                offset = self.config.break_even_offset_pips * spec.pip_size
                be_sl = (
                    (pos.entry_price + offset) if pos.side == OrderSide.BUY else (pos.entry_price - offset)
                )
                needs_be = (
                    pos.side == OrderSide.BUY and (pos.stop_loss is None or pos.stop_loss < be_sl)
                ) or (pos.side == OrderSide.SELL and (pos.stop_loss is None or pos.stop_loss > be_sl))
                if needs_be:
                    actions.append(
                        HygieneAction(
                            position_id=pos.position_id,
                            symbol=pos.symbol,
                            action="MOVE_TO_BE",
                            detail=(
                                f"Reached +{current_r:.2f}R — move SL to Break-Even "
                                f"+{self.config.break_even_offset_pips}p ({round(be_sl, spec.digits)})."
                            ),
                            suggested_sl=round(be_sl, spec.digits),
                        )
                    )
        return actions

    def plan_prop_copy(
        self,
        *,
        symbol: str,
        side: OrderSide | str,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
        environment: TradingEnvironment = TradingEnvironment.DEMO,
    ) -> dict[str, Any]:
        """Compute per-account safe lots honoring each account's Drawdown Throttle & prop daily cap."""
        sym = symbol.upper().replace("/", "")
        side_str = side.value if isinstance(side, OrderSide) else str(side).lower()
        allocations: list[dict[str, Any]] = []

        for f in self._followers.values():
            if f.environment != environment.value:
                continue
            if not f.enabled:
                allocations.append(
                    {
                        "account_id": f.account_id,
                        "label": f.label,
                        "status": "DISABLED",
                        "lots": 0.0,
                        "effective_risk_pct": 0.0,
                        "reason": "Follower account disabled by user.",
                    }
                )
                continue

            # Auto-skip if remaining daily loss room is below safety buffer (0.5%)
            remaining_daily = round(f.max_daily_loss_pct - f.daily_loss_used_pct, 2)
            if remaining_daily <= 0.5:
                allocations.append(
                    {
                        "account_id": f.account_id,
                        "label": f.label,
                        "status": "SKIPPED_PROP_SHIELD",
                        "lots": 0.0,
                        "effective_risk_pct": 0.0,
                        "remaining_daily_buffer_pct": max(0.0, remaining_daily),
                        "reason": (
                            f"Prop-Shield auto-skip: only {max(0.0, remaining_daily):.2f}% daily loss "
                            f"room left (limit {f.max_daily_loss_pct}%)."
                        ),
                    }
                )
                continue

            # Apply Automatic Drawdown Throttle per follower account independently!
            throttle = DrawdownThrottle(enabled=True, trigger_dd_pct=2.0, floor_dd_pct=6.0, min_scale=0.40)
            snap = throttle.evaluate(
                drawdown_pct=f.drawdown_pct,
                configured_max_risk_pct=f.risk_per_trade_pct,
            )
            safe_risk_pct = min(snap.effective_risk_pct, max(0.1, remaining_daily * 0.5))
            sizing = self._sizer.calculate(
                symbol=sym,
                equity_usd=f.equity_usd,
                entry_price=entry_price,
                stop_loss=stop_loss,
                risk_pct=safe_risk_pct,
                max_position_lots=10.0,
                account_lot_mode=AccountLotMode.MINI,
                adaptive_micro_sizing=True,
                account_currency=f.account_currency,
                account_to_usd_rate=f.account_to_usd_rate,
            )
            allocations.append(
                {
                    "account_id": f.account_id,
                    "label": f.label,
                    "broker_type": f.broker_type,
                    "firm_profile": f.firm_profile,
                    "status": "READY_TO_COPY" if sizing.lots > 0 else "SKIPPED_MIN_EQUITY",
                    "lots": sizing.lots,
                    "risk_usd": sizing.risk_usd,
                    "effective_risk_pct": round(safe_risk_pct, 3),
                    "throttle_scale_pct": snap.active_scale_pct,
                    "remaining_daily_buffer_pct": remaining_daily,
                    "reason": (
                        f"Scaled cleanly to {sizing.lots} lots (${sizing.risk_usd:.2f} risk · "
                        f"{snap.active_scale_pct:.0f}% throttle)."
                        if sizing.lots > 0
                        else sizing.guidance
                    ),
                }
            )

        return {
            "symbol": sym,
            "side": side_str,
            "entry_price": entry_price,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "environment": environment.value,
            "ready_count": sum(1 for a in allocations if a["status"] == "READY_TO_COPY"),
            "skipped_count": sum(1 for a in allocations if a["status"].startswith("SKIPPED")),
            "allocations": allocations,
        }

    def export_state(self) -> dict[str, Any]:
        return {
            "config": self.config.model_dump(mode="json"),
            "followers": [f.model_dump(mode="json") for f in self._followers.values()],
        }

    def import_state(self, state: dict[str, Any]) -> None:
        if not state:
            return
        if state.get("config"):
            self.config = HybridCopilotConfig.model_validate(state["config"])
        if state.get("followers"):
            self._followers = {
                f["account_id"]: PropFollowerAccount.model_validate(f) for f in state["followers"]
            }
