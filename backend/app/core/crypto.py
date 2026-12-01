"""Envelope for secrets at rest (third-party OAuth tokens, PKCE verifiers): AES-256-GCM.

Each value is bound to its context with associated data (e.g. "github:12345"), so a ciphertext copied to
another row fails to decrypt. Format: "v1." + base64url(nonce ‖ ciphertext‖tag).
Key: WAYPOINT_ENCRYPTION_KEY (base64url, 32 bytes). Outside production a key is derived from the
secret key with HKDF so development works out of the box; production refuses to start without one.
"""
from __future__ import annotations

import base64
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


class VaultError(ValueError):
    pass


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class Vault:
    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise VaultError("Encryption key must be 32 bytes")
        self._aead = AESGCM(key)

    @classmethod
    def from_settings(cls, encryption_key: str | None, secret_key: str) -> Vault:
        if encryption_key:
            return cls(_b64d(encryption_key))
        derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"waypoint-vault-v1", info=b"dev-derived").derive(secret_key.encode())
        return cls(derived)

    def seal(self, plaintext: str, aad: str) -> str:
        nonce = os.urandom(12)
        return "v1." + base64.urlsafe_b64encode(nonce + self._aead.encrypt(nonce, plaintext.encode(), aad.encode())).decode().rstrip("=")

    def open(self, sealed: str, aad: str) -> str:
        if not sealed.startswith("v1."):
            raise VaultError("Unknown ciphertext format")
        raw = _b64d(sealed[3:])
        try:
            return self._aead.decrypt(raw[:12], raw[12:], aad.encode()).decode()
        except Exception as e:  # InvalidTag: wrong key, tampered data, or wrong context
            raise VaultError("Ciphertext failed authentication") from e
