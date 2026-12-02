"""SaaS subscription tier definitions and entitlement helpers."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SubscriptionPlan:
    tier_id: str
    display_name: str
    max_workspaces: int
    max_active_strategies: int
    autonomous_mode_allowed: bool
    api_rate_limit_per_min: int


SUBSCRIPTION_PLANS: dict[str, SubscriptionPlan] = {
    "starter": SubscriptionPlan(
        tier_id="starter",
        display_name="Starter (Demo & Research)",
        max_workspaces=2,
        max_active_strategies=2,
        autonomous_mode_allowed=True,
        api_rate_limit_per_min=120,
    ),
    "pro": SubscriptionPlan(
        tier_id="pro",
        display_name="Professional Trader",
        max_workspaces=5,
        max_active_strategies=10,
        autonomous_mode_allowed=True,
        api_rate_limit_per_min=300,
    ),
    "institutional": SubscriptionPlan(
        tier_id="institutional",
        display_name="Institutional Desk",
        max_workspaces=50,
        max_active_strategies=100,
        autonomous_mode_allowed=True,
        api_rate_limit_per_min=1000,
    ),
}


def get_plan(tier_id: str) -> SubscriptionPlan:
    return SUBSCRIPTION_PLANS.get(tier_id, SUBSCRIPTION_PLANS["starter"])
