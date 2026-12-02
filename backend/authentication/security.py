"""Password hashing (bcrypt) and signed JWT authentication utilities."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import bcrypt
import jwt

from backend.config import Settings
from shared.utilities.exceptions import AuthenticationError
from shared.utilities.time_utils import utc_now


def hash_password(plain_password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_jwt_token(
    *,
    subject: str,
    role: str,
    token_type: str,
    settings: Settings,
    expires_delta: timedelta,
) -> str:
    now = utc_now()
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
        "iss": settings.app_name,
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_jwt_token(token: str, settings: Settings, expected_type: str = "access") -> dict[str, Any]:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.app_name,
        )
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid or expired authentication token.") from exc

    if payload.get("type") != expected_type:
        raise AuthenticationError("Unexpected token type.")
    if not payload.get("sub"):
        raise AuthenticationError("Token missing subject claim.")
    return payload
