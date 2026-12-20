"""IAM, MFA, Sessions, Policies, Subscriptions, Workspaces & Encrypted Broker endpoints."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.runtime import CLOUD_MT5_TYPES, MT5_BRIDGE_TYPES, OANDA_TYPES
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
    decode_jwt_token,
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
from backend.notifications.dispatchers import NotificationDispatcher
from backend.subscriptions.plans import DemoNoOpBillingAdapter, get_plan, list_plans
from backend.users.policies import ALL_LEGAL_DOCUMENTS, AccountPolicyConfig, get_policy_summary
from backend.users.service import create_user_with_default_workspace
from shared.constants.markets import ADMIN_ROLES, TradingEnvironment, UserRole, get_instrument_spec
from shared.schemas.auth import (
    AccountStatusUpdateRequest,
    BrokerConnectionCreateRequest,
    BrokerConnectionResponse,
    EmailVerifyRequest,
    GoogleIdTokenLoginRequest,
    LoginRequest,
    MFACodeRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    RefreshTokenRequest,
    RegisterRequest,
    SessionResponse,
    SubscriptionChangeRequest,
    TokenResponse,
    UserResponse,
    WorkspaceCreateRequest,
    WorkspaceEnvironmentUpdateRequest,
    WorkspaceResponse,
)
from shared.schemas.trading import PositionCalculatorRequest
from shared.utilities.crypto import CredentialCipher
from shared.utilities.logging import get_logger
from shared.utilities.time_utils import ensure_utc, utc_now
from trading.brokers.mt5.bridge_client import MT5BridgeClient
from trading.brokers.mt5.cloud_mt5_adapter import CloudMT5BridgeAdapter
from trading.brokers.multi_broker import (
    CTraderOpenApiAdapter,
    InteractiveBrokersClientPortalAdapter,
    OandaV20DemoAdapter,
)
from trading.risk_engine.sizer import PositionSizer

logger = get_logger(__name__)
REPO_ROOT = Path(__file__).resolve().parents[3]
router = APIRouter(prefix="/api/v1", tags=["IAM, Workspaces & Subscriptions"])


def _mask_login(raw_login: Any) -> str | None:
    if raw_login is None:
        return None
    text = str(raw_login).strip()
    if not text:
        return None
    if len(text) <= 4:
        return "*" * len(text)
    return f"{'*' * (len(text) - 4)}{text[-4:]}"


def _build_broker_response(conn: BrokerConnectionModel, settings: Settings) -> BrokerConnectionResponse:
    """Build safe broker metadata response; NEVER exposes passwords or API keys."""
    meta: dict[str, Any] = {}
    try:
        cipher = CredentialCipher(settings.encryption_key)
        decrypted = cipher.decrypt_dict(conn.encrypted_credentials)
        meta = decrypted if isinstance(decrypted, dict) else {}
    except Exception:
        meta = {}

    return BrokerConnectionResponse(
        id=conn.id,
        workspace_id=conn.workspace_id,
        broker_type=conn.broker_type,
        account_label=conn.account_label,
        server_name=conn.server_name,
        environment=TradingEnvironment(conn.environment),
        is_active=conn.is_active,
        credentials_configured=bool(conn.encrypted_credentials),
        login_masked=_mask_login(meta.get("mt5_login") or meta.get("login")),
        bridge_url=str(meta.get("bridge_url")) if meta.get("bridge_url") else None,
        account_lot_mode=str(meta.get("account_lot_mode", "mini")),
        magic_number=int(meta.get("magic_number", 202601)),
        max_slippage_pips=float(meta.get("max_slippage_pips", 1.5)),
        auto_trade_enabled=bool(meta.get("auto_trade_enabled", False)),
        created_at=conn.created_at,
    )


@router.get("/policies")
def public_account_policies(settings: Settings = Depends(get_app_settings)) -> dict[str, Any]:
    """Return public eligibility requirements and draft legal document registry."""
    restricted = frozenset(c.strip().upper() for c in settings.restricted_countries.split(",") if c.strip())
    return get_policy_summary(
        AccountPolicyConfig(min_age=settings.min_account_age, restricted_countries=restricted)
    )


@router.get("/policies/{policy_key}")
def public_policy_document(policy_key: str) -> dict[str, Any]:
    """Serve full readable Markdown content for a whitelisted CYRVANTA legal/policy document."""
    doc_meta = ALL_LEGAL_DOCUMENTS.get(policy_key)
    if doc_meta is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown policy document '{policy_key}'.",
        )
    doc_file = (REPO_ROOT / doc_meta["doc_path"]).resolve()
    docs_root = (REPO_ROOT / "docs" / "account-management" / "legal-policies").resolve()
    if docs_root not in doc_file.parents or not doc_file.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Policy document file is unavailable.",
        )
    content = doc_file.read_text(encoding="utf-8")
    return {
        "policy_key": policy_key,
        "title": doc_meta["title"],
        "version": doc_meta["version"],
        "status": doc_meta["status"],
        "doc_path": doc_meta["doc_path"],
        "word_count": len(content.split()),
        "content_markdown": content,
    }


@router.post("/calculator/position-size")
def public_position_size_calculator(body: PositionCalculatorRequest) -> dict[str, Any]:
    """Public deterministic $10+ adaptive Forex position-sizing & risk calculator."""
    sym = body.symbol.upper().replace("/", "")
    try:
        spec = get_instrument_spec(sym)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    ref_price = (
        spec.reference_price
        if spec.reference_price > 0
        else (150.0 if spec.quote_currency == "JPY" else 1.0850)
    )
    stop_loss = ref_price - (body.stop_loss_pips * spec.pip_size)
    if stop_loss <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Stop-loss distance ({body.stop_loss_pips} pips) exceeds "
                f"reference price ({ref_price}) for {sym}."
            ),
        )
    sizer = PositionSizer()
    result = sizer.calculate(
        symbol=sym,
        equity_usd=body.equity_usd,
        entry_price=ref_price,
        stop_loss=stop_loss,
        risk_pct=body.risk_pct,
        max_position_lots=10.0,
        leverage=body.leverage,
        account_lot_mode=body.account_lot_mode,
        adaptive_micro_sizing=body.adaptive_micro_sizing,
    )
    pip_val_per_std = spec.pip_value_per_standard_lot(ref_price)
    pip_val_position = round(pip_val_per_std * result.lots, 4)
    potential_reward_usd = round(pip_val_position * body.take_profit_pips, 4)
    rr = round(body.take_profit_pips / body.stop_loss_pips, 2)
    return {
        "symbol": sym,
        "reference_price": ref_price,
        "equity_usd": body.equity_usd,
        "risk_pct": body.risk_pct,
        "stop_loss_pips": body.stop_loss_pips,
        "take_profit_pips": body.take_profit_pips,
        "risk_reward_ratio": rr,
        "recommended_lots": result.lots,
        "recommended_units": result.units,
        "effective_lot_mode": result.effective_lot_mode.value,
        "pip_value_usd": pip_val_position,
        "estimated_risk_usd": result.risk_usd,
        "estimated_risk_pct": result.risk_pct,
        "estimated_reward_usd": potential_reward_usd,
        "required_margin_usd": result.notional_exposure_usd,
        "guidance": result.guidance,
    }


@router.get("/subscriptions/plans")
def public_subscription_plans() -> dict[str, Any]:
    """Return the 4 configurable CYRVANTA SaaS subscription tiers."""
    return {
        "billing_active": False,
        "plans": list_plans(),
    }


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(
    body: RegisterRequest,
    request: Request,
    background_tasks: BackgroundTasks,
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
    if settings.app_env != "test" and settings.smtp_host.strip():
        disp = NotificationDispatcher(settings)
        background_tasks.add_task(
            disp.send_email_smtp,
            to_email=user.email,
            subject="Verify your CYRVANTA trading account",
            body=(
                f"Welcome to CYRVANTA, {user.full_name}.\n\n"
                f"Your email verification token:\n{raw_verify_token}\n\n"
                "This token expires in 24 hours."
            ),
        )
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


@router.post("/auth/resend-verification")
def resend_email_verification(
    background_tasks: BackgroundTasks,
    user: UserModel = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Generate a fresh email verification token for an unverified user account."""
    if user.email_verified:
        return {"email_verified": True, "sent": False, "message": "Email is already verified."}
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
    if settings.app_env != "test" and settings.smtp_host.strip():
        disp = NotificationDispatcher(settings)
        background_tasks.add_task(
            disp.send_email_smtp,
            to_email=user.email,
            subject="Verify your CYRVANTA trading account",
            body=(
                f"Hello {user.full_name},\n\n"
                f"Your fresh email verification token:\n{raw_verify_token}\n\n"
                "This token expires in 24 hours."
            ),
        )
    payload: dict[str, Any] = {"email_verified": False, "sent": True}
    if settings.app_env in ("development", "test"):
        payload["dev_verification_token"] = raw_verify_token
    return payload


