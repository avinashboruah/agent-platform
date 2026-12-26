"""Authenticated encryption for provider credentials stored by the host."""

from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass
from typing import Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class CredentialEncryptionError(RuntimeError):
    """Raised when a credential cannot be safely encrypted or decrypted."""


class EncryptionKeyProvider(Protocol):
    """Supplies the active key and old keys needed to decrypt existing values."""

    def active_key(self) -> tuple[str, bytes]: ...

    def key_for(self, key_id: str) -> bytes | None: ...


@dataclass(frozen=True, slots=True)
class EncryptedSecret:
    key_id: str
    nonce: bytes
    ciphertext: bytes


class StaticEncryptionKeyRing:
    """Small key ring populated from a deployment secret manager at process start."""

    def __init__(self, *, active_key_id: str, keys: dict[str, bytes]) -> None:
        if active_key_id not in keys:
            raise ValueError("Active credential encryption key is missing.")
        if not active_key_id or any(not key_id or len(key) != 32 for key_id, key in keys.items()):
            raise ValueError("Credential encryption keys must have IDs and be 32 bytes long.")
        self._active_key_id = active_key_id
        self._keys = dict(keys)

    def active_key(self) -> tuple[str, bytes]:
        return self._active_key_id, self._keys[self._active_key_id]

    def key_for(self, key_id: str) -> bytes | None:
        return self._keys.get(key_id)

    @classmethod
    def from_environment(cls) -> StaticEncryptionKeyRing:
        """Load a base64 JSON key map injected by the deployment secret manager."""
        raw_keys = os.environ.get("AGENT_PLATFORM_CONNECTION_KEYS_JSON", "")
        active_key_id = os.environ.get("AGENT_PLATFORM_CONNECTION_ACTIVE_KEY_ID", "")
        if not raw_keys or not active_key_id:
            raise CredentialEncryptionError("Hosted connection encryption is not configured.")
        try:
            encoded_keys = json.loads(raw_keys)
            if not isinstance(encoded_keys, dict):
                raise ValueError
            keys = {
                str(key_id): base64.b64decode(value, validate=True)
                for key_id, value in encoded_keys.items()
                if isinstance(value, str)
            }
            return cls(active_key_id=active_key_id, keys=keys)
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            raise CredentialEncryptionError(
                "Hosted connection encryption is misconfigured."
            ) from exc


class AesGcmSecretCipher:
    """Encrypts provider tokens with owner-bound AES-256-GCM associated data."""

    def __init__(self, keys: EncryptionKeyProvider) -> None:
        self._keys = keys

    def encrypt(
        self,
        plaintext: str,
        *,
        tenant_id: str,
        user_id: str,
        provider: str,
        connection_id: str,
    ) -> EncryptedSecret:
        if not plaintext:
            raise CredentialEncryptionError("Refusing to store an empty credential.")
        key_id, key = self._keys.active_key()
        if len(key) != 32:
            raise CredentialEncryptionError("Credential encryption key must be 32 bytes.")
        nonce = os.urandom(12)
        ciphertext = AESGCM(key).encrypt(
            nonce,
            plaintext.encode("utf-8"),
            self._associated_data(tenant_id, user_id, provider, connection_id),
        )
        return EncryptedSecret(key_id=key_id, nonce=nonce, ciphertext=ciphertext)

    def decrypt(
        self,
        secret: EncryptedSecret,
        *,
        tenant_id: str,
        user_id: str,
        provider: str,
        connection_id: str,
    ) -> str:
        key = self._keys.key_for(secret.key_id)
        if key is None or len(key) != 32:
            raise CredentialEncryptionError("Credential encryption key is unavailable.")
        try:
            plaintext = AESGCM(key).decrypt(
                secret.nonce,
                secret.ciphertext,
                self._associated_data(tenant_id, user_id, provider, connection_id),
            )
            return plaintext.decode("utf-8")
        except (InvalidTag, UnicodeDecodeError) as exc:
            raise CredentialEncryptionError(
                "Stored credential failed integrity verification."
            ) from exc

    @staticmethod
    def _associated_data(tenant_id: str, user_id: str, provider: str, connection_id: str) -> bytes:
        return json.dumps(
            ["agent-platform-connection-v1", tenant_id, user_id, provider, connection_id],
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
