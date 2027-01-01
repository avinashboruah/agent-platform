"""Unit tests for Mem0QdrantBackend safety guards, scope filtering, and graceful degradation."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from agent_platform.host.memory.mem0_backend import (
    HostMemoryRecallAdapter,
    Mem0QdrantBackend,
)
from agent_platform.host.memory.service import (
    DeletionJournal,
    HostMemoryService,
    MemoryBackendError,
    StoredMemory,
)

BASE_TIME = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)


class _FakeMem0Client:
    """In-memory test double matching mem0ai==2.2.1 add/search/get/get_all/delete shapes."""

    def __init__(self) -> None:
        self._rows: dict[str, dict[str, Any]] = {}
        self.infer_flags: list[bool] = []
        self._counter = 0

    def add(
        self,
        messages: list[dict[str, str]],
        *,
        user_id: str,
        agent_id: str,
        metadata: dict[str, Any],
        infer: bool = True,
    ) -> dict[str, Any]:
        metadata = {**metadata, "user_id": user_id, "agent_id": agent_id}
        self._counter += 1
        mid = f"m_{self._counter}"
        self.infer_flags.append(infer)
        self._rows[mid] = {
            "id": mid,
            "memory": messages[0]["content"],
            "metadata": dict(metadata),
        }
        return {"results": [{"id": mid, "memory": messages[0]["content"]}]}

    def get(self, memory_id: str) -> dict[str, Any] | None:
        return self._rows.get(memory_id)

    def get_all(self, *, filters: dict[str, Any], top_k: int = 20) -> dict[str, Any]:
        assert filters.get("user_id"), "Mem0 requires an entity scope"
        return {
            "results": [
                r
                for r in self._rows.values()
                if all(r["metadata"].get(k) == v for k, v in filters.items())
            ][:top_k]
        }

    def search(
        self, query: str, *, filters: dict[str, Any], top_k: int = 20, threshold: float = 0.1
    ) -> dict[str, Any]:
        assert filters.get("user_id"), "Mem0 requires an entity scope"
        allowed = filters["host_record_id"]["in"]
        return {
            "results": [
                r
                for r in self._rows.values()
                if r["metadata"].get("user_id") == filters["user_id"]
                and r["metadata"].get("tenant_id") == filters["tenant_id"]
                and r["metadata"]["host_record_id"] in allowed
            ][:top_k]
        }

    def update(self, memory_id: str, *, text: str, metadata: dict[str, Any]) -> None:
        old = self._rows[memory_id]
        old["memory"] = text
        old["metadata"] = {**old["metadata"], **metadata, "user_id": old["metadata"]["user_id"]}

    def delete(self, memory_id: str) -> None:
        self._rows.pop(memory_id, None)


def test_gemini_embeddings_require_explicit_cloud_opt_in(tmp_path: Path) -> None:
    """Refuse Gemini embeddings unless allow_cloud_embeddings=True."""
    with pytest.raises(MemoryBackendError, match="opt-in"):
        Mem0QdrantBackend(
            data_dir=tmp_path,
            embedder_provider="gemini",
            api_key="AIzaSYNTHETICKEY123456789",
            allow_cloud_embeddings=False,
        )


def test_mem0_backend_masks_api_key_in_init_errors(tmp_path: Path) -> None:
    """SDK failures during init never expose the configured API key."""
    secret = "AIzaSYNTHETICMEM0SECRET98765"

    def broken_factory(**_: object) -> Any:
        raise RuntimeError(f"Qdrant init failed key={secret}")

    backend = Mem0QdrantBackend(
        data_dir=tmp_path,
        embedder_provider="gemini",
        api_key=secret,
        allow_cloud_embeddings=True,
        client_factory=broken_factory,
    )
    with pytest.raises(MemoryBackendError) as exc_info:
        backend.list_allowed_ids(
            allowed_ids=frozenset({"mem_1"}), query="study", tenant_id="local", user_id="user-a"
        )
    assert secret not in str(exc_info.value)
    assert "[REDACTED]" in str(exc_info.value)


def test_mem0_backend_roundtrip_scope_filter_and_infer_false(tmp_path: Path) -> None:
    """HostMemoryService enforces infer=False, owner filtering, revision swap, and deletion."""
    client = _FakeMem0Client()
    backend = Mem0QdrantBackend(
        data_dir=tmp_path,
        embedder_provider="gemini",
        api_key="AIzaSYNTHETICTESTKEY123456789",
        allow_cloud_embeddings=True,
        client_factory=lambda **_: client,
    )
    svc = HostMemoryService(backend=backend, journal=DeletionJournal(tmp_path / "journal.json"))
    adapter = HostMemoryRecallAdapter(svc)

    s1 = svc.propose(
        tenant_id="local",
        user_id="user-a",
        owner_agent_id="life-agent",
        text="I prefer morning study",
        source="user",
        now=BASE_TIME,
    )
    rec = svc.confirm(
        tenant_id="local",
        user_id="user-a",
        suggestion_id=s1.suggestion_id,
        now=BASE_TIME,
        privacy_policy="cloud_allowed",
    )
    assert client.infer_flags == [False]
    assert adapter.recall(
        tenant_id="local",
        user_id="user-a",
        agent_id="life-agent",
        query="study",
        privacy_policy="cloud_allowed",
    ) == ("I prefer morning study",)
    assert (
        adapter.recall(
            tenant_id="local",
            user_id="user-b",
            agent_id="life-agent",
            query="study",
            privacy_policy="cloud_allowed",
        )
        == ()
    )

    # Revision replaces the old Mem0 entry cleanly.
    svc.revise(
        tenant_id="local",
        user_id="user-a",
        record_id=rec.record_id,
        expected_revision=1,
        new_text="I prefer evening study",
        actor="user",
        now=BASE_TIME,
        privacy_policy="cloud_allowed",
    )
    assert adapter.recall(
        tenant_id="local",
        user_id="user-a",
        agent_id="life-agent",
        query="study",
        privacy_policy="cloud_allowed",
    ) == ("I prefer evening study",)

    # Forget deletes immediately.
    svc.forget(tenant_id="local", user_id="user-a", record_id=rec.record_id)
    assert (
        adapter.recall(
            tenant_id="local",
            user_id="user-a",
            agent_id="life-agent",
            query="study",
            privacy_policy="cloud_allowed",
        )
        == ()
    )
    assert backend.get(rec.record_id) is None

    # Direct StoredMemory check keeps metadata strictly filtered by allowed_ids.
    other = StoredMemory(
        record_id="mem_other",
        tenant_id="local",
        user_id="user-b",
        owner_agent_id="life-agent",
        shared_with_agents=frozenset(),
        text="Other user private note",
        revision=1,
        source="user",
        owner_locked=False,
        created_at=BASE_TIME.isoformat(),
        updated_at=BASE_TIME.isoformat(),
    )
    backend.put(other, infer=False)
    assert (
        backend.list_allowed_ids(
            allowed_ids=frozenset({"mem_none"}),
            query="private",
            tenant_id="local",
            user_id="user-a",
        )
        == []
    )