@router.post("/auth/password-reset/request")
def request_password_reset(
    body: PasswordResetRequest,
    background_tasks: BackgroundTasks,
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
        if settings.app_env != "test" and settings.smtp_host.strip():
            disp = NotificationDispatcher(settings)
            background_tasks.add_task(
                disp.send_email_smtp,
                to_email=user.email,
                subject="CYRVANTA Password Reset Token",
                body=(
                    "A password reset was requested for your CYRVANTA account.\n\n"
                    f"Single-use reset token:\n{raw_tok}\n\n"
                    "Expires in 30 minutes. All active sessions will be revoked upon reset."
                ),
            )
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


_REFRESH_COOKIE_NAME = "cyrvanta_refresh_token"
_CSRF_COOKIE_NAME = "cyrvanta_csrf_token"


def _set_auth_cookies(
    response: Response,
    *,
    refresh_token: str,
    settings: Settings,
) -> str:
    csrf_token = secrets.token_urlsafe(24)
    secure_cookie = settings.app_env == "production"
    max_age = int(settings.refresh_token_expire_days * 86400)
    response.set_cookie(
        key=_REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=secure_cookie,
        samesite="lax",
        max_age=max_age,
        path="/api/v1/auth",
    )
    response.set_cookie(
        key=_CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=secure_cookie,
        samesite="lax",
        max_age=max_age,
        path="/",
    )
    return csrf_token


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key=_REFRESH_COOKIE_NAME, path="/api/v1/auth")
    response.delete_cookie(key=_CSRF_COOKIE_NAME, path="/")


