"""One-Click Institutional Prop-Firm Compliance Shield.

Instantly applies & enforces real-time prop-firm challenge rules (FTMO, FundedNext, The5ers,
Institutional Conservative, or Standard Personal) directly onto the workspace's deterministic
RiskEngine, Radar strict A+ filter, and pre-news blackout windows.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from shared.models.trading import AccountSnapshot, ClosedTrade, Position
from trading.risk_engine.limits import RiskLimits


class PropFirmProfile(BaseModel):
    profile_id: str
    name: str
    description: str
    max_per_trade_pct: float
    max_daily_loss_pct: float
    max_drawdown_pct: float
    max_open_positions: int
    min_risk_reward: float
    pre_news_blackout_minutes: int
    post_news_blackout_minutes: int
    weekend_auto_flatten: bool
    require_a_plus_confirmed_only: bool
    daily_profit_lock_pct: float | None = None


PROP_FIRM_PROFILES: dict[str, PropFirmProfile] = {
    "ftmo_challenge": PropFirmProfile(
        profile_id="ftmo_challenge",
        name="FTMO Institutional Shield (5% Daily / 10% Max DD)",
        description=(
            "Locks internal daily halt at 4.0% (1% safety buffer below FTMO 5% daily breach), "
            "8.5% max DD buffer, 0.75% risk/trade, 30m high-impact news lock & weekend close guard."
        ),
        max_per_trade_pct=0.75,
        max_daily_loss_pct=4.0,
        max_drawdown_pct=8.5,
        max_open_positions=3,
        min_risk_reward=1.8,
        pre_news_blackout_minutes=30,
        post_news_blackout_minutes=20,
        weekend_auto_flatten=True,
        require_a_plus_confirmed_only=True,
        daily_profit_lock_pct=3.0,
    ),
    "fundednext_stellar": PropFirmProfile(
        profile_id="fundednext_stellar",
        name="FundedNext Stellar Shield (5% Daily / 10% Overall)",
        description=(
            "Enforces 0.8% per-trade risk, 3.8% internal daily cap, 8.5% trailing equity shield, "
            "high-impact macro blackout & strict A+ confirmation."
        ),
        max_per_trade_pct=0.8,
        max_daily_loss_pct=3.8,
        max_drawdown_pct=8.5,
        max_open_positions=3,
        min_risk_reward=1.7,
        pre_news_blackout_minutes=25,
        post_news_blackout_minutes=15,
        weekend_auto_flatten=True,
        require_a_plus_confirmed_only=True,
        daily_profit_lock_pct=2.8,
    ),
    "the5ers_high_stakes": PropFirmProfile(
        profile_id="the5ers_high_stakes",
        name="The5ers High-Stakes Shield (5% Daily / 10% Max)",
        description=(
            "Conservative 0.5% risk/trade sizing built for low-variance scaling programs with "
            "3.5% daily halt buffer, 8.0% max drawdown, and strict news protection."
        ),
        max_per_trade_pct=0.5,
        max_daily_loss_pct=3.5,
        max_drawdown_pct=8.0,
        max_open_positions=2,
        min_risk_reward=2.0,
        pre_news_blackout_minutes=30,
        post_news_blackout_minutes=20,
        weekend_auto_flatten=True,
        require_a_plus_confirmed_only=True,
        daily_profit_lock_pct=2.5,
    ),
    "institutional_conservative": PropFirmProfile(
        profile_id="institutional_conservative",
        name="Institutional Capital Preservation (0.5% Risk / 2% Daily)",
        description=(
            "Desk-grade low-volatility risk budget protecting personal or micro ($10+) accounts "
            "against tail events with automatic daily profit locking."
        ),
        max_per_trade_pct=0.5,
        max_daily_loss_pct=2.0,
        max_drawdown_pct=6.0,
        max_open_positions=2,
        min_risk_reward=2.0,
        pre_news_blackout_minutes=30,
        post_news_blackout_minutes=15,
        weekend_auto_flatten=True,
        require_a_plus_confirmed_only=True,
        daily_profit_lock_pct=2.0,
    ),
    "standard_desk": PropFirmProfile(
        profile_id="standard_desk",
        name="Standard CYRVANTA Desk (1% Risk / 3% Daily)",
        description=(
            "Balanced default institutional configuration permitting A+ & A high-conviction setups "
            "with 1.0% risk per trade, 3.0% daily halt, and 10.0% max drawdown."
        ),
        max_per_trade_pct=1.0,
        max_daily_loss_pct=3.0,
        max_drawdown_pct=10.0,
        max_open_positions=3,
        min_risk_reward=1.5,
        pre_news_blackout_minutes=20,
        post_news_blackout_minutes=15,
        weekend_auto_flatten=False,
        require_a_plus_confirmed_only=False,
        daily_profit_lock_pct=None,
    ),
}


def list_prop_firm_profiles() -> list[PropFirmProfile]:
    return list(PROP_FIRM_PROFILES.values())


def get_prop_firm_profile(profile_id: str) -> PropFirmProfile | None:
    return PROP_FIRM_PROFILES.get(profile_id.strip().lower())


def evaluate_prop_firm_tracker(
    account: AccountSnapshot,
    closed_trades: list[ClosedTrade],
    profile: PropFirmProfile,
    *,
    open_positions: list[Position] | None = None,
    environment: str = "demo",
    limits: RiskLimits | None = None,
) -> dict[str, Any]:
    """Compute live Prop-Firm rulebook compliance: DD headroom, daily loss buffer & consistency."""
    sod = max(account.start_of_day_equity_usd, 1.0)
    hwm = max(account.high_water_mark_equity_usd, account.equity_usd, 1.0)
    daily_loss_used_usd = round(max(0.0, -account.daily_pnl_usd), 2)
    daily_loss_limit_usd = round(sod * (profile.max_daily_loss_pct / 100.0), 2)
    daily_buffer_remaining_usd = round(max(0.0, daily_loss_limit_usd - daily_loss_used_usd), 2)
    daily_loss_pct = round(account.daily_loss_pct, 2)

    overall_dd_used_usd = round(max(0.0, hwm - account.equity_usd), 2)
    overall_dd_limit_usd = round(hwm * (profile.max_drawdown_pct / 100.0), 2)
    overall_buffer_remaining_usd = round(max(0.0, overall_dd_limit_usd - overall_dd_used_usd), 2)
    overall_dd_pct = round(account.drawdown_pct, 2)

    daily_pnl_by_day: dict[str, float] = {}
    for tr in closed_trades:
        day_key = tr.closed_at.strftime("%Y-%m-%d")
        daily_pnl_by_day[day_key] = daily_pnl_by_day.get(day_key, 0.0) + tr.net_pnl_usd

    active_trading_days = len(daily_pnl_by_day)
    total_realized_pnl = round(sum(t.net_pnl_usd for t in closed_trades), 2)
    best_day_date: str | None = None
    best_day_profit = 0.0
    if daily_pnl_by_day:
        best_day_date, raw_best = max(daily_pnl_by_day.items(), key=lambda kv: kv[1])
        best_day_profit = round(max(0.0, raw_best), 2)

    consistency_ratio_pct = (
        round((best_day_profit / total_realized_pnl) * 100.0, 1)
        if total_realized_pnl > 0.0
        else 0.0
    )
    consistency_ok = total_realized_pnl <= 0.0 or active_trading_days < 2 or consistency_ratio_pct <= 30.0

    daily_utilization_pct = (
        round((daily_loss_pct / max(0.1, profile.max_daily_loss_pct)) * 100.0, 1)
    )
    dd_utilization_pct = (
        round((overall_dd_pct / max(0.1, profile.max_drawdown_pct)) * 100.0, 1)
    )

    alerts: list[str] = []
    if daily_utilization_pct >= 90.0:
        alerts.append(
            f"Daily loss at {daily_loss_pct:.2f}% vs {profile.max_daily_loss_pct:.2f}% cap "
            f"(${daily_buffer_remaining_usd:.2f} left)."
        )
    if dd_utilization_pct >= 85.0:
        alerts.append(
            f"Trailing drawdown at {overall_dd_pct:.2f}% vs {profile.max_drawdown_pct:.2f}% cap."
        )
    if not consistency_ok:
        alerts.append(
            f"Consistency Rule caution: best day ({best_day_date}) is {consistency_ratio_pct:.1f}% "
            "of realized net profit (prop desk cap is <= 30.0%)."
        )
    if profile.daily_profit_lock_pct is not None and sod > 0:
        today_gain_pct = round((account.daily_pnl_usd / sod) * 100.0, 2)
        if today_gain_pct >= profile.daily_profit_lock_pct:
            alerts.append(
                f"Daily profit lock target +{profile.daily_profit_lock_pct:.1f}% reached "
                f"(+{today_gain_pct:.2f}%): protect payout buffer."
            )

    if daily_loss_pct >= profile.max_daily_loss_pct or overall_dd_pct >= profile.max_drawdown_pct:
        verdict = "BREACH_RISK"
    elif max(daily_utilization_pct, dd_utilization_pct) >= 70.0 or not consistency_ok:
        verdict = "CAUTION"
    else:
        verdict = "COMPLIANT"

    return {
        "environment": environment,
        "profile": profile.model_dump(mode="json"),
        "verdict": verdict,
        "alerts": alerts,
        "equity_usd": account.equity_usd,
        "high_water_mark_usd": account.high_water_mark_equity_usd,
        "open_positions_count": (
            len(open_positions) if open_positions is not None else account.open_positions_count
        ),
        "max_open_positions": profile.max_open_positions,
        "daily_loss": {
            "used_usd": daily_loss_used_usd,
            "used_pct": daily_loss_pct,
            "limit_pct": profile.max_daily_loss_pct,
            "limit_usd": daily_loss_limit_usd,
            "remaining_buffer_usd": daily_buffer_remaining_usd,
            "utilization_pct": daily_utilization_pct,
        },
        "max_drawdown": {
            "used_usd": overall_dd_used_usd,
            "used_pct": overall_dd_pct,
            "limit_pct": profile.max_drawdown_pct,
            "limit_usd": overall_dd_limit_usd,
            "remaining_buffer_usd": overall_buffer_remaining_usd,
            "utilization_pct": dd_utilization_pct,
        },
        "consistency": {
            "active_trading_days": active_trading_days,
            "total_realized_profit_usd": total_realized_pnl,
            "best_day_date": best_day_date,
            "best_day_profit_usd": best_day_profit,
            "best_day_share_pct": consistency_ratio_pct,
            "cap_pct": 30.0,
            "compliant": consistency_ok,
        },
        "risk_limits_in_sync": (
            limits is not None
            and limits.max_daily_loss_pct <= profile.max_daily_loss_pct
            and limits.max_drawdown_pct <= profile.max_drawdown_pct
            and limits.max_per_trade_pct <= profile.max_per_trade_pct
        ),
    }
