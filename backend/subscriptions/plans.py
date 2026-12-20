"""4-tier configurable SaaS subscription architecture with replaceable BillingProviderAdapter."""

from __future__ import annotations

import hashlib
import hmac
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class SubscriptionPlan:
    tier_id: str
    display_name: str
    tagline: str
    pricing_status: str  # Never hardcode unapproved final prices
    trial_days: int
    max_workspaces: int
    max_active_strategies: int
    max_forex_pairs: int
    radar_enabled: bool
    simulation_lab_enabled: bool
    competition_arena_enabled: bool
    ai_analyst_enabled: bool
    autonomous_mode_allowed: bool
    api_rate_limit_per_min: int


SUBSCRIPTION_PLANS: dict[str, SubscriptionPlan] = {
    "explorer": SubscriptionPlan(
        tier_id="explorer",
        display_name="Explorer",
        tagline="Demo trading, core Forex Majors, Radar preview & deterministic risk guardrails.",
        pricing_status="configurable_tbd",
        trial_days=14,
        max_workspaces=1,
        max_active_strategies=2,
        max_forex_pairs=7,
        radar_enabled=True,
        simulation_lab_enabled=False,
        competition_arena_enabled=False,
        ai_analyst_enabled=True,
        autonomous_mode_allowed=False,
        api_rate_limit_per_min=120,
    ),
    "professional": SubscriptionPlan(
        tier_id="professional",
        display_name="Professional",
        tagline="Full 43-pair Forex coverage, Radar multi-timeframe scans, Calendar & Arena.",
        pricing_status="configurable_tbd",
        trial_days=14,
        max_workspaces=3,
        max_active_strategies=5,
        max_forex_pairs=43,
        radar_enabled=True,
        simulation_lab_enabled=True,
        competition_arena_enabled=True,
        ai_analyst_enabled=True,
        autonomous_mode_allowed=True,
        api_rate_limit_per_min=300,
    ),
    "advanced": SubscriptionPlan(
        tier_id="advanced",
        display_name="Advanced",
        tagline="Multi-strategy coordination, deep Simulation Lab stress tests & MT5 bridge.",
        pricing_status="configurable_tbd",
        trial_days=14,
        max_workspaces=10,
        max_active_strategies=15,
        max_forex_pairs=100,
        radar_enabled=True,
        simulation_lab_enabled=True,
        competition_arena_enabled=True,
        ai_analyst_enabled=True,
        autonomous_mode_allowed=True,
        api_rate_limit_per_min=600,
    ),
    "enterprise": SubscriptionPlan(
        tier_id="enterprise",
        display_name="Enterprise",
        tagline="Institutional desks, dedicated workspaces, custom risk policies & SLA support.",
        pricing_status="custom_quote",
        trial_days=30,
        max_workspaces=100,
        max_active_strategies=100,
        max_forex_pairs=500,
        radar_enabled=True,
        simulation_lab_enabled=True,
        competition_arena_enabled=True,
        ai_analyst_enabled=True,
        autonomous_mode_allowed=True,
        api_rate_limit_per_min=2000,
    ),
}

_TIER_ALIASES = {"starter": "explorer", "pro": "professional", "institutional": "enterprise"}


def get_plan(tier_id: str) -> SubscriptionPlan:
    canonical = _TIER_ALIASES.get(tier_id.lower(), tier_id.lower())
    return SUBSCRIPTION_PLANS.get(canonical, SUBSCRIPTION_PLANS["explorer"])


def list_plans() -> list[dict[str, Any]]:
    return [asdict(plan) for plan in SUBSCRIPTION_PLANS.values()]


class BillingProviderAdapter(ABC):
    """Abstract billing adapter — paid payment providers remain unintegrated until authorized."""

    provider_name: str

    @abstractmethod
    def change_subscription(
        self,
        *,
        workspace_id: str,
        target_tier_id: str,
        action: str,
    ) -> dict[str, Any]:
        """Process a subscription lifecycle change."""


class DemoNoOpBillingAdapter(BillingProviderAdapter):
    """Safe demo-mode billing adapter with zero real charges or external billing calls."""

    provider_name = "demo_noop_billing"

    def change_subscription(
        self,
        *,
        workspace_id: str,
        target_tier_id: str,
        action: str,
    ) -> dict[str, Any]:
        return {
            "provider": self.provider_name,
            "workspace_id": workspace_id,
            "tier_id": target_tier_id,
            "action": action,
            "charged_usd": 0.0,
            "note": "No paid billing provider connected; entitlement change recorded in demo mode.",
        }


class StripeWebhookBillingAdapter(BillingProviderAdapter):
    """Production-ready HMAC-SHA256 webhook verifier & billing adapter (stays inert until key configured)."""

    provider_name = "stripe_webhook"

    def __init__(self, webhook_secret: str = "") -> None:
        self._webhook_secret = webhook_secret.strip()

    @staticmethod
    def verify_signature(
        payload_bytes: bytes,
        signature_header: str,
        secret: str,
        *,
        max_age_seconds: int | None = None,
        now_ts: float | None = None,
    ) -> bool:
        """Verify Stripe-style `t=<ts>,v1=<hmac_sha256>` signature in constant time with replay check."""
        import time

        if not secret or not signature_header:
            return False
        timestamp: str | None = None
        v1_sigs: list[str] = []
        for item in signature_header.split(","):
            if "=" not in item:
                continue
            k, v = item.split("=", 1)
            k = k.strip()
            v = v.strip()
            if k == "t":
                timestamp = v
            elif k == "v1":
                v1_sigs.append(v)
        if not timestamp or not v1_sigs:
            return False
        try:
            ts_int = int(timestamp)
        except ValueError:
            return False
        if max_age_seconds is not None:
            ref_now = time.time() if now_ts is None else now_ts
            if abs(ref_now - ts_int) > max_age_seconds:
                return False
        signed_payload = f"{timestamp}.".encode() + payload_bytes
        expected = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
        return any(hmac.compare_digest(expected, sig) for sig in v1_sigs)

    def change_subscription(
        self,
        *,
        workspace_id: str,
        target_tier_id: str,
        action: str,
    ) -> dict[str, Any]:
        return {
            "provider": self.provider_name,
            "configured": bool(self._webhook_secret),
            "workspace_id": workspace_id,
            "tier_id": target_tier_id,
            "action": action,
            "charged_usd": 0.0,
            "note": (
                "Stripe webhook signature verification armed; awaiting commercial checkout activation."
                if self._webhook_secret
                else "CYRVANTA_STRIPE_WEBHOOK_SECRET not set; running in Demo No-Op mode."
            ),
        }