@router.post("/auth/login", response_model=TokenResponse)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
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
        if not verify_totp(secret, body.mfa_code, replay_key=f"login:{user.id}"):
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= settings.max_failed_login_attempts:
                user.locked_until = utc_now() + timedelta(minutes=settings.login_lockout_minutes)
            db.commit()
            record_security_audit(
                db,
                action="user.login.mfa_failed",
                resource=f"user:{user.id}",
                outcome="denied",
                user_id=user.id,
                ip_address=ip,
                details={"failed_attempts": user.failed_login_attempts},
            )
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
        token_version=1,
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
        token_version=session.token_version,
    )
    refresh = create_jwt_token(
        subject=user.id,
        role=user.role,
        token_type="refresh",  # noqa: S106
        settings=settings,
        expires_delta=timedelta(days=settings.refresh_token_expire_days),
        session_id=session.id,
        token_version=session.token_version,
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
    _set_auth_cookies(response, refresh_token=refresh, settings=settings)
    return TokenResponse(
        access_token=access,
        refresh_token=refresh,
        expires_in_seconds=settings.access_token_expire_minutes * 60,
        session_id=session.id,
    )


@router.post("/auth/refresh", response_model=TokenResponse)
def refresh_access_token(
    request: Request,
    response: Response,
    body: RefreshTokenRequest | None = None,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> TokenResponse:
    """Rotate JWT access & refresh tokens with HttpOnly cookie + CSRF double-submit verification."""
    raw_refresh = (body.refresh_token if body and body.refresh_token else "").strip()
    if not raw_refresh:
        raw_refresh = (request.cookies.get(_REFRESH_COOKIE_NAME) or "").strip()
        if not raw_refresh:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing refresh token.",
            )
        cookie_csrf = (request.cookies.get(_CSRF_COOKIE_NAME) or "").strip()
        header_csrf = (request.headers.get("X-CSRF-Token") or "").strip()
        if not cookie_csrf or not header_csrf or not hmac.compare_digest(cookie_csrf, header_csrf):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid or missing CSRF token for cookie refresh.",
            )
    payload = decode_jwt_token(raw_refresh, settings=settings, expected_type="refresh")
    user_id = str(payload.get("sub", ""))
    session_id = payload.get("jti") or payload.get("sid")
    user = db.get(UserModel, user_id)
    if user is None or not user.is_active or user.account_status != "active":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh account.")

    next_version = 1
    if session_id:
        sess = db.get(UserSessionModel, str(session_id))
        if (
            sess is None
            or sess.user_id != user.id
            or sess.revoked
            or ensure_utc(sess.expires_at) <= utc_now()
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been revoked or expired."
            )
        token_tv = payload.get("tv")
        if token_tv is not None and int(token_tv) != int(sess.token_version):
            # Refresh-token reuse detected: revoke entire session immediately (OWASP ASVS)
            sess.revoked = True
            db.commit()
            record_security_audit(
                db,
                action="user.token.refresh_reuse_detected",
                resource=f"session:{sess.id}",
                outcome="revoked",
                user_id=user.id,
                ip_address=request.client.host if request.client else None,
                details={"presented_tv": token_tv, "expected_tv": sess.token_version},
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token replay detected; session has been revoked.",
            )
        sess.token_version = int(sess.token_version) + 1
        next_version = sess.token_version
        sess.expires_at = utc_now() + timedelta(days=settings.refresh_token_expire_days)
        db.commit()

    new_access = create_jwt_token(
        subject=user.id,
        role=user.role,
        token_type="access",  # noqa: S106
        settings=settings,
        expires_delta=timedelta(minutes=settings.access_token_expire_minutes),
        session_id=str(session_id) if session_id else None,
        token_version=next_version,
    )
    new_refresh = create_jwt_token(
        subject=user.id,
        role=user.role,
        token_type="refresh",  # noqa: S106
        settings=settings,
        expires_delta=timedelta(days=settings.refresh_token_expire_days),
        session_id=str(session_id) if session_id else None,
        token_version=next_version,
    )
    record_security_audit(
        db,
        action="user.token.refresh",
        resource=f"user:{user.id}",
        outcome="success",
        user_id=user.id,
        ip_address=request.client.host if request.client else None,
        details={"session_id": session_id},
    )
    _set_auth_cookies(response, refresh_token=new_refresh, settings=settings)
    return TokenResponse(
        access_token=new_access,
        refresh_token=new_refresh,
        expires_in_seconds=settings.access_token_expire_minutes * 60,
        session_id=str(session_id) if session_id else None,
    )


