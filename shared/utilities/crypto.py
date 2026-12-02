"""Symmetric authenticated encryption for sensitive credentials at rest."""

from __future__ import annotations

import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from shared.utilities.exceptions import ConfigurationError


class CredentialCipher:
    """Encrypts and decrypts structured credentials using Fernet (AES-128-CBC + HMAC-SHA256)."""

    def __init__(self, key: str) -> None:
        if not key:
            raise ConfigurationError("Encryption key cannot be empty.")
        try:
            self._fernet = Fernet(key.encode("utf-8"))
        except Exception as exc:
            raise ConfigurationError(
                "Invalid Fernet encryption key. Generate with Fernet.generate_key()."
            ) from exc

    @staticmethod
    def generate_key() -> str:
        return Fernet.generate_key().decode("utf-8")

    def encrypt_dict(self, payload: dict[str, Any]) -> str:
        serialized = json.dumps(payload, sort_keys=True).encode("utf-8")
        return self._fernet.encrypt(serialized).decode("utf-8")

    def decrypt_dict(self, token: str) -> dict[str, Any]:
        try:
            plaintext = self._fernet.decrypt(token.encode("utf-8"))
            data = json.loads(plaintext.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Decrypted payload is not a JSON object")
            return data
        except (InvalidToken, ValueError, json.JSONDecodeError) as exc:
            raise ConfigurationError("Failed to decrypt stored credentials; verify encryption key.") from exc
