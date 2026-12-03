"""Small envelope-encryption boundary for tenant connection credentials."""
from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


class SecretBox:
    def __init__(self, keyring: str):
        keys = [k.strip() for k in keyring.split(",") if k.strip()]
        # Development convenience only; production must explicitly configure a durable key.
        if not keys:
            keys = ["development-only-change-me"]
        self._keys = [Fernet(self._normalise(k)) for k in keys]

    @staticmethod
    def _normalise(value: str) -> bytes:
        try:
            Fernet(value.encode())
            return value.encode()
        except Exception:
            return base64.urlsafe_b64encode(hashlib.sha256(value.encode()).digest())

    def encrypt(self, value: str) -> str:
        return self._keys[0].encrypt(value.encode()).decode()

    def decrypt(self, token: str) -> str:
        for key in self._keys:
            try:
                return key.decrypt(token.encode()).decode()
            except InvalidToken:
                continue
        raise ValueError("connection secret cannot be decrypted with configured keyring")
