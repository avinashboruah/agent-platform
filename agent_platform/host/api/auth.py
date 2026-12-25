"""Session authentication, Origin/CSRF checks, and loopback guard for FastAPI."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from urllib.parse import urlparse

from fastapi import HTTPException, Request, status

SESSION_COOKIE_NAME = "ap_session"


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    """Host-bound authenticated identity resolved from a valid session or token."""

    tenant_id: str
    user_id: str
    actor_id: str
    account_id: str
    session_id: str
    is_admin: bool = False


class SessionStore:
    """In-memory CSPRNG session store mapping opaque tokens to authenticated principals."""

    def __init__(self, *, access_tokens: dict[str, AuthenticatedPrincipal] | None = None) -> None:
        self._access_tokens: dict[str, AuthenticatedPrincipal] = dict(access_tokens or {})
        self._sessions: dict[str, AuthenticatedPrincipal] = {}

    def verify_login_token(self, presented: str) -> AuthenticatedPrincipal | None:
        """Constant-time match against configured host login tokens."""
        for token, principal in self._access_tokens.items():
            if secrets.compare_digest(presented, token):
                return principal
        return None

    def create_session(self, principal: AuthenticatedPrincipal) -> str:
        """Issue an opaque session token for an HttpOnly cookie."""
        token = f"ses_{secrets.token_urlsafe(24)}"
        self._sessions[token] = principal
        return token

    def resolve_session(self, token: str | None) -> AuthenticatedPrincipal | None:
        """Resolve a session cookie token in constant time."""
        if not token:
            return None
        for stored, principal in self._sessions.items():
            if secrets.compare_digest(token, stored):
                return principal
        return None

    def revoke_session(self, token: str | None) -> None:
        if token:
            self._sessions.pop(token, None)


def is_allowed_origin(origin: str | None, *, allowed_origins: frozenset[str]) -> bool:
    """Allow missing Origin (non-browser CLI) or exact match against allowed loopback origins."""
    if origin is None:
        return True
    if origin in allowed_origins:
        return True
    parsed = urlparse(origin)
    if parsed.scheme in {"http", "https"} and parsed.hostname in {"127.0.0.1", "localhost"}:
        return f"{parsed.scheme}://{parsed.netloc}" in allowed_origins
    return False


def require_json_and_origin(request: Request, *, allowed_origins: frozenset[str]) -> None:
    """Enforce Origin/CSRF and JSON Content-Type on state-changing routes."""
    origin = request.headers.get("origin")
    if not is_allowed_origin(origin, allowed_origins=allowed_origins):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-origin request rejected.",
        )
    content_type = request.headers.get("content-type", "").lower()
    if not content_type.startswith("application/json"):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Expected application/json.",
        )


def require_origin_only(request: Request, *, allowed_origins: frozenset[str]) -> None:
    """Enforce Origin/CSRF check on bodyless state-changing routes."""
    origin = request.headers.get("origin")
    if not is_allowed_origin(origin, allowed_origins=allowed_origins):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-origin request rejected.",
        )


def authenticate_request(request: Request, store: SessionStore) -> AuthenticatedPrincipal:
    """Authenticate via HttpOnly session cookie or Bearer token."""
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    principal = store.resolve_session(cookie_token)
    if principal is not None:
        return principal

    auth_header = request.headers.get("authorization", "")
    if auth_header.startswith("Bearer "):
        presented = auth_header[len("Bearer ") :].strip()
        principal = store.resolve_session(presented) or store.verify_login_token(presented)
        if principal is not None:
            return principal

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required.",
    )


def require_admin(principal: AuthenticatedPrincipal) -> None:
    """Reject non-admin callers on host-wide skill management routes."""
    if not principal.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required to manage skills.",
        )
