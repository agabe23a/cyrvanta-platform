"""Authentication package exports."""

from backend.authentication.dependencies import (
    get_app_settings,
    get_authorized_workspace,
    get_current_user,
    get_db_session,
    record_security_audit,
    require_roles,
)
from backend.authentication.security import (
    create_jwt_token,
    decode_jwt_token,
    hash_password,
    verify_password,
)

__all__ = [
    "create_jwt_token",
    "decode_jwt_token",
    "get_app_settings",
    "get_authorized_workspace",
    "get_current_user",
    "get_db_session",
    "hash_password",
    "record_security_audit",
    "require_roles",
    "verify_password",
]
