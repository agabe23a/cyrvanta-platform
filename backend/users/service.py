"""User and workspace provisioning service."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.security import hash_password
from backend.config import Settings
from backend.database.models import RiskConfigModel, UserModel, WorkspaceModel
from shared.constants.markets import TradingEnvironment, UserRole


def create_user_with_default_workspace(
    db: Session,
    *,
    email: str,
    full_name: str,
    password: str,
    workspace_name: str,
    settings: Settings,
    role: UserRole = UserRole.TRADER,
) -> tuple[UserModel, WorkspaceModel]:
    normalized_email = email.strip().lower()
    existing = db.scalar(select(UserModel).where(UserModel.email == normalized_email))
    if existing is not None:
        raise ValueError("An account with this email already exists.")

    user = UserModel(
        email=normalized_email,
        full_name=full_name.strip(),
        password_hash=hash_password(password),
        role=role.value,
        is_active=True,
    )
    db.add(user)
    db.flush()

    workspace = WorkspaceModel(
        name=workspace_name.strip(),
        owner_id=user.id,
        autonomy_mode=settings.default_autonomy_mode.value,
        trading_environment=TradingEnvironment.DEMO.value,
        subscription_tier="starter",
    )
    db.add(workspace)
    db.flush()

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
