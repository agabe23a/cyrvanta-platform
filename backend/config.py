"""Validated runtime configuration for the CYRVANTA platform."""

from __future__ import annotations

from functools import lru_cache

from cryptography.fernet import Fernet
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from shared.constants.markets import AutonomyMode, TradingEnvironment
from shared.utilities.exceptions import ConfigurationError

_DEFAULT_DEV_JWT = "cyrvanta-dev-only-jwt-secret-key-change-before-production-0001"
_DEFAULT_DEV_FERNET = Fernet.generate_key().decode("utf-8")


class Settings(BaseSettings):
    """Application settings loaded from environment variables with safety validation."""

    model_config = SettingsConfigDict(
        env_prefix="CYRVANTA_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "CYRVANTA"
    app_version: str = "1.2.1"
    app_env: str = Field(default="development")  # development | test | staging | production
    log_level: str = Field(default="INFO")
    log_format: str = Field(default="json")
    api_host: str = Field(default="127.0.0.1")
    api_port: int = Field(default=8000, ge=1, le=65535)
    cors_origins: str = Field(default="http://localhost:3000,http://127.0.0.1:3000")
    frontend_url: str = Field(default="http://localhost:3000")

    # Trading safety defaults (DEMO ONLY BY DEFAULT)
    trading_environment: TradingEnvironment = Field(default=TradingEnvironment.DEMO)
    allow_live_trading: bool = Field(default=False)
    require_verified_email_for_live: bool = Field(default=True)
    default_autonomy_mode: AutonomyMode = Field(default=AutonomyMode.ASSISTED)
    broker_adapter: str = Field(default="simulated_demo")  # simulated_demo | mt5_bridge

    # Database & Redis
    database_url: str = Field(default="sqlite:///./cyrvanta_dev.db")
    redis_url: str = Field(default="redis://localhost:6379/0")

    # Security
    jwt_secret_key: str = Field(default=_DEFAULT_DEV_JWT)
    jwt_algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=30, ge=5, le=1440)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=90)
    encryption_key: str = Field(default=_DEFAULT_DEV_FERNET)

    # API Rate Limiting
    rate_limit_requests: int = Field(default=300, ge=10, le=10000)
    rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)

    # Deterministic Risk Engine defaults
    risk_max_per_trade_pct: float = Field(default=1.0, gt=0.0, le=5.0)
    risk_max_daily_loss_pct: float = Field(default=3.0, gt=0.0, le=15.0)
    risk_max_drawdown_pct: float = Field(default=10.0, gt=0.0, le=30.0)
    risk_max_exposure_pct: float = Field(default=30.0, gt=0.0, le=100.0)
    risk_max_single_instrument_exposure_pct: float = Field(default=15.0, gt=0.0, le=50.0)
    risk_max_open_positions: int = Field(default=3, ge=1, le=20)
    risk_max_position_lots: float = Field(default=1.0, gt=0.0, le=10.0)
    risk_min_risk_reward: float = Field(default=1.5, ge=1.0, le=10.0)
    risk_max_spread_pips: float = Field(default=3.0, gt=0.0, le=20.0)
    risk_max_data_age_seconds: int = Field(default=60, ge=5, le=600)
    risk_duplicate_cooldown_seconds: int = Field(default=300, ge=0, le=86400)

    # Isolated Windows MT5 Execution Bridge & Cloud MT5 Gateway
    mt5_bridge_url: str = Field(default="http://127.0.0.1:8700")
    mt5_bridge_api_key: str = Field(default="")
    mt5_bridge_timeout_seconds: float = Field(default=10.0, gt=0.5, le=60.0)
    mt5_demo_only_enforced: bool = Field(default=True)
    cloud_mt5_gateway_url: str = Field(default="https://mt-client-api-v1.new-york.agiliumtrade.ai")
    cloud_mt5_account_id: str = Field(default="")
    cloud_mt5_auth_token: str = Field(default="")

    # External Market Data, FX Rate, Calendar, News & Macro Providers (Backend-only secrets)
    twelve_data_api_key: str = Field(default="")
    finnhub_api_key: str = Field(default="")
    itick_api_key: str = Field(default="")
    alpha_vantage_api_key: str = Field(default="")
    exchange_rate_api_key: str = Field(default="")
    calendar_provider: str = Field(
        default="auto"
    )  # auto | demo_reference | trading_economics | fmp | finance_calendar | finnhub
    trading_economics_api_key: str = Field(default="")
    fmp_api_key: str = Field(default="")
    finance_calendar_api_key: str = Field(default="")
    finance_calendar_base_url: str = Field(default="https://api.financecalendar.io/v1")
    fred_api_key: str = Field(default="")

    # 24/7 Headless Background Worker Daemon (disabled automatically in app_env=test unless opted in)
    enable_background_worker: bool = Field(default=True)
    worker_interval_seconds: int = Field(default=15, ge=2, le=300)

    # Notification & Billing Hooks (Backend-only secrets)
    smtp_host: str = Field(default="")
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_user: str = Field(default="")
    smtp_password: str = Field(default="")
    smtp_from_email: str = Field(default="noreply@cyrvanta.local")
    stripe_webhook_secret: str = Field(default="")

    # IAM, Google OAuth & Account Protection Controls
    min_account_age: int = Field(default=18, ge=18, le=25)
    restricted_countries: str = Field(default="KP,IR,SY,CU")
    max_failed_login_attempts: int = Field(default=5, ge=3, le=20)
    login_lockout_minutes: int = Field(default=15, ge=1, le=1440)
    google_oauth_client_id: str = Field(default="")
    google_oauth_client_secret: str = Field(default="")
    google_oauth_redirect_uri: str = Field(default="http://localhost:8000/api/v1/auth/oauth/google/callback")

    # TradingView Webhook & Distributed Scaling Infrastructure
    tradingview_webhook_secret: str = Field(default="")
    enable_redis_scaling: bool = Field(default=False)

    # Explicit Pre-Launch Governance Sign-Off Flags (Cannot be self-certified by code)
    legal_counsel_approved: bool = Field(default=False)
    trademark_cleared: bool = Field(default=False)
    commercial_data_license_active: bool = Field(default=False)
    broker_soak_certified: bool = Field(default=False)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @model_validator(mode="after")
    def validate_safety_invariants(self) -> Settings:
        # Live trading cannot be enabled accidentally
        if self.trading_environment == TradingEnvironment.LIVE and not self.allow_live_trading:
            raise ConfigurationError(
                "CYRVANTA_TRADING_ENVIRONMENT=live requires explicit "
                "CYRVANTA_ALLOW_LIVE_TRADING=true after production approval."
            )
        if self.risk_max_single_instrument_exposure_pct > self.risk_max_exposure_pct:
            raise ConfigurationError("Single-instrument exposure cap cannot exceed total exposure cap.")
        if len(self.jwt_secret_key) < 32:
            raise ConfigurationError("CYRVANTA_JWT_SECRET_KEY must be at least 32 characters.")
        if self.app_env == "production":
            if self.jwt_secret_key == _DEFAULT_DEV_JWT or "REPLACE_WITH" in self.jwt_secret_key:
                raise ConfigurationError(
                    "Production mode requires a securely generated CYRVANTA_JWT_SECRET_KEY."
                )
            if self.encryption_key == _DEFAULT_DEV_FERNET or "REPLACE_WITH" in self.encryption_key:
                raise ConfigurationError(
                    "Production mode requires a persistent, securely generated CYRVANTA_ENCRYPTION_KEY."
                )
        # Validate Fernet key format early
        try:
            Fernet(self.encryption_key.encode("utf-8"))
        except Exception as exc:
            raise ConfigurationError("CYRVANTA_ENCRYPTION_KEY must be a valid Fernet key.") from exc
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
