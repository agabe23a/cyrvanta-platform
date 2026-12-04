"""RIVAL INNOVATION #3B: One-Click Institutional Prop-Firm Compliance Shield.

Instantly applies & enforces real-time prop-firm challenge rules (FTMO, FundedNext, The5ers,
Institutional Conservative, or Standard Personal) directly onto the workspace's deterministic
RiskEngine, Radar strict A+ filter, and pre-news blackout windows.
"""

from __future__ import annotations

from pydantic import BaseModel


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
