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


def _prepare_bcrypt_bytes(plain_password: str) -> bytes:
    """Handle passwords >72 UTF-8 bytes without bcrypt>=4.0 ValueError or silent truncation."""
    raw = plain_password.encode("utf-8")
    if len(raw) <= 72:
        return raw
    # Pre-hash long passwords deterministically to 64 ASCII hex chars (within 72-byte bcrypt limit)
    return hashlib.sha256(raw).hexdigest().encode("ascii")


def hash_password(plain_password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(_prepare_bcrypt_bytes(plain_password), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(_prepare_bcrypt_bytes(plain_password), password_hash.encode("utf-8"))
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
    token_version: int | None = None,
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
    if token_version is not None:
        payload["tv"] = int(token_version)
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
