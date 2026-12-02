"""Authentication, workspace, and broker connection Pydantic schemas."""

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


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in_seconds: int


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: EmailStr
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime


class WorkspaceCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    autonomy_mode: AutonomyMode = AutonomyMode.ASSISTED


class WorkspaceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    owner_id: str
    autonomy_mode: AutonomyMode
    trading_environment: TradingEnvironment
    subscription_tier: str
    created_at: datetime


class BrokerConnectionCreateRequest(BaseModel):
    broker_type: str = Field(pattern="^(simulated_demo|mt5_bridge)$")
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
    created_at: datetime
