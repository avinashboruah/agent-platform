"""Session authentication, Origin/CSRF checks, throttling, and bounded JSON reading."""

from __future__ import annotations

import hashlib
import json
import secrets
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException, Request, status

SESSION_COOKIE_NAME = "ap_session"
DEFAULT_SESSION_ABSOLUTE_TTL = timedelta(hours=24)
DEFAULT_SESSION_IDLE_TTL = timedelta(hours=4)
DEFAULT_MAX_SESSIONS = 500
DEFAULT_LOGIN_MAX_ATTEMPTS = 10
DEFAULT_LOGIN_WINDOW = timedelta(minutes=5)
DEFAULT_LOGIN_MAX_CLIENTS = 1_024


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _digest_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    """Host-bound authenticated identity resolved from a valid session or token."""

    tenant_id: str
    user_id: str
    actor_id: str
    account_id: str
    session_id: str
    is_admin: bool = False


@dataclass(slots=True)
class _SessionRecord:
    principal: AuthenticatedPrincipal
    created_at: datetime
    last_seen_at: datetime


class SessionStore:
    """Thread-safe bounded session store keyed by SHA-256 token digest with expiry."""

    def __init__(
        self,
        *,
        access_tokens: dict[str, AuthenticatedPrincipal] | None = None,
        clock: Callable[[], datetime] = _utc_now,
        absolute_ttl: timedelta = DEFAULT_SESSION_ABSOLUTE_TTL,
        idle_ttl: timedelta = DEFAULT_SESSION_IDLE_TTL,
        max_sessions: int = DEFAULT_MAX_SESSIONS,
    ) -> None:
        if max_sessions < 1:
            raise ValueError("max_sessions must be >= 1")
        self._access_tokens: dict[str, AuthenticatedPrincipal] = dict(access_tokens or {})
        self._clock = clock
        self._absolute_ttl = absolute_ttl
        self._idle_ttl = idle_ttl
        self._max_sessions = max_sessions
        self._lock = Lock()
        self._sessions: OrderedDict[str, _SessionRecord] = OrderedDict()

    def _is_expired(self, rec: _SessionRecord, now: datetime) -> bool:
        return (now - rec.created_at) >= self._absolute_ttl or (
            now - rec.last_seen_at
        ) >= self._idle_ttl

    def _evict_expired_locked(self, now: datetime) -> None:
        expired = [k for k, rec in self._sessions.items() if self._is_expired(rec, now)]
        for key in expired:
            self._sessions.pop(key, None)

    def verify_login_token(self, presented: str) -> AuthenticatedPrincipal | None:
        """Constant-time match against configured host login tokens."""
        for token, principal in self._access_tokens.items():
            if secrets.compare_digest(presented, token):
                return principal
        return None

    def create_session(self, principal: AuthenticatedPrincipal) -> str:
        """Issue an opaque session token; store only its SHA-256 digest."""
        now = self._clock()
        token = f"ses_{secrets.token_urlsafe(24)}"
        digest = _digest_token(token)
        with self._lock:
            self._evict_expired_locked(now)
            while len(self._sessions) >= self._max_sessions:
                self._sessions.popitem(last=False)
            self._sessions[digest] = _SessionRecord(
                principal=principal,
                created_at=now,
                last_seen_at=now,
            )
        return token

    def resolve_session(self, token: str | None) -> AuthenticatedPrincipal | None:
        """Resolve an active session token in O(1) via digest lookup with expiry checks."""
        if not token:
            return None
        now = self._clock()
        digest = _digest_token(token)
        with self._lock:
            rec = self._sessions.get(digest)
            if rec is None:
                return None
            if self._is_expired(rec, now):
                self._sessions.pop(digest, None)
                return None
            rec.last_seen_at = now
            self._sessions.move_to_end(digest)
            return rec.principal

    def revoke_session(self, token: str | None) -> None:
        if not token:
            return
        digest = _digest_token(token)
        with self._lock:
            self._sessions.pop(digest, None)


def resolve_client_ip(
    request: Request,
    *,
    trusted_proxies: frozenset[str] = frozenset(),
) -> str:
    """Return peer IP; trust X-Forwarded-For only when peer is an explicitly trusted proxy."""
    peer = request.client.host if request.client is not None else "unknown"
    if peer in trusted_proxies:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            first_hop = forwarded.split(",", 1)[0].strip()
            if first_hop:
                return first_hop
    return peer


class LoginRateLimiter:
    """Single-worker sliding-window login throttle bounded by client count."""

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] = _utc_now,
        max_attempts: int = DEFAULT_LOGIN_MAX_ATTEMPTS,
        window: timedelta = DEFAULT_LOGIN_WINDOW,
        max_clients: int = DEFAULT_LOGIN_MAX_CLIENTS,
    ) -> None:
        self._clock = clock
        self._max_attempts = max_attempts
        self._window = window
        self._max_clients = max_clients
        self._lock = Lock()
        self._attempts: OrderedDict[str, deque[datetime]] = OrderedDict()

    def _prune_client(self, bucket: deque[datetime], cutoff: datetime) -> None:
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def check_allowed(self, client_key: str) -> bool:
        now = self._clock()
        cutoff = now - self._window
        with self._lock:
            bucket = self._attempts.get(client_key)
            if bucket is None:
                return True
            self._prune_client(bucket, cutoff)
            if not bucket:
                self._attempts.pop(client_key, None)
                return True
            return len(bucket) < self._max_attempts

    def record_failure(self, client_key: str) -> None:
        now = self._clock()
        cutoff = now - self._window
        with self._lock:
            bucket = self._attempts.get(client_key)
            if bucket is None:
                while len(self._attempts) >= self._max_clients:
                    self._attempts.popitem(last=False)
                bucket = deque()
                self._attempts[client_key] = bucket
            self._prune_client(bucket, cutoff)
            bucket.append(now)
            self._attempts.move_to_end(client_key)

    def clear(self, client_key: str) -> None:
        with self._lock:
            self._attempts.pop(client_key, None)


async def read_bounded_json(request: Request, *, max_bytes: int) -> Any:
    """Stream request body enforcing `max_bytes` before JSON parsing (blocks chunked floods)."""
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Request payload is too large.",
            )
        raw.extend(chunk)
    try:
        return json.loads(raw.decode("utf-8"))
    except UnicodeDecodeError, json.JSONDecodeError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON payload.",
        ) from None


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