@router.post("/auth/logout")
def logout(
    response: Response,
    ctx: tuple[UserModel, str | None] = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    _clear_auth_cookies(response)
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
    if user.mfa_enabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "MFA is already enabled. Disable existing MFA with a valid TOTP code before re-provisioning."
            ),
        )
    secret = generate_totp_secret()
    cipher = CredentialCipher(settings.encryption_key)
    user.mfa_secret_encrypted = cipher.encrypt_dict({"secret": secret})
    db.commit()
    return {
        "mfa_enabled": user.mfa_enabled,
        "provisioning_uri": build_otpauth_uri(secret, user.email),
        "manual_secret": secret,
        "instructions": (
            "Scan URI with an authenticator app and call /api/v1/auth/mfa/enable with a 6-digit code."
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
    if body.trading_environment == TradingEnvironment.LIVE and not settings.allow_live_trading:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Live workspaces require CYRVANTA_ALLOW_LIVE_TRADING=true in .env.",
        )
    ws = WorkspaceModel(
        name=body.name.strip(),
        owner_id=user.id,
        autonomy_mode=body.autonomy_mode.value,
        trading_environment=body.trading_environment.value,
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


@router.put("/workspaces/{workspace_id}/environment", response_model=WorkspaceResponse)
def update_workspace_environment(
    body: WorkspaceEnvironmentUpdateRequest,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> WorkspaceResponse:
    """Switch workspace between isolated DEMO sandbox and verified LIVE execution mode."""
    target_env = body.trading_environment
    runtime_mgr = request.app.state.runtime_manager
    rt = runtime_mgr.get_or_create(workspace, workspace.risk_config, db=db)

    active_conn: BrokerConnectionModel | None = None
    if target_env == TradingEnvironment.LIVE:
        if (
            settings.app_env == "production"
            and settings.require_verified_email_for_live
            and not user.email_verified
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Email verification is required in production before unlocking LIVE trading. "
                    "Verify your email address via Account / resend-verification."
                ),
            )
        if not settings.allow_live_trading:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Live trading is disabled on this server. Set CYRVANTA_ALLOW_LIVE_TRADING=true "
                    "in .env and restart the backend to enable Live accounts."
                ),
            )
        if not body.confirm_live_capital_risk:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Explicit live-capital risk confirmation (confirm_live_capital_risk=true) is required."
                ),
            )
        if getattr(workspace, "operating_mode", "paper_demo") == "external_client_managed" and (
            not settings.legal_counsel_approved or user.kyc_status != "verified"
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "External client capital execution requires legal counsel authorization "
                    "and verified KYC/regulatory licensing (e.g. CMA / FCA / SEC)."
                ),
            )
        active_conn = db.scalar(
            select(BrokerConnectionModel).where(
                BrokerConnectionModel.workspace_id == workspace.id,
                BrokerConnectionModel.is_active.is_(True),
                BrokerConnectionModel.environment == TradingEnvironment.LIVE.value,
            )
        )
        if active_conn is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "No active LIVE broker connection found. Add and activate a LIVE broker "
                    "connection in Settings -> Brokers before switching this workspace to LIVE."
                ),
            )
    else:
        active_conn = db.scalar(
            select(BrokerConnectionModel).where(
                BrokerConnectionModel.workspace_id == workspace.id,
                BrokerConnectionModel.is_active.is_(True),
                BrokerConnectionModel.environment == TradingEnvironment.DEMO.value,
            )
        )

    # Disarm autonomous bot during environment transitions as a fail-safe
    with rt.lock:
        rt.bot_orchestrator.config.enabled = False
        rt.bot_orchestrator.environment = target_env

    workspace.trading_environment = target_env.value
    db.commit()
    db.refresh(workspace)

    runtime_mgr.apply_broker_connection(active_conn, rt, workspace_env=target_env, db=db)

    record_security_audit(
        db,
        action="workspace.environment.update",
        resource=f"workspace:{workspace.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        ip_address=request.client.host if request.client else None,
        details={"trading_environment": workspace.trading_environment},
    )
    return WorkspaceResponse.model_validate(workspace)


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
            detail=(
                "Live broker connections are disabled. Set CYRVANTA_ALLOW_LIVE_TRADING=true "
                "in .env to link Live accounts."
            ),
        )
    if body.environment == TradingEnvironment.LIVE and body.broker_type.endswith("_demo"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Broker adapter '{body.broker_type}' is a Demo preset and cannot be registered "
                "under LIVE environment."
            ),
        )
    if body.broker_type != "simulated_demo":
        creds = body.credentials or {}
        acct_id = str(
            creds.get("mt5_login") or creds.get("account_id") or creds.get("login") or ""
        ).strip()
        secret = str(
            creds.get("mt5_password")
            or creds.get("password")
            or creds.get("access_token")
            or creds.get("auth_token")
            or creds.get("bridge_api_key")
            or ""
        ).strip()
        if body.broker_type in (MT5_BRIDGE_TYPES | CLOUD_MT5_TYPES | OANDA_TYPES):
            if not acct_id or not secret:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Broker '{body.broker_type}' ({body.environment.value.upper()}) requires "
                        "user-supplied Account / Login ID AND Password / API Token."
                    ),
                )
        elif body.broker_type in ("ctrader_demo", "ctrader_live") and not secret:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="cTrader requires an OAuth access token or bridge API key.",
            )
        elif body.broker_type == "ibkr_paper" and not str(creds.get("bridge_url") or acct_id).strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="IBKR Paper requires a Client Portal Gateway URL or Account ID.",
            )

    cipher = CredentialCipher(settings.encryption_key)
    encrypted = cipher.encrypt_dict(body.credentials)

    existing = db.scalars(
        select(BrokerConnectionModel).where(BrokerConnectionModel.workspace_id == workspace.id)
    ).all()
    for prev in existing:
        prev.is_active = False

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

    rt = request.app.state.runtime_manager.get_or_create(workspace, workspace.risk_config, db=db)
    request.app.state.runtime_manager.apply_broker_connection(
        conn,
        rt,
        workspace_env=TradingEnvironment(workspace.trading_environment),
        db=db,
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
    return _build_broker_response(conn, settings)


@router.get(
    "/workspaces/{workspace_id}/brokers",
    response_model=list[BrokerConnectionResponse],
)
def list_broker_connections(
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> list[BrokerConnectionResponse]:
    rows = db.scalars(
        select(BrokerConnectionModel).where(BrokerConnectionModel.workspace_id == workspace.id)
    ).all()
    return [_build_broker_response(r, settings) for r in rows]


@router.post("/workspaces/{workspace_id}/brokers/{connection_id}/test")
def test_broker_connection(
    connection_id: str,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Honestly test connectivity & demo-mode compliance for a stored broker connection."""
    conn = db.get(BrokerConnectionModel, connection_id)
    if conn is None or conn.workspace_id != workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Broker connection not found.")

    started = time.perf_counter()
    reachable = False
    conn_env = TradingEnvironment(conn.environment)
    demo_verified = conn_env == TradingEnvironment.DEMO
    demo_only_for_test = demo_verified or (not settings.allow_live_trading)
    symbols_detected = 0
    message = ""

    if conn.broker_type == "simulated_demo":
        rt = request.app.state.runtime_manager.get_or_create(workspace, workspace.risk_config)
        reachable = rt.broker.health_check()
        symbols_detected = len(rt.symbol_mapper.list_instruments(only_available=True))
        message = (
            f"Simulated Demo Broker verified ({symbols_detected} instruments, demo-only enforced)."
            if reachable
            else "Simulated Demo Broker reported unhealthy."
        )
    elif conn.broker_type in CLOUD_MT5_TYPES:
        cipher = CredentialCipher(settings.encryption_key)
        creds = cipher.decrypt_dict(conn.encrypted_credentials)
        gateway_url = str(
            creds.get("bridge_url") or settings.cloud_mt5_gateway_url
        ).strip()
        account_id = str(
            creds.get("mt5_login") or creds.get("account_id") or settings.cloud_mt5_account_id
        ).strip()
        auth_tok = str(
            creds.get("bridge_api_key") or creds.get("mt5_password") or settings.cloud_mt5_auth_token
        ).strip()
        cloud = CloudMT5BridgeAdapter(
            gateway_url=gateway_url,
            account_id=account_id,
            auth_token=auth_tok,
            environment=conn_env,
            demo_only_enforced=demo_only_for_test,
        )
        probe = cloud.verify_connection()
        reachable = bool(probe.get("reachable"))
        demo_verified = bool(probe.get("demo_verified")) if demo_only_for_test else False
        message = str(probe.get("detail") or "Cloud MT5 Gateway probe finished.")
    elif conn.broker_type in MT5_BRIDGE_TYPES:
        cipher = CredentialCipher(settings.encryption_key)
        creds = cipher.decrypt_dict(conn.encrypted_credentials)
        bridge_url = str(creds.get("bridge_url") or settings.mt5_bridge_url or "").strip()
        bridge_api_key = str(creds.get("bridge_api_key") or settings.mt5_bridge_api_key or "").strip()
        broker_label = (
            conn.broker_type.replace("_demo", "")
            .replace("_live", "")
            .replace("_mt5", "")
            .replace("_", " ")
            .upper()
        )
        env_label = "Live" if conn_env == TradingEnvironment.LIVE else "Demo"
        if not bridge_url:
            message = f"No Windows MT5 Bridge URL configured for {broker_label} {env_label}."
        else:
            client = MT5BridgeClient(
                base_url=bridge_url,
                api_key=bridge_api_key,
                timeout_seconds=3.0,
                environment=conn_env,
                demo_only_enforced=demo_only_for_test,
            )
            mt5_login_val = str(creds.get("mt5_login") or "").strip()
            mt5_pass_val = str(creds.get("mt5_password") or "").strip()
            if mt5_login_val.isdigit() and mt5_pass_val and conn.server_name:
                try:
                    client.connect_account(
                        login=int(mt5_login_val),
                        password=mt5_pass_val,
                        server=conn.server_name,
                    )
                except Exception as exc:
                    logger.debug("Optional MT5 /connect skipped while probing bridge: %s", exc)
            reachable = client.health_check(force=True)
            message = (
                f"{broker_label} MT5 {env_label} Bridge at {bridge_url} responded healthy "
                f"(Server: {conn.server_name})."
                if reachable
                else (
                    f"{broker_label} {env_label} credentials saved & encrypted (Server: {conn.server_name}). "
                    f"MT5 Bridge at {bridge_url} is offline — on Ubuntu run `./scripts/ubuntu_mt5_docker.sh` "
                    "(or on Windows run `scripts/start_mt5_bridge.bat`) to stream real MT5 fills."
                )
            )
    elif conn.broker_type in OANDA_TYPES:
        cipher = CredentialCipher(settings.encryption_key)
        creds = cipher.decrypt_dict(conn.encrypted_credentials)
        acct_id = str(creds.get("mt5_login") or creds.get("account_id") or "").strip()
        tok = str(creds.get("mt5_password") or creds.get("access_token") or "").strip()
        base_url = str(creds.get("bridge_url") or "").strip() or None
        if not acct_id or not tok:
            message = f"Provide OANDA {conn_env.value.upper()} Account ID and API token to test connectivity."
        else:
            oanda = OandaV20DemoAdapter(
                account_id=acct_id,
                access_token=tok,
                environment=conn_env,
                base_url=base_url,
                demo_only_enforced=demo_only_for_test,
            )
            reachable = oanda.health_check()
            message = (
                f"OANDA v20 ({conn_env.value.upper()}) API verified reachable."
                if reachable
                else f"OANDA v20 {conn_env.value.upper()} API unreachable or token rejected."
            )
    elif conn.broker_type == "ctrader_demo":
        cipher = CredentialCipher(settings.encryption_key)
        creds = cipher.decrypt_dict(conn.encrypted_credentials)
        ct = CTraderOpenApiAdapter(
            gateway_url=str(creds.get("bridge_url") or "https://demo.ctraderapi.com"),
            access_token=str(creds.get("bridge_api_key") or creds.get("access_token") or ""),
        )
        reachable = ct.health_check()
        message = (
            "cTrader Open API Demo gateway reachable."
            if reachable
            else "cTrader Open API Demo gateway requires valid OAuth token & network access."
        )
    elif conn.broker_type == "ibkr_paper":
        from urllib.parse import urlparse

        from shared.utilities.network_security import is_exact_loopback_host, validate_outbound_broker_url

        cipher = CredentialCipher(settings.encryption_key)
        creds = cipher.decrypt_dict(conn.encrypted_credentials)
        gw_url = validate_outbound_broker_url(
            str(creds.get("bridge_url") or "https://127.0.0.1:5000/v1/api"),
            allow_loopback=True,
            require_https_for_remote=True,
        )
        gw_host = urlparse(gw_url).hostname
        ib = InteractiveBrokersClientPortalAdapter(
            gateway_url=gw_url,
            verify_ssl=bool(creds.get("verify_ssl", False)) if is_exact_loopback_host(gw_host) else True,
        )
        reachable = ib.health_check()
        message = (
            "IBKR Client Portal Paper Gateway authenticated."
            if reachable
            else "IBKR Client Portal Paper Gateway is offline or unauthenticated on configured URL."
        )
    else:
        message = f"Unsupported broker adapter '{conn.broker_type}'."

    latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
    record_security_audit(
        db,
        action="broker.connection.test",
        resource=f"broker_connection:{conn.id}",
        outcome="success" if reachable else "failed",
        user_id=user.id,
        workspace_id=workspace.id,
        details={"broker_type": conn.broker_type, "reachable": reachable, "latency_ms": latency_ms},
    )
    return {
        "connection_id": conn.id,
        "broker_type": conn.broker_type,
        "environment": conn.environment,
        "demo_verified": demo_verified,
        "live_verified": conn_env == TradingEnvironment.LIVE and reachable and settings.allow_live_trading,
        "reachable": reachable,
        "latency_ms": latency_ms,
        "symbols_detected": symbols_detected,
        "message": message,
    }


@router.put(
    "/workspaces/{workspace_id}/brokers/{connection_id}/activate",
    response_model=BrokerConnectionResponse,
)
def activate_broker_connection(
    connection_id: str,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> BrokerConnectionResponse:
    """Activate a stored broker connection and bind its adapter onto the workspace runtime."""
    rows = db.scalars(
        select(BrokerConnectionModel).where(BrokerConnectionModel.workspace_id == workspace.id)
    ).all()
    target = next((r for r in rows if r.id == connection_id), None)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Broker connection not found.")
    if target.environment != TradingEnvironment.DEMO.value and not settings.allow_live_trading:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Live broker activation is disabled. Set CYRVANTA_ALLOW_LIVE_TRADING=true in .env.",
        )

    for r in rows:
        r.is_active = r.id == target.id
    if (
        target.environment == TradingEnvironment.DEMO.value
        and workspace.trading_environment == TradingEnvironment.LIVE.value
    ):
        workspace.trading_environment = TradingEnvironment.DEMO.value
    db.commit()
    db.refresh(target)
    db.refresh(workspace)

    runtime_mgr = request.app.state.runtime_manager
    rt = runtime_mgr.get_or_create(workspace, workspace.risk_config, db=db)
    if target.environment == TradingEnvironment.DEMO.value:
        with rt.lock:
            rt.bot_orchestrator.config.enabled = False
    runtime_mgr.apply_broker_connection(
        target,
        rt,
        workspace_env=TradingEnvironment(workspace.trading_environment),
        db=db,
    )
    try:
        cipher = CredentialCipher(settings.encryption_key)
        creds = cipher.decrypt_dict(target.encrypted_credentials)
        patch: dict[str, Any] = {}
        if "magic_number" in creds:
            patch["magic_number"] = int(creds["magic_number"])
        if "max_slippage_pips" in creds:
            patch["max_slippage_pips"] = float(creds["max_slippage_pips"])
        if patch:
            rt.bot_orchestrator.update_config(patch)
    except Exception as exc:
        logger.debug("Skipping optional broker bot config sync: %s", exc)

    record_security_audit(
        db,
        action="broker.connection.activate",
        resource=f"broker_connection:{target.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details={
            "broker_type": target.broker_type,
            "account_label": target.account_label,
            "environment": target.environment,
        },
    )
    return _build_broker_response(target, settings)


@router.delete("/workspaces/{workspace_id}/brokers/{connection_id}")
def delete_broker_connection(
    connection_id: str,
    request: Request,
    workspace: WorkspaceModel = Depends(get_authorized_workspace),
    user: UserModel = Depends(require_roles(UserRole.TRADER, UserRole.ADMIN)),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Delete a stored broker connection and purge its encrypted credentials."""
    conn = db.get(BrokerConnectionModel, connection_id)
    if conn is None or conn.workspace_id != workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Broker connection not found.")
    broker_type = conn.broker_type
    was_active = conn.is_active
    db.delete(conn)
    db.commit()

    runtime_mgr = request.app.state.runtime_manager
    rt = runtime_mgr.get_or_create(workspace, workspace.risk_config, db=db)
    if rt.active_broker_connection_id == connection_id or was_active:
        if workspace.trading_environment == TradingEnvironment.LIVE.value:
            # Disarm & revert live workspace back to safe DEMO isolation when active live broker removed
            with rt.lock:
                rt.bot_orchestrator.config.enabled = False
            workspace.trading_environment = TradingEnvironment.DEMO.value
            db.commit()
        runtime_mgr.apply_broker_connection(None, rt, workspace_env=TradingEnvironment.DEMO, db=db)

    record_security_audit(
        db,
        action="broker.connection.delete",
        resource=f"broker_connection:{connection_id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        details={"broker_type": broker_type},
    )
    return {"deleted": True, "connection_id": connection_id}


# --- GOOGLE OAUTH 2.0 ("CONTINUE WITH GOOGLE") ---


def _sign_oauth_state(secret_key: str, nonce: str, ts: int) -> str:
    payload = f"{nonce}.{ts}"
    sig = hmac.new(secret_key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
    return f"{payload}.{sig}"


_CONSUMED_OAUTH_NONCES: dict[str, int] = {}


def _verify_oauth_state(secret_key: str, state: str, max_age_seconds: int = 600) -> bool:
    parts = state.split(".")
    if len(parts) != 3:
        return False
    nonce, ts_str, sig = parts
    try:
        ts = int(ts_str)
    except ValueError:
        return False
    now_i = int(time.time())
    if abs(now_i - ts) > max_age_seconds:
        return False
    expected = _sign_oauth_state(secret_key, nonce, ts)
    if not hmac.compare_digest(expected, state):
        return False
    # Single-use nonce check prevents OAuth state replay
    if nonce in _CONSUMED_OAUTH_NONCES:
        return False
    if len(_CONSUMED_OAUTH_NONCES) > 5000:
        cutoff = now_i - max_age_seconds
        for k in [nk for nk, nts in _CONSUMED_OAUTH_NONCES.items() if nts < cutoff]:
            _CONSUMED_OAUTH_NONCES.pop(k, None)
    _CONSUMED_OAUTH_NONCES[nonce] = now_i
    return True


def _issue_tokens_for_google_profile(
    *,
    db: Session,
    settings: Settings,
    email: str,
    full_name: str,
    ip: str | None,
    device_label: str = "Google Sign-In",
) -> TokenResponse:
    norm_email = email.strip().lower()
    user = db.scalar(select(UserModel).where(UserModel.email == norm_email))
    if user is None:
        random_pw = f"GAuth!{secrets.token_urlsafe(24)}"
        user, _ = create_user_with_default_workspace(
            db,
            email=norm_email,
            password=random_pw,
            full_name=full_name or norm_email.split("@")[0].title(),
            workspace_name="Google Demo Trading Desk",
            settings=settings,
            country_code="US",
            age=25,
            accept_required_policies=True,
        )
        user.email_verified = True
        db.commit()
    elif not user.is_active or user.account_status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Account status '{user.account_status}' cannot sign in.",
        )
    elif user.mfa_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Accounts with MFA enabled must complete TOTP verification via /api/v1/auth/login.",
        )
    elif user.locked_until is not None and ensure_utc(user.locked_until) > utc_now():
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Account is temporarily locked due to failed login attempts.",
        )
    else:
        user.email_verified = True
        user.failed_login_attempts = 0
        user.locked_until = None

    refresh_exp = utc_now() + timedelta(days=settings.refresh_token_expire_days)
    session = UserSessionModel(
        user_id=user.id,
        device_label=device_label,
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
        action="user.login.google_oauth",
        resource=f"user:{user.id}",
        outcome="success",
        user_id=user.id,
        ip_address=ip,
    )
    return TokenResponse(
        access_token=access,
        refresh_token=refresh,
        expires_in_seconds=settings.access_token_expire_minutes * 60,
        session_id=session.id,
    )


@router.get("/auth/oauth/google/status")
def google_oauth_status(settings: Settings = Depends(get_app_settings)) -> dict[str, Any]:
    """Report whether Google OAuth 2.0 credentials are configured in backend .env (never leaks secrets)."""
    client_id_set = bool(settings.google_oauth_client_id.strip())
    secret_set = bool(settings.google_oauth_client_secret.strip())
    return {
        "provider": "google",
        "enabled": client_id_set and secret_set,
        "configured": client_id_set and secret_set,
        "client_id_present": client_id_set,
        "client_secret_present": secret_set,
        "redirect_uri": settings.google_oauth_redirect_uri,
        "required_env_vars": [
            "CYRVANTA_GOOGLE_OAUTH_CLIENT_ID",
            "CYRVANTA_GOOGLE_OAUTH_CLIENT_SECRET",
            "CYRVANTA_GOOGLE_OAUTH_REDIRECT_URI",
        ],
    }


@router.get("/auth/oauth/google/start")
def google_oauth_start(settings: Settings = Depends(get_app_settings)) -> dict[str, Any]:
    """Generate a signed CSRF-protected Google OAuth 2.0 authorization URL."""
    client_id = settings.google_oauth_client_id.strip()
    client_secret = settings.google_oauth_client_secret.strip()
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Google Sign-In is not configured yet. Add CYRVANTA_GOOGLE_OAUTH_CLIENT_ID and "
                "CYRVANTA_GOOGLE_OAUTH_CLIENT_SECRET to your backend .env file and restart the API."
            ),
        )
    state = _sign_oauth_state(settings.jwt_secret_key, secrets.token_urlsafe(16), int(time.time()))
    params = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": settings.google_oauth_redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "access_type": "offline",
            "prompt": "select_account",
            "state": state,
        }
    )
    return {
        "authorization_url": f"https://accounts.google.com/o/oauth2/v2/auth?{params}",
        "state": state,
    }


