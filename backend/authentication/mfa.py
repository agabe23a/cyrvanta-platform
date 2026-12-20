"""RFC-6238 Time-Based One-Time Password (TOTP) Multi-Factor Authentication using Python stdlib."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote


def generate_totp_secret(num_bytes: int = 20) -> str:
    """Generate a random Base32-encoded TOTP shared secret."""
    return base64.b32encode(secrets.token_bytes(num_bytes)).decode("ascii").rstrip("=")


def compute_totp(
    secret: str, *, for_time: float | None = None, step_seconds: int = 30, digits: int = 6
) -> str:
    """Compute a 6-digit RFC-6238 TOTP code."""
    padded = secret.upper() + "=" * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode(padded.encode("ascii"))
    counter = int((time.time() if for_time is None else for_time) // step_seconds)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10**digits)
    return str(code_int).zfill(digits)


_USED_TOTP_STEPS: dict[str, int] = {}


def verify_totp(
    secret: str,
    code: str,
    *,
    for_time: float | None = None,
    step_seconds: int = 30,
    valid_window: int = 1,
    replay_key: str | None = None,
) -> bool:
    """Verify a TOTP code allowing +/- `valid_window` steps with optional single-use replay protection."""
    clean = code.strip().replace(" ", "")
    if not clean.isdigit() or len(clean) != 6:
        return False
    now = time.time() if for_time is None else for_time
    for drift in range(-valid_window, valid_window + 1):
        step_ts = now + drift * step_seconds
        step_counter = int(step_ts // step_seconds)
        expected = compute_totp(secret, for_time=step_ts, step_seconds=step_seconds)
        if hmac.compare_digest(clean, expected):
            if replay_key is not None:
                last_step = _USED_TOTP_STEPS.get(replay_key)
                if last_step is not None and step_counter <= last_step:
                    return False
                if len(_USED_TOTP_STEPS) > 10_000:
                    _USED_TOTP_STEPS.clear()
                _USED_TOTP_STEPS[replay_key] = step_counter
            return True
    return False


def build_otpauth_uri(secret: str, account_email: str, issuer: str = "CYRVANTA") -> str:
    label = quote(f"{issuer}:{account_email}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&digits=6&period=30"
