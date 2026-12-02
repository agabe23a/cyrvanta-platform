"""Password hashing (bcrypt), action-token hashing, and signed JWT utilities."""

from __future__ import annotations

import hashlib
import secrets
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


def generate_action_token() -> tuple[str, str]:
    """Return (raw_token, sha256_hash) for single-use verification / password reset tokens."""
    raw = secrets.token_urlsafe(32)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return raw, digest


def hash_action_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_jwt_token(
    *,
    subject: str,
    role: str,
    token_type: str,
    settings: Settings,
    expires_delta: timedelta,
    session_id: str | None = None,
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
    if session_id is not None:
        payload["jti"] = session_id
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
