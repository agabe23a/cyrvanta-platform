"""FastAPI authentication, session validation, 7-role RBAC & multi-tenant workspace authorization."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.authentication.security import decode_jwt_token
from backend.config import Settings
from backend.database.models import (
    SecurityAuditLogModel,
    UserModel,
    UserSessionModel,
    WorkspaceModel,
)
from shared.constants.markets import ADMIN_ROLES, TRADING_ROLES, UserRole
from shared.utilities.exceptions import AuthenticationError
from shared.utilities.time_utils import ensure_utc, utc_now

bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db_session(request: Request):
    factory = request.app.state.session_factory
    session: Session = factory()
    try:
        yield session
    finally:
        session.close()


def record_security_audit(
    db: Session,
    *,
    action: str,
    resource: str,
    outcome: str,
    user_id: str | None = None,
    workspace_id: str | None = None,
    ip_address: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    entry = SecurityAuditLogModel(
        user_id=user_id,
        workspace_id=workspace_id,
        action=action,
        resource=resource,
        outcome=outcome,
        ip_address=ip_address,
        details_json=json.dumps(details or {}, default=str),
    )
    db.add(entry)
    db.commit()


def get_current_auth_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> tuple[UserModel, str | None]:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer authentication token.",
        )
    try:
        payload = decode_jwt_token(credentials.credentials, settings, expected_type="access")
    except AuthenticationError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=exc.message) from exc

    user = db.get(UserModel, payload["sub"])
    if user is None or not user.is_active or user.account_status != "active":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive, suspended, or deleted.",
        )

    session_id = payload.get("jti")
    if session_id:
        sess = db.get(UserSessionModel, str(session_id))
        if (
            sess is None
            or sess.user_id != user.id
            or sess.revoked
            or ensure_utc(sess.expires_at) <= utc_now()
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been revoked or expired. Please sign in again.",
            )

    return user, session_id


def get_current_user(
    ctx: tuple[UserModel, str | None] = Depends(get_current_auth_context),
) -> UserModel:
    return ctx[0]


def require_roles(*allowed_roles: UserRole) -> Callable[[UserModel], UserModel]:
    allowed_values = {r.value for r in allowed_roles}
    # Expand legacy TRADER / ADMIN annotations cleanly to include new 7-tier equivalents
    if UserRole.TRADER.value in allowed_values:
        allowed_values.update(TRADING_ROLES)
    if UserRole.ADMIN.value in allowed_values:
        allowed_values.update(ADMIN_ROLES)

    def _checker(user: UserModel = Depends(get_current_user)) -> UserModel:
        if user.role not in allowed_values:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not permitted for this operation.",
            )
        return user

    return _checker


def get_authorized_workspace(
    workspace_id: str,
    user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> WorkspaceModel:
    """Enforce strict multi-tenant workspace isolation."""
    workspace = db.get(WorkspaceModel, workspace_id)
    if workspace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found.")
    if workspace.owner_id != user.id and user.role not in ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: workspace belongs to another tenant.",
        )
    return workspace
