"""In-process MCP token broker issuing short-lived, revocable per-agent tokens."""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class BrokeredToken:
    """Opaque short-lived token scoped to one agent, optional run, and capability set."""

    token: str
    agent_id: str
    run_id: str | None
    scopes: frozenset[str]
    issued_at: float
    expires_at: float


class McpTokenBroker:
    """Issues and revokes opaque tokens so static master secrets stay out of workspaces."""

    def __init__(
        self,
        *,
        default_ttl_seconds: float = 4 * 3600,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._default_ttl = default_ttl_seconds
        self._clock = clock
        self._active: dict[str, BrokeredToken] = {}

    def prune(self) -> int:
        now = self._clock()
        expired = [tok for tok, entry in self._active.items() if entry.expires_at <= now]
        for tok in expired:
            self._active.pop(tok, None)
        return len(expired)

    def issue(
        self,
        agent_id: str,
        *,
        run_id: str | None = None,
        scopes: frozenset[str] = frozenset(),
        ttl_seconds: float | None = None,
    ) -> BrokeredToken:
        self.prune()
        now = self._clock()
        ttl = max(1.0, self._default_ttl if ttl_seconds is None else ttl_seconds)
        token = f"ap_mcp_{secrets.token_hex(24)}"
        entry = BrokeredToken(
            token=token,
            agent_id=agent_id,
            run_id=run_id,
            scopes=scopes,
            issued_at=now,
            expires_at=now + ttl,
        )
        self._active[token] = entry
        return entry

    def verify(self, raw_token: str) -> BrokeredToken | None:
        if not raw_token or not raw_token.startswith("ap_mcp_"):
            return None
        now = self._clock()
        for stored, entry in list(self._active.items()):
            if secrets.compare_digest(raw_token, stored):
                if entry.expires_at <= now:
                    self._active.pop(stored, None)
                    return None
                return entry
        return None

    def revoke(self, token: str) -> bool:
        return self._active.pop(token, None) is not None

    def revoke_agent(self, agent_id: str) -> int:
        to_remove = [tok for tok, entry in self._active.items() if entry.agent_id == agent_id]
        for tok in to_remove:
            self._active.pop(tok, None)
        return len(to_remove)
