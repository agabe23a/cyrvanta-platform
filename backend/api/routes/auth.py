"""IAM, MFA, Sessions, Policies, Subscriptions, Workspaces & Encrypted Broker endpoints."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.dependencies import (
    get_app_settings,
    get_authorized_workspace,
    get_current_auth_context,
    get_current_user,
    get_db_session,
    record_security_audit,
    require_roles,
)
from backend.authentication.mfa import build_otpauth_uri, generate_totp_secret, verify_totp
from backend.authentication.security import (
    create_jwt_token,
    generate_action_token,
    hash_action_token,
    hash_password,
    verify_password,
)
from backend.config import Settings
from backend.database.models import (
    AuthActionTokenModel,
    BrokerConnectionModel,
    RiskConfigModel,
    SubscriptionHistoryModel,
    UserModel,
    UserSessionModel,
    WorkspaceModel,
)
from backend.subscriptions.plans import DemoNoOpBillingAdapter, get_plan, list_plans
from backend.users.policies import AccountPolicyConfig, get_policy_summary
from backend.users.service import create_user_with_default_workspace
from shared.constants.markets import ADMIN_ROLES, TradingEnvironment, UserRole
from shared.schemas.auth import (
    AccountStatusUpdateRequest,
    BrokerConnectionCreateRequest,
    BrokerConnectionResponse,
    EmailVerifyRequest,
    LoginRequest,
    MFACodeRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    RegisterRequest,
    SessionResponse,
    SubscriptionChangeRequest,
    TokenResponse,
    UserResponse,
    WorkspaceCreateRequest,
    WorkspaceResponse,
)
from shared.utilities.crypto import CredentialCipher
from shared.utilities.time_utils import ensure_utc, utc_now

router = APIRouter(prefix="/api/v1", tags=["IAM, Workspaces & Subscriptions"])


@router.get("/policies")
def public_account_policies(settings: Settings = Depends(get_app_settings)) -> dict[str, Any]:
    """Return public eligibility requirements and draft legal document registry."""
    restricted = frozenset(c.strip().upper() for c in settings.restricted_countries.split(",") if c.strip())
    return get_policy_summary(
        AccountPolicyConfig(min_age=settings.min_account_age, restricted_countries=restricted)
    )


@router.get("/subscriptions/plans")
def public_subscription_plans() -> dict[str, Any]:
    """Return the 4 configurable CYRVANTA SaaS subscription tiers."""
    return {
        "billing_active": False,
        "plans": list_plans(),
    }


@router.get("/auth/oauth/google/status")
def google_oauth_status(settings: Settings = Depends(get_app_settings)) -> dict[str, Any]:
    """Indicate whether optional Google OAuth is configured on the backend."""
    configured = bool(settings.google_oauth_client_id)
    return {
        "provider": "google",
        "enabled": configured,
        "message": (
            "Google OAuth ready."
            if configured
            else "Optional Google OAuth is not configured (set CYRVANTA_GOOGLE_CLIENT_ID)."
        ),
    }


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(
    body: RegisterRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, object]:
    ip = request.client.host if request.client else None
    try:
        user, workspace = create_user_with_default_workspace(
            db,
            email=body.email,
            full_name=body.full_name,
            password=body.password,
            workspace_name=body.workspace_name,
            settings=settings,
            country_code=body.country_code,
            age=body.age,
            accepted_consents=body.accepted_consents,
            accept_required_policies=body.accept_required_policies,
            ip_address=ip,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    # Issue single-use email verification token
    raw_verify_token, token_digest = generate_action_token()
    db.add(
        AuthActionTokenModel(
            user_id=user.id,
            purpose="email_verification",
            token_hash=token_digest,
            expires_at=utc_now() + timedelta(hours=24),
        )
    )
    db.commit()

    record_security_audit(
        db,
        action="user.register",
        resource=f"user:{user.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        ip_address=ip,
    )
    payload: dict[str, object] = {
        "user": UserResponse.model_validate(user).model_dump(mode="json"),
        "workspace": WorkspaceResponse.model_validate(workspace).model_dump(mode="json"),
        "email_verification_required": True,
    }
    # Only expose raw verification token in local dev/test environments (never in production)
    if settings.app_env in ("development", "test"):
        payload["dev_verification_token"] = raw_verify_token
    return payload


@router.post("/auth/verify-email")
def verify_email(
    body: EmailVerifyRequest,
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    digest = hash_action_token(body.token)
    tok = db.scalar(
        select(AuthActionTokenModel).where(
            AuthActionTokenModel.token_hash == digest,
            AuthActionTokenModel.purpose == "email_verification",
        )
    )
    if tok is None or tok.used or ensure_utc(tok.expires_at) <= utc_now():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired email verification token.",
        )
    user = db.get(UserModel, tok.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    tok.used = True
    user.email_verified = True
    db.commit()
    record_security_audit(
        db,
        action="user.email_verify",
        resource=f"user:{user.id}",
        outcome="success",
        user_id=user.id,
    )
    return {"email_verified": True, "user_id": user.id}


@router.post("/auth/password-reset/request")
def request_password_reset(
    body: PasswordResetRequest,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    email = body.email.strip().lower()
    user = db.scalar(select(UserModel).where(UserModel.email == email))
    resp: dict[str, Any] = {
        "message": "If an account exists for that email, a password reset token has been issued."
    }
    if user is not None and user.account_status == "active":
        raw_tok, digest = generate_action_token()
        db.add(
            AuthActionTokenModel(
                user_id=user.id,
                purpose="password_reset",
                token_hash=digest,
                expires_at=utc_now() + timedelta(minutes=30),
            )
        )
        db.commit()
        if settings.app_env in ("development", "test"):
            resp["dev_reset_token"] = raw_tok
    return resp


@router.post("/auth/password-reset/confirm")
def confirm_password_reset(
    body: PasswordResetConfirmRequest,
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    digest = hash_action_token(body.token)
    tok = db.scalar(
        select(AuthActionTokenModel).where(
            AuthActionTokenModel.token_hash == digest,
            AuthActionTokenModel.purpose == "password_reset",
        )
    )
    if tok is None or tok.used or ensure_utc(tok.expires_at) <= utc_now():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token.",
        )
    user = db.get(UserModel, tok.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    tok.used = True
    user.password_hash = hash_password(body.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    # Revoke all existing sessions on password reset
    sessions = db.scalars(select(UserSessionModel).where(UserSessionModel.user_id == user.id)).all()
    for sess in sessions:
        sess.revoked = True
    db.commit()

    record_security_audit(
        db,
        action="user.password_reset",
        resource=f"user:{user.id}",
        outcome="success",
        user_id=user.id,
    )
    return {"password_reset": True, "sessions_revoked": len(sessions)}


@router.post("/auth/login", response_model=TokenResponse)
def login(
    body: LoginRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> TokenResponse:
    email = body.email.strip().lower()
    ip = request.client.host if request.client else None
    user = db.scalar(select(UserModel).where(UserModel.email == email))

    if user is not None and user.locked_until is not None:
        if ensure_utc(user.locked_until) > utc_now():
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail="Account temporarily locked due to repeated failed login attempts.",
            )
        user.locked_until = None
        user.failed_login_attempts = 0

    if user is None or not verify_password(body.password, user.password_hash):
        if user is not None:
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= settings.max_failed_login_attempts:
                user.locked_until = utc_now() + timedelta(minutes=settings.login_lockout_minutes)
            db.commit()
        record_security_audit(
            db,
            action="user.login",
            resource=f"email:{email}",
            outcome="failed",
            user_id=user.id if user else None,
            ip_address=ip,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if not user.is_active or user.account_status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Account status '{user.account_status}' cannot sign in.",
        )

    # Enforce TOTP MFA when enabled
    if user.mfa_enabled:
        if not body.mfa_code or not user.mfa_secret_encrypted:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="MFA verification code required.",
            )
        cipher = CredentialCipher(settings.encryption_key)
        secret = cipher.decrypt_dict(user.mfa_secret_encrypted)["secret"]
        if not verify_totp(secret, body.mfa_code):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid MFA verification code.",
            )

    user.failed_login_attempts = 0
    user.locked_until = None

    refresh_exp = utc_now() + timedelta(days=settings.refresh_token_expire_days)
    session = UserSessionModel(
        user_id=user.id,
        device_label=body.device_label,
        ip_address=ip,
        revoked=False,
        expires_at=refresh_exp,
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    access = create_jwt_token(
        subject=user.id,
        role=user.role,
        token_type="access",  # noqa: S106
        settings=settings,
        expires_delta=timedelta(minutes=settings.access_token_expire_minutes),
        session_id=session.id,
    )
    refresh = create_jwt_token(
        subject=user.id,
        role=user.role,
        token_type="refresh",  # noqa: S106
        settings=settings,
        expires_delta=timedelta(days=settings.refresh_token_expire_days),
        session_id=session.id,
    )
    record_security_audit(
        db,
        action="user.login",
        resource=f"user:{user.id}",
        outcome="success",
        user_id=user.id,
        ip_address=ip,
        details={"session_id": session.id, "mfa_used": user.mfa_enabled},
    )
    return TokenResponse(
        access_token=access,
        refresh_token=refresh,
        expires_in_seconds=settings.access_token_expire_minutes * 60,
        session_id=session.id,
    )


@router.post("/auth/logout")
def logout(
    ctx: tuple[UserModel, str | None] = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    user, session_id = ctx
    if session_id:
        sess = db.get(UserSessionModel, session_id)
        if sess is not None:
            sess.revoked = True
            db.commit()
    record_security_audit(
        db,
        action="user.logout",
        resource=f"session:{session_id}",
        outcome="success",
        user_id=user.id,
    )
    return {"logged_out": True, "session_id": session_id}


@router.get("/auth/me", response_model=UserResponse)
def me(user: UserModel = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(user)


@router.post("/auth/mfa/setup")
def mfa_setup(
    user: UserModel = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    secret = generate_totp_secret()
    cipher = CredentialCipher(settings.encryption_key)
    user.mfa_secret_encrypted = cipher.encrypt_dict({"secret": secret})
    db.commit()
    return {
        "mfa_enabled": user.mfa_enabled,
        "provisioning_uri": build_otpauth_uri(secret, user.email),
        "manual_secret": secret,
        "instructions": (
            "Scan URI with an authenticator app and call /api/v1/auth/mfa/enable "
            "with a 6-digit code."
        ),
    }


@router.post("/auth/mfa/enable")
def mfa_enable(
    body: MFACodeRequest,
    user: UserModel = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    if not user.mfa_secret_encrypted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Call /api/v1/auth/mfa/setup before enabling MFA.",
        )
    cipher = CredentialCipher(settings.encryption_key)
    secret = cipher.decrypt_dict(user.mfa_secret_encrypted)["secret"]
    if not verify_totp(secret, body.code):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid TOTP code.")
    user.mfa_enabled = True
    db.commit()
    record_security_audit(
        db, action="user.mfa.enable", resource=f"user:{user.id}", outcome="success", user_id=user.id
    )
    return {"mfa_enabled": True}


@router.post("/auth/mfa/disable")
def mfa_disable(
    body: MFACodeRequest,
    user: UserModel = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    if not user.mfa_enabled or not user.mfa_secret_encrypted:
        return {"mfa_enabled": False}
    cipher = CredentialCipher(settings.encryption_key)
    secret = cipher.decrypt_dict(user.mfa_secret_encrypted)["secret"]
    if not verify_totp(secret, body.code):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid TOTP code.")
    user.mfa_enabled = False
    user.mfa_secret_encrypted = None
    db.commit()
    record_security_audit(
        db, action="user.mfa.disable", resource=f"user:{user.id}", outcome="success", user_id=user.id
    )
    return {"mfa_enabled": False}


@router.get("/auth/sessions", response_model=list[SessionResponse])
def list_sessions(
    user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[SessionResponse]:
    rows = db.scalars(select(UserSessionModel).where(UserSessionModel.user_id == user.id)).all()
    return [SessionResponse.model_validate(s) for s in rows]


@router.post("/auth/sessions/{session_id}/revoke")
def revoke_session(
    session_id: str,
    user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    sess = db.get(UserSessionModel, session_id)
    if sess is None or sess.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    sess.revoked = True
    db.commit()
    return {"revoked": True, "session_id": session_id}


@router.post("/auth/sessions/revoke-all")
def revoke_all_sessions(
    user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rows = db.scalars(select(UserSessionModel).where(UserSessionModel.user_id == user.id)).all()
    for sess in rows:
        sess.revoked = True
    db.commit()
    return {"revoked_count": len(rows)}


@router.delete("/auth/account")
def delete_own_account(
    user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    user.account_status = "deleted"
    user.is_active = False
    for sess in db.scalars(select(UserSessionModel).where(UserSessionModel.user_id == user.id)).all():
        sess.revoked = True
    db.commit()
    record_security_audit(
        db,
        action="user.account.delete",
        resource=f"user:{user.id}",
        outcome="success",
        user_id=user.id,
    )
    return {"deleted": True, "user_id": user.id}


@router.put("/admin/users/{user_id}/status")
def admin_update_account_status(
    user_id: str,
    body: AccountStatusUpdateRequest,
    admin: UserModel = Depends(require_roles(UserRole.ADMIN, UserRole.SUPER_ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    target = db.get(UserModel, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    target.account_status = body.account_status
    target.is_active = body.account_status == "active"
    if body.account_status == "suspended":
        for sess in db.scalars(select(UserSessionModel).where(UserSessionModel.user_id == target.id)).all():
            sess.revoked = True
    db.commit()
    record_security_audit(
        db,
        action="admin.user.status_update",
        resource=f"user:{target.id}",
        outcome="success",
        user_id=admin.id,
        details={"new_status": body.account_status, "reason": body.reason},
    )
    return {"user_id": target.id, "account_status": target.account_status}


@router.get("/workspaces", response_model=list[WorkspaceResponse])
def list_workspaces(
    user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[WorkspaceResponse]:
    stmt = select(WorkspaceModel)
    if user.role not in ADMIN_ROLES:
        stmt = stmt.where(WorkspaceModel.owner_id == user.id)
    rows = db.scalars(stmt).all()
    return [WorkspaceResponse.model_validate(w) for w in rows]


@router.post("/workspaces", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
def create_workspace(
    body: WorkspaceCreateRequest,
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> WorkspaceResponse:
    ws = WorkspaceModel(
        name=body.name.strip(),
        owner_id=user.id,
        autonomy_mode=body.autonomy_mode.value,
        trading_environment=TradingEnvironment.DEMO.value,
        subscription_tier="explorer",
        subscription_status="trialing",
        trial_ends_at=utc_now() + timedelta(days=14),
    )
    db.add(ws)
    db.flush()
    db.add(
        RiskConfigModel(
            workspace_id=ws.id,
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
    )
    db.commit()
    db.refresh(ws)
    return WorkspaceResponse.model_validate(ws)


@router.get("/workspaces/{workspace_id}/subscription")
def get_workspace_subscription(
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    plan = get_plan(workspace.subscription_tier)
    history = db.scalars(
        select(SubscriptionHistoryModel).where(SubscriptionHistoryModel.workspace_id == workspace.id)
    ).all()
    return {
        "workspace_id": workspace.id,
        "status": workspace.subscription_status,
        "trial_ends_at": workspace.trial_ends_at.isoformat() if workspace.trial_ends_at else None,
        "entitlements": asdict(plan),
        "history": [
            {
                "tier_id": h.tier_id,
                "status": h.status,
                "action": h.action,
                "created_at": h.created_at.isoformat(),
            }
            for h in history
        ],
    }


@router.post("/workspaces/{workspace_id}/subscription/change")
def change_workspace_subscription(
    body: SubscriptionChangeRequest,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    order_rank = {"explorer": 0, "professional": 1, "advanced": 2, "enterprise": 3}
    old_tier = get_plan(workspace.subscription_tier).tier_id
    action = "upgraded" if order_rank.get(body.tier_id, 0) > order_rank.get(old_tier, 0) else "downgraded"
    billing = DemoNoOpBillingAdapter()
    receipt = billing.change_subscription(
        workspace_id=workspace.id, target_tier_id=body.tier_id, action=action
    )

    workspace.subscription_tier = body.tier_id
    workspace.subscription_status = "active_demo"
    db.add(
        SubscriptionHistoryModel(
            workspace_id=workspace.id,
            tier_id=body.tier_id,
            status="active_demo",
            action=action,
            details_json=json.dumps(receipt),
        )
    )
    db.commit()
    record_security_audit(
        db,
        action=f"subscription.{action}",
        resource=f"workspace:{workspace.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details={"from": old_tier, "to": body.tier_id},
    )
    return {
        "workspace_id": workspace.id,
        "action": action,
        "entitlements": asdict(get_plan(body.tier_id)),
        "billing_receipt": receipt,
    }


@router.post("/workspaces/{workspace_id}/subscription/cancel")
def cancel_workspace_subscription(
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    workspace.subscription_status = "cancelled"
    workspace.subscription_tier = "explorer"
    db.add(
        SubscriptionHistoryModel(
            workspace_id=workspace.id,
            tier_id="explorer",
            status="cancelled",
            action="cancelled",
            details_json="{}",
        )
    )
    db.commit()
    return {"workspace_id": workspace.id, "status": "cancelled", "tier_id": "explorer"}


@router.post(
    "/workspaces/{workspace_id}/brokers",
    response_model=BrokerConnectionResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_broker_connection(
    body: BrokerConnectionCreateRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> BrokerConnectionResponse:
    if body.environment != TradingEnvironment.DEMO and not settings.allow_live_trading:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Live broker connections are disabled. Demo accounts only.",
        )

    cipher = CredentialCipher(settings.encryption_key)
    encrypted = cipher.encrypt_dict(body.credentials)

    conn = BrokerConnectionModel(
        workspace_id=workspace.id,
        broker_type=body.broker_type,
        account_label=body.account_label,
        server_name=body.server_name,
        environment=body.environment.value,
        encrypted_credentials=encrypted,
        is_active=True,
    )
    db.add(conn)
    db.commit()
    db.refresh(conn)

    record_security_audit(
        db,
        action="broker.connection.create",
        resource=f"broker_connection:{conn.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        ip_address=request.client.host if request.client else None,
        details={"broker_type": conn.broker_type, "environment": conn.environment},
    )
    return BrokerConnectionResponse.model_validate(conn)


@router.get(
    "/workspaces/{workspace_id}/brokers",
    response_model=list[BrokerConnectionResponse],
)
def list_broker_connections(
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    db: Session = Depends(get_db_session),
) -> list[BrokerConnectionResponse]:
    rows = db.scalars(
        select(BrokerConnectionModel).where(BrokerConnectionModel.workspace_id == workspace.id)
    ).all()
    return [BrokerConnectionResponse.model_validate(r) for r in rows]
