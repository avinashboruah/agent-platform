"""Contracts shared by hosted OAuth provider adapters."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol


class ConnectionServiceError(RuntimeError):
    """Safe base error for hosted provider connection failures."""


@dataclass(frozen=True, slots=True)
class OAuthGrant:
    provider_subject: str
    display_account: str
    granted_scopes: tuple[str, ...]
    token_json: str


@dataclass(frozen=True, slots=True)
class PendingOAuth:
    provider_id: str
    code_verifier: str
    tenant_id: str
    user_id: str
    session_hash: str
    return_origin: str
    expires_at: datetime
    scopes: tuple[str, ...] = ()
    connector_id: str | None = None
    account_version: str | None = None


class OAuthProvider(Protocol):
    """Provider operations needed by the connection service."""

    def authorization_url(
        self, *, state: str, code_verifier: str, scopes: tuple[str, ...] = ()
    ) -> str: ...

    def exchange_code(
        self, *, state: str, code: str, code_verifier: str, scopes: tuple[str, ...] = ()
    ) -> OAuthGrant: ...

    def credentials_from_json(self, token_json: str) -> tuple[Any, str | None]: ...

    def revoke(self, token_json: str) -> None: ...
