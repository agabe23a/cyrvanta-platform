"""Authentication, IAM, MFA, sessions, legal consent, workspace, and broker Pydantic schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from shared.constants.markets import AutonomyMode, TradingEnvironment, UserRole


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=10, max_length=128)
    workspace_name: str = Field(default="Primary Demo Workspace", min_length=2, max_length=120)
    country_code: str = Field(default="US", min_length=2, max_length=3)
    age: int = Field(default=21, ge=1, le=120)
    accept_required_policies: bool = True
    accepted_consents: dict[str, str] | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    mfa_code: str | None = Field(default=None, min_length=6, max_length=8)
    device_label: str = Field(default="Web Client", max_length=160)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in_seconds: int
    session_id: str | None = None


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: EmailStr
    full_name: str
    role: UserRole
    is_active: bool
    email_verified: bool = False
    account_status: str = "active"
    country_code: str = "US"
    kyc_status: str = "not_required_demo"
    mfa_enabled: bool = False
    created_at: datetime


class EmailVerifyRequest(BaseModel):
    token: str = Field(min_length=10, max_length=256)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirmRequest(BaseModel):
    token: str = Field(min_length=10, max_length=256)
    new_password: str = Field(min_length=10, max_length=128)


class MFACodeRequest(BaseModel):
    code: str = Field(min_length=6, max_length=8)


class SessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    device_label: str
    ip_address: str | None = None
    revoked: bool
    expires_at: datetime
    created_at: datetime


class AccountStatusUpdateRequest(BaseModel):
    account_status: str = Field(pattern="^(active|suspended)$")
    reason: str = Field(min_length=3, max_length=255)


class WorkspaceCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    autonomy_mode: AutonomyMode = AutonomyMode.ASSISTED
    trading_environment: TradingEnvironment = TradingEnvironment.DEMO


class WorkspaceEnvironmentUpdateRequest(BaseModel):
    trading_environment: TradingEnvironment
    confirm_live_capital_risk: bool = False


class WorkspaceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    owner_id: str
    autonomy_mode: AutonomyMode
    trading_environment: TradingEnvironment
    subscription_tier: str
    subscription_status: str = "trialing"
    trial_ends_at: datetime | None = None
    created_at: datetime


class SubscriptionChangeRequest(BaseModel):
    tier_id: str = Field(pattern="^(explorer|professional|advanced|enterprise)$")


class RefreshTokenRequest(BaseModel):
    refresh_token: str | None = Field(default=None, min_length=20, max_length=2048)


class GoogleIdTokenLoginRequest(BaseModel):
    id_token: str = Field(min_length=20, max_length=8192)
    device_label: str = Field(default="Google Sign-In", max_length=120)


class BrokerConnectionCreateRequest(BaseModel):
    broker_type: str = Field(
        pattern=(
            "^(simulated_demo|mt5_bridge|cloud_mt5_demo|cloud_mt5_live|xm_mt5_demo|xm_mt5_live|"
            "hfm_mt5_demo|hfm_mt5_live|pepperstone_demo|pepperstone_live|ic_markets_demo|ic_markets_live|"
            "fp_markets_demo|fp_markets_live|tickmill_demo|tickmill_live|oanda_demo|oanda_live|"
            "ctrader_demo|ctrader_live|ibkr_paper)$"
        )
    )
    account_label: str = Field(min_length=2, max_length=120)
    server_name: str = Field(default="demo-server", min_length=2, max_length=120)
    environment: TradingEnvironment = TradingEnvironment.DEMO
    # Write-only sensitive payload encrypted with Fernet before persistence
    credentials: dict[str, Any] = Field(default_factory=dict)


class BrokerConnectionResponse(BaseModel):
    """Public metadata for a broker connection. Sensitive credentials are NEVER exposed."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    broker_type: str
    account_label: str
    server_name: str
    environment: TradingEnvironment
    is_active: bool
    credentials_configured: bool = True
    login_masked: str | None = None
    bridge_url: str | None = None
    account_lot_mode: str = "mini"
    magic_number: int = 202601
    max_slippage_pips: float = 1.5
    auto_trade_enabled: bool = False
    created_at: datetime
