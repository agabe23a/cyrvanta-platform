"""Account eligibility policies, jurisdiction controls, legal consent versioning & sanctions hook."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

REQUIRED_LEGAL_VERSIONS: dict[str, str] = {
    "terms_of_service": "1.0.0",
    "privacy_policy": "1.0.0",
    "risk_disclosure": "1.0.0",
}

ALL_LEGAL_DOCUMENTS: dict[str, dict[str, str]] = {
    "terms_of_service": {
        "title": "Terms of Service",
        "version": "1.0.0",
        "status": "draft_pending_legal_review",
        "doc_path": "docs/account-management/legal-policies/terms-of-service.md",
    },
    "privacy_policy": {
        "title": "Privacy Policy",
        "version": "1.0.0",
        "status": "draft_pending_legal_review",
        "doc_path": "docs/account-management/legal-policies/privacy-policy.md",
    },
    "cookie_policy": {
        "title": "Cookie Policy",
        "version": "1.0.0",
        "status": "draft_pending_legal_review",
        "doc_path": "docs/account-management/legal-policies/cookie-policy.md",
    },
    "risk_disclosure": {
        "title": "Risk Disclosure",
        "version": "1.0.0",
        "status": "draft_pending_legal_review",
        "doc_path": "docs/account-management/legal-policies/risk-disclosure.md",
    },
    "acceptable_use_policy": {
        "title": "Acceptable Use Policy",
        "version": "1.0.0",
        "status": "draft_pending_legal_review",
        "doc_path": "docs/account-management/legal-policies/acceptable-use-policy.md",
    },
    "automated_trading_disclosure": {
        "title": "Automated Trading Disclosure",
        "version": "1.0.0",
        "status": "draft_pending_legal_review",
        "doc_path": "docs/account-management/legal-policies/automated-trading-disclosure.md",
    },
    "broker_connection_agreement": {
        "title": "Broker Connection Agreement",
        "version": "1.0.0",
        "status": "draft_pending_legal_review",
        "doc_path": "docs/account-management/legal-policies/broker-connection-agreement.md",
    },
}


@dataclass(frozen=True)
class AccountPolicyConfig:
    min_age: int = 18
    restricted_countries: frozenset[str] = frozenset({"KP", "IR", "SY", "CU"})
    require_legal_consents: bool = True
    required_versions: dict[str, str] = field(default_factory=lambda: dict(REQUIRED_LEGAL_VERSIONS))


@dataclass(frozen=True)
class EligibilityVerdict:
    eligible: bool
    reasons: list[str]
    sanctions_status: str = "clear"


class SanctionsScreener:
    """Extensible sanctions & restricted-party screening hook (external provider plugged in Phase 7)."""

    def screen(self, *, full_name: str, country_code: str) -> str:
        if country_code.upper() in {"KP", "IR", "SY", "CU"}:
            return "blocked_jurisdiction"
        if not full_name.strip():
            return "manual_review"
        return "clear"


def evaluate_account_eligibility(
    *,
    full_name: str,
    age: int,
    country_code: str,
    accepted_consents: dict[str, str] | None,
    policy: AccountPolicyConfig | None = None,
) -> EligibilityVerdict:
    cfg = policy or AccountPolicyConfig()
    reasons: list[str] = []
    cc = country_code.strip().upper()

    if age < cfg.min_age:
        reasons.append(f"Minimum age requirement is {cfg.min_age} years.")
    if cc in cfg.restricted_countries:
        reasons.append(f"Service is unavailable in restricted jurisdiction '{cc}'.")

    screener = SanctionsScreener()
    sanctions_status = screener.screen(full_name=full_name, country_code=cc)
    if sanctions_status != "clear":
        reasons.append(f"Compliance screening status: {sanctions_status}.")

    if cfg.require_legal_consents:
        provided = accepted_consents or {}
        for doc_key, req_ver in cfg.required_versions.items():
            if provided.get(doc_key) != req_ver:
                reasons.append(f"Acceptance of {doc_key} v{req_ver} is required.")

    return EligibilityVerdict(
        eligible=len(reasons) == 0,
        reasons=reasons,
        sanctions_status=sanctions_status,
    )


def get_policy_summary(policy: AccountPolicyConfig | None = None) -> dict[str, Any]:
    cfg = policy or AccountPolicyConfig()
    return {
        "minimum_age": cfg.min_age,
        "restricted_countries": sorted(cfg.restricted_countries),
        "required_legal_versions": cfg.required_versions,
        "documents": ALL_LEGAL_DOCUMENTS,
        "legal_disclaimer": (
            "Policy documents are engineering drafts awaiting professional legal and "
            "regulatory verification prior to commercial launch."
        ),
    }
