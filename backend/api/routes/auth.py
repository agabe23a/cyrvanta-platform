"""Authentication, workspace provisioning, and encrypted broker connection endpoints."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.dependencies import (
    get_app_settings,
    get_authorized_workspace,
    get_current_user,
    get_db_session,
    record_security_audit,
    require_roles,
)
from backend.authentication.security import create_jwt_token, verify_password
from backend.config import Settings
from backend.database.models import (
    BrokerConnectionModel,
    RiskConfigModel,
    UserModel,
    WorkspaceModel,
)
from backend.users.service import create_user_with_default_workspace
from shared.constants.markets import TradingEnvironment, UserRole
from shared.schemas.auth import (
    BrokerConnectionCreateRequest,
    BrokerConnectionResponse,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
    WorkspaceCreateRequest,
    WorkspaceResponse,
)
from shared.utilities.crypto import CredentialCipher

router = APIRouter(prefix="/api/v1", tags=["Auth & Workspaces"])


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(
    body: RegisterRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, object]:
    try:
        user, workspace = create_user_with_default_workspace(
            db,
            email=body.email,
            full_name=body.full_name,
            password=body.password,
            workspace_name=body.workspace_name,
            settings=settings,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    record_security_audit(
        db,
        action="user.register",
        resource=f"user:{user.id}",
        outcome="success",
        user_id=user.id,
        workspace_id=workspace.id,
        ip_address=request.client.host if request.client else None,
    )
    return {
        "user": UserResponse.model_validate(user).model_dump(mode="json"),
        "workspace": WorkspaceResponse.model_validate(workspace).model_dump(mode="json"),
    }


@router.post("/auth/login", response_model=TokenResponse)
def login(
    body: LoginRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> TokenResponse:
    email = body.email.strip().lower()
    user = db.scalar(select(UserModel).where(UserModel.email == email))
    if user is None or not verify_password(body.password, user.password_hash):
        record_security_audit(
            db,
            action="user.login",
            resource=f"email:{email}",
            outcome="failed",
            ip_address=request.client.host if request.client else None,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    access = create_jwt_token(
        subject=user.id,
        role=user.role,
        token_type="access",  # noqa: S106
        settings=settings,
        expires_delta=timedelta(minutes=settings.access_token_expire_minutes),
    )
    refresh = create_jwt_token(
        subject=user.id,
        role=user.role,
        token_type="refresh",  # noqa: S106
        settings=settings,
        expires_delta=timedelta(days=settings.refresh_token_expire_days),
    )
    record_security_audit(
        db,
        action="user.login",
        resource=f"user:{user.id}",
        outcome="success",
        user_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    return TokenResponse(
        access_token=access,
        refresh_token=refresh,
        expires_in_seconds=settings.access_token_expire_minutes * 60,
    )


@router.get("/auth/me", response_model=UserResponse)
def me(user: UserModel = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(user)


@router.get("/workspaces", response_model=list[WorkspaceResponse])
def list_workspaces(
    user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[WorkspaceResponse]:
    stmt = select(WorkspaceModel)
    if user.role != UserRole.ADMIN.value:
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
        subscription_tier="starter",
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