@router.get("/auth/oauth/google/callback")
def google_oauth_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> RedirectResponse:
    """Exchange Google OAuth authorization code for verified user identity and redirect to frontend."""
    cb_base = f"{settings.frontend_url.rstrip('/')}/auth/callback"
    if error:
        return RedirectResponse(f"{cb_base}?error={error}", status_code=302)
    if not code or not state or not _verify_oauth_state(settings.jwt_secret_key, state):
        return RedirectResponse(f"{cb_base}?error=invalid_oauth_state", status_code=302)
    if not settings.google_oauth_client_id or not settings.google_oauth_client_secret:
        return RedirectResponse(f"{cb_base}?error=google_oauth_not_configured", status_code=302)

    try:
        with httpx.Client(timeout=10.0) as client:
            tok_resp = client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.google_oauth_client_id.strip(),
                    "client_secret": settings.google_oauth_client_secret.strip(),
                    "redirect_uri": settings.google_oauth_redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            if tok_resp.status_code != 200:
                return RedirectResponse(f"{cb_base}?error=token_exchange_failed", status_code=302)
            google_access = str(tok_resp.json().get("access_token") or "")
            prof_resp = client.get(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": f"Bearer {google_access}"},
            )
            if prof_resp.status_code != 200:
                return RedirectResponse(f"{cb_base}?error=profile_fetch_failed", status_code=302)
            prof = prof_resp.json()
            email = str(prof.get("email") or "").strip().lower()
            if not email or not prof.get("email_verified", False):
                return RedirectResponse(f"{cb_base}?error=unverified_google_email", status_code=302)
            full_name = str(prof.get("name") or email.split("@")[0]).strip()
    except Exception:
        return RedirectResponse(f"{cb_base}?error=google_network_error", status_code=302)

    ip = request.client.host if request.client else None
    tokens = _issue_tokens_for_google_profile(
        db=db,
        settings=settings,
        email=email,
        full_name=full_name,
        ip=ip,
        device_label="Google OAuth 2.0",
    )
    # Use URL fragment (#) so JWT tokens never enter server access logs or HTTP Referer headers
    frag = urlencode({"access_token": tokens.access_token, "refresh_token": tokens.refresh_token})
    return RedirectResponse(f"{cb_base}#{frag}", status_code=302)


@router.post("/auth/oauth/google/token", response_model=TokenResponse)
def google_oauth_id_token_login(
    body: GoogleIdTokenLoginRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> TokenResponse:
    """Verify a Google ID token directly (for Google Identity Services one-tap/button flows)."""
    client_id = settings.google_oauth_client_id.strip()
    if not client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="CYRVANTA_GOOGLE_OAUTH_CLIENT_ID is not configured on the backend.",
        )
    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"id_token": body.id_token},
            )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to reach Google token verification service.",
        ) from exc

    if resp.status_code != 200:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Google ID token.")
    data = resp.json()
    if str(data.get("aud", "")) != client_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google ID token audience does not match this CYRVANTA application.",
        )
    email = str(data.get("email") or "").strip().lower()
    if not email or str(data.get("email_verified", "")).lower() != "true":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google account email must be verified.",
        )
    ip = request.client.host if request.client else None
    return _issue_tokens_for_google_profile(
        db=db,
        settings=settings,
        email=email,
        full_name=str(data.get("name") or email.split("@")[0]),
        ip=ip,
        device_label=body.device_label,
    )
