"""MemoryProvider protocol and an isolated in-memory fake for Phase 1D."""

from __future__ import annotations

from typing import Protocol


class MemoryProvider(Protocol):
    """Minimal host-scoped memory lookup contract (replaced by Mem0 in Step 6)."""

    def recall(
        self,
        *,
        tenant_id: str,
        user_id: str,
        agent_id: str,
        query: str,
        privacy_policy: str = "local_only",
    ) -> tuple[str, ...]:
        """Return permitted memory notes for the authenticated scope."""
        ...


class FakeMemoryProvider:
    """No-op / synthetic in-memory provider with strict scope filtering."""

    def __init__(self, entries: dict[tuple[str, str, str], tuple[str, ...]] | None = None) -> None:
        self._entries: dict[tuple[str, str, str], tuple[str, ...]] = dict(entries or {})

    def recall(
        self,
        *,
        tenant_id: str,
        user_id: str,
        agent_id: str,
        query: str,
        privacy_policy: str = "local_only",
    ) -> tuple[str, ...]:
        del query
        return self._entries.get((tenant_id, user_id, agent_id), ())
