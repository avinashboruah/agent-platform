"""Optional Mem0 OSS + embedded Qdrant backend behind HostMemoryService.

Requires the optional `memory` extra (`uv sync --extra memory`).
Keeps `mem0_history.db` and `qdrant/` separate from `host.db`, disables Mem0
telemetry, and requires explicit cloud opt-in before calling cloud embedders.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from agent_platform.host.memory.service import (
    HostMemoryService,
    MemoryBackendError,
    StoredMemory,
)
from agent_platform.host.security.masking import StreamingSecretMasker

DEFAULT_COLLECTION_NAME = "agent_platform_memory"
DEFAULT_GEMINI_EMBEDDING_MODEL = "models/gemini-embedding-001"
DEFAULT_GEMINI_EMBEDDING_DIMS = 768
DEFAULT_GEMINI_LLM_MODEL = "gemini-3.5-flash-lite"


def _sanitize_error(message: str, *, secret: str | None) -> str:
    masker = StreamingSecretMasker(secrets=(secret,) if secret else ())
    return (masker.push(message) + masker.flush())[:240]


def _default_mem0_factory(
    *,
    data_dir: Path,
    collection_name: str,
    embedder_provider: str,
    embedding_model: str,
    embedding_dims: int,
    llm_model: str,
    api_key: str | None,
) -> Any:
    # Must be set before importing `mem0` so it never creates `~/.mem0` or sends telemetry.
    os.environ["MEM0_TELEMETRY"] = "false"
    os.environ["MEM0_DIR"] = str((data_dir / ".mem0_meta").resolve())
    try:
        from mem0 import Memory
    except ImportError as exc:
        raise MemoryBackendError(
            "Mem0 memory extra is not installed. Run: uv sync --extra memory"
        ) from exc

    qdrant_dir = (data_dir / "qdrant").resolve()
    history_db = (data_dir / "mem0_history.db").resolve()
    qdrant_dir.mkdir(parents=True, exist_ok=True)
    if history_db.name == "host.db":
        raise MemoryBackendError("mem0_history.db must be separate from host.db.")

    embedder_config: dict[str, Any] = {
        "model": embedding_model,
        "embedding_dims": embedding_dims,
    }
    llm_config: dict[str, Any] = {"model": llm_model}
    if api_key:
        embedder_config["api_key"] = api_key
        llm_config["api_key"] = api_key

    config: dict[str, Any] = {
        "vector_store": {
            "provider": "qdrant",
            "config": {
                "collection_name": collection_name,
                "path": str(qdrant_dir),
                "embedding_model_dims": embedding_dims,
                "on_disk": True,
            },
        },
        "embedder": {
            "provider": embedder_provider,
            "config": embedder_config,
        },
        "llm": {
            "provider": "gemini" if embedder_provider == "gemini" else "ollama",
            "config": llm_config,
        },
        "history_db_path": str(history_db),
    }
    return Memory.from_config(config)


def _metadata_to_record(meta: dict[str, Any], text: str) -> StoredMemory | None:
    record_id = meta.get("host_record_id")
    tenant_id = meta.get("tenant_id")
    user_id = meta.get("host_user_id") or meta.get("user_id")
    owner_agent_id = meta.get("owner_agent_id")
    revision = meta.get("revision")
    source = meta.get("source")
    created_at = meta.get("host_created_at") or meta.get("created_at")
    updated_at = meta.get("host_updated_at") or meta.get("updated_at")
    if not (
        isinstance(record_id, str)
        and isinstance(tenant_id, str)
        and isinstance(user_id, str)
        and isinstance(owner_agent_id, str)
        and isinstance(revision, int)
        and isinstance(source, str)
        and isinstance(created_at, str)
        and isinstance(updated_at, str)
    ):
        return None
    shared_raw = meta.get("shared_with_agents")
    shared = (
        frozenset(s for s in shared_raw if isinstance(s, str))
        if isinstance(shared_raw, list)
        else frozenset()
    )
    return StoredMemory(
        record_id=record_id,
        tenant_id=tenant_id,
        user_id=user_id,
        owner_agent_id=owner_agent_id,
        shared_with_agents=shared,
        text=text,
        revision=revision,
        source=source,  # type: ignore[arg-type]
        owner_locked=bool(meta.get("owner_locked", False)),
        created_at=created_at,
        updated_at=updated_at,
    )


class Mem0QdrantBackend:
    """MemoryBackend backed by Mem0 OSS and persistent local Qdrant."""

    def __init__(
        self,
        *,
        data_dir: Path,
        collection_name: str = DEFAULT_COLLECTION_NAME,
        embedder_provider: str = "gemini",
        embedding_model: str = DEFAULT_GEMINI_EMBEDDING_MODEL,
        embedding_dims: int = DEFAULT_GEMINI_EMBEDDING_DIMS,
        llm_model: str = DEFAULT_GEMINI_LLM_MODEL,
        api_key: str | None = None,
        allow_cloud_embeddings: bool = False,
        client_factory: Callable[..., Any] | None = None,
    ) -> None:
        if embedder_provider == "gemini" and not allow_cloud_embeddings:
            raise MemoryBackendError(
                "Cloud embeddings require explicit opt-in (--allow-cloud / "
                "AGENT_PLATFORM_ALLOW_CLOUD=1)."
            )
        resolved_key = (
            api_key
            if api_key is not None
            else (
                os.environ.get("GOOGLE_API_KEY", "").strip()
                if embedder_provider == "gemini"
                else None
            )
        )
        if embedder_provider == "gemini" and not resolved_key:
            raise MemoryBackendError("GOOGLE_API_KEY is required for Gemini embeddings.")

        self.requires_cloud = embedder_provider == "gemini"
        self._data_dir = data_dir
        self._collection_name = collection_name
        self._embedder_provider = embedder_provider
        self._embedding_model = embedding_model
        self._embedding_dims = embedding_dims
        self._llm_model = llm_model
        self._api_key = resolved_key
        self._client_factory = client_factory or _default_mem0_factory
        self._client: Any | None = None
        self._id_map: dict[str, str] = {}
        self._cache_records: dict[str, StoredMemory] = {}

    mode = "mem0"

    def bind_records(self, records: Iterable[StoredMemory]) -> None:
        self._cache_records = {rec.record_id: rec for rec in records}

    def close(self) -> None:
        if self._client is None:
            return
        for name in ("vector_store", "_entity_store", "embedding_model", "llm"):
            store = getattr(self._client, name, None)
            client = getattr(store, "client", None)
            if client is not None and hasattr(client, "close"):
                client.close()
        db = getattr(self._client, "db", None)
        if db is not None and hasattr(db, "close"):
            db.close()
        self._client = None
        self._id_map.clear()

    @staticmethod
    def _scope(tenant_id: str, user_id: str) -> dict[str, Any]:
        return {"user_id": f"{tenant_id}:{user_id}", "tenant_id": tenant_id}

    def _ensure_client(self) -> Any:
        if self._client is None:
            try:
                self._client = self._client_factory(
                    data_dir=self._data_dir,
                    collection_name=self._collection_name,
                    embedder_provider=self._embedder_provider,
                    embedding_model=self._embedding_model,
                    embedding_dims=self._embedding_dims,
                    llm_model=self._llm_model,
                    api_key=self._api_key,
                )
            except MemoryBackendError:
                raise
            except Exception as exc:
                detail = _sanitize_error(str(exc), secret=self._api_key)
                raise MemoryBackendError(f"Mem0/Qdrant unavailable: {detail}") from None
        return self._client

    def _lookup_mem0_id(self, record_id: str, record: StoredMemory | None = None) -> str | None:
        if record_id in self._id_map:
            return self._id_map[record_id]
        record = record or self._cache_records.get(record_id)
        if record is None:
            return None
        client = self._ensure_client()
        try:
            all_res = client.get_all(
                filters={
                    **self._scope(record.tenant_id, record.user_id),
                    "host_record_id": record_id,
                },
                top_k=5,
            )
        except Exception as exc:
            detail = _sanitize_error(str(exc), secret=self._api_key)
            raise MemoryBackendError(f"Mem0 lookup failed: {detail}") from None
        rows = all_res.get("results", []) if isinstance(all_res, dict) else []
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                self._id_map[record_id] = row["id"]
                return row["id"]
        return None

    def put(self, record: StoredMemory, *, infer: bool = False) -> None:
        """Persist confirmed wording (defaults to `infer=False`, skipping LLM extraction)."""
        client = self._ensure_client()
        existing_id = self._lookup_mem0_id(record.record_id, record)
        meta = {
            "host_record_id": record.record_id,
            "tenant_id": record.tenant_id,
            "host_user_id": record.user_id,
            "user_id": record.user_id,
            "owner_agent_id": record.owner_agent_id,
            "shared_with_agents": sorted(record.shared_with_agents),
            "revision": record.revision,
            "source": record.source,
            "owner_locked": record.owner_locked,
            "host_created_at": record.created_at,
            "host_updated_at": record.updated_at,
        }
        try:
            if existing_id is not None:
                client.update(existing_id, text=record.text, metadata=meta)
                mem0_id = existing_id
            else:
                added = client.add(
                    [{"role": "user", "content": record.text}],
                    user_id=f"{record.tenant_id}:{record.user_id}",
                    agent_id=record.owner_agent_id,
                    metadata=meta,
                    infer=infer,
                )
                rows = added.get("results", []) if isinstance(added, dict) else []
                if not rows or not isinstance(rows[0].get("id"), str):
                    raise MemoryBackendError("Mem0 write returned no record identifier.")
                mem0_id = rows[0]["id"]
            raw = client.get(mem0_id)
            stored = (
                _metadata_to_record(raw.get("metadata", {}), raw.get("memory", ""))
                if isinstance(raw, dict)
                else None
            )
            if (
                stored is None
                or stored.record_id != record.record_id
                or stored.revision != record.revision
                or stored.text != record.text
            ):
                raise MemoryBackendError("Mem0 write could not be verified.")
        except MemoryBackendError:
            raise
        except Exception as exc:
            detail = _sanitize_error(str(exc), secret=self._api_key)
            raise MemoryBackendError(f"Mem0 write failed: {detail}") from None
        self._id_map[record.record_id] = mem0_id
        self._cache_records[record.record_id] = record

    def get(self, record_id: str) -> StoredMemory | None:
        client = self._ensure_client()
        mem0_id = self._lookup_mem0_id(record_id)
        if mem0_id is None:
            return None
        try:
            raw = client.get(mem0_id)
        except Exception as exc:
            detail = _sanitize_error(str(exc), secret=self._api_key)
            raise MemoryBackendError(f"Mem0 get failed: {detail}") from None
        if not isinstance(raw, dict):
            return None
        meta = raw.get("metadata")
        text = raw.get("memory")
        if not isinstance(meta, dict) or not isinstance(text, str):
            return None
        return _metadata_to_record(meta, text)

    def delete(self, record_id: str) -> bool:
        client = self._ensure_client()
        mem0_id = self._lookup_mem0_id(record_id)
        if mem0_id is None:
            return False
        try:
            client.delete(mem0_id)
        except Exception as exc:
            detail = _sanitize_error(str(exc), secret=self._api_key)
            raise MemoryBackendError(f"Mem0 delete failed: {detail}") from None
        self._id_map.pop(record_id, None)
        self._cache_records.pop(record_id, None)
        return True

    def list_allowed_ids(
        self,
        *,
        allowed_ids: frozenset[str],
        query: str,
        tenant_id: str,
        user_id: str,
    ) -> list[StoredMemory]:
        """Semantic search strictly restricted to host-approved `allowed_ids`."""
        if not allowed_ids:
            return []
        client = self._ensure_client()
        try:
            res = client.search(
                query,
                filters={
                    **self._scope(tenant_id, user_id),
                    "host_record_id": {"in": sorted(allowed_ids)},
                },
                top_k=min(20, len(allowed_ids)),
                threshold=0.1,
            )
        except Exception as exc:
            detail = _sanitize_error(str(exc), secret=self._api_key)
            raise MemoryBackendError(f"Mem0 search failed: {detail}") from None

        rows = res.get("results", []) if isinstance(res, dict) else []
        matched: list[StoredMemory] = []
        seen: set[str] = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            meta = row.get("metadata")
            text = row.get("memory")
            if not isinstance(meta, dict) or not isinstance(text, str):
                continue
            rec = _metadata_to_record(meta, text)
            if rec is None or rec.record_id not in allowed_ids or rec.record_id in seen:
                continue
            seen.add(rec.record_id)
            if isinstance(row.get("id"), str):
                self._id_map[rec.record_id] = row["id"]
            matched.append(rec)
        return matched

    def export_snapshot(self) -> dict[str, StoredMemory]:
        return dict(self._cache_records)

    def restore_snapshot(self, snapshot: dict[str, StoredMemory]) -> None:
        self._ensure_client()
        for old_id in list(self._id_map.keys()):
            if old_id not in snapshot:
                self.delete(old_id)
        for rec in snapshot.values():
            self.put(rec, infer=False)


class HostMemoryRecallAdapter:
    """Bridges HostMemoryService into Life Agent's MemoryProvider protocol."""

    def __init__(self, service: HostMemoryService) -> None:
        self._service = service

    def recall(
        self,
        *,
        tenant_id: str,
        user_id: str,
        agent_id: str,
        query: str,
        privacy_policy: str = "local_only",
    ) -> tuple[str, ...]:
        outcome = self._service.recall(
            tenant_id=tenant_id,
            user_id=user_id,
            agent_id=agent_id,
            query=query,
            privacy_policy=privacy_policy,
        )
        if outcome.degraded:
            return ()
        return tuple(rec.text for rec in outcome.records)
