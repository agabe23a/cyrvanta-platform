"""User provisioning, legal consent recording, and account eligibility enforcement."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.security import hash_password
from backend.config import Settings
from backend.database.models import (
    RiskConfigModel,
    SubscriptionHistoryModel,
    UserConsentModel,
    UserModel,
    WorkspaceModel,
)
from backend.users.policies import (
    REQUIRED_LEGAL_VERSIONS,
    AccountPolicyConfig,
    evaluate_account_eligibility,
)
from shared.constants.markets import TradingEnvironment, UserRole
from shared.utilities.time_utils import utc_now


def create_user_with_default_workspace(
    db: Session,
    *,
    email: str,
    full_name: str,
    password: str,
    workspace_name: str,
    settings: Settings,
    role: UserRole = UserRole.DEMO_TRADER,
    country_code: str = "US",
    age: int = 21,
    accepted_consents: dict[str, str] | None = None,
    accept_required_policies: bool = True,
    ip_address: str | None = None,
) -> tuple[UserModel, WorkspaceModel]:
    normalized_email = email.strip().lower()
    existing = db.scalar(select(UserModel).where(UserModel.email == normalized_email))
    if existing is not None:
        raise ValueError("An account with this email already exists.")

    restricted = frozenset(c.strip().upper() for c in settings.restricted_countries.split(",") if c.strip())
    policy_cfg = AccountPolicyConfig(
        min_age=settings.min_account_age,
        restricted_countries=restricted,
        require_legal_consents=True,
    )

    consents_to_validate = (
        accepted_consents
        if accepted_consents is not None
        else (dict(REQUIRED_LEGAL_VERSIONS) if accept_required_policies else {})
    )
    verdict = evaluate_account_eligibility(
        full_name=full_name,
        age=age,
        country_code=country_code,
        accepted_consents=consents_to_validate,
        policy=policy_cfg,
    )
    if not verdict.eligible:
        raise PermissionError("; ".join(verdict.reasons))

    user = UserModel(
        email=normalized_email,
        full_name=full_name.strip(),
        password_hash=hash_password(password),
        role=role.value,
        is_active=True,
        email_verified=False,
        account_status="active",
        country_code=country_code.strip().upper(),
        declared_age=age,
    )
    db.add(user)
    db.flush()

    for p_type, p_ver in consents_to_validate.items():
        db.add(
            UserConsentModel(
                user_id=user.id,
                policy_type=p_type,
                policy_version=p_ver,
                ip_address=ip_address,
            )
        )

    trial_end = utc_now() + timedelta(days=14)
    workspace = WorkspaceModel(
        name=workspace_name.strip(),
        owner_id=user.id,
        autonomy_mode=settings.default_autonomy_mode.value,
        trading_environment=TradingEnvironment.DEMO.value,
        subscription_tier="explorer",
        subscription_status="trialing",
        trial_ends_at=trial_end,
    )
    db.add(workspace)
    db.flush()

    db.add(
        SubscriptionHistoryModel(
            workspace_id=workspace.id,
            tier_id="explorer",
            status="trialing",
            action="trial_started",
            details_json='{"trial_days": 14}',
        )
    )

    risk_cfg = RiskConfigModel(
        workspace_id=workspace.id,
        max_per_trade_pct=settings.risk_max_per_trade_pct,
        max_daily_loss_pct=settings.risk_max_daily_loss_pct,
        max_drawdown_pct=settings.risk_max_drawdown_pct,
        max_exposure_pct=settings.risk_max_exposure_pct,
        max_single_instrument_exposure_pct=settings.risk_max_single_instrument_exposure_pct,
        max_open_positions=settings.risk_max_open_positions,
        max_position_lots=settings.risk_max_position_lots,
        min_risk_reward=settings.risk_min_risk_reward,
        max_spread_pips=settings.risk_max_spread_pips,
        max_data_age_seconds=settings.risk_max_data_age_seconds,
    )
    db.add(risk_cfg)
    db.commit()
    db.refresh(user)
    db.refresh(workspace)
    return user, workspace
