"""Host-controlled AI memory lifecycle (consent, scope, revisions, deletion, quarantine).

The host owns identity, sharing grants, pending taint review, revisions, and
content-free deletion markers. The underlying backend (Mem0 OSS in live runs,
fake in offline tests) never decides who may read or modify a record.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import wraps
from pathlib import Path
from threading import RLock
from typing import Literal, Protocol
from uuid import uuid4

from sqlalchemy import Engine, delete, insert, select, update

from agent_platform.host.errors import ApprovalConflictError, NotFoundError, PermissionDeniedError
from agent_platform.host.storage.schema import memory_records, memory_suggestions

MemorySource = Literal["user", "local", "web", "email", "external-file", "webhook", "mcp"]
EXTERNAL_TAINT_SOURCES: frozenset[str] = frozenset(
    {"web", "email", "external-file", "webhook", "mcp"}
)

_SECRET_RE = re.compile(
    r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"
    r"|\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,}"
    r"|sk-(?:proj-)?[A-Za-z0-9_-]{16,}"
    r"|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})\b"
    r"|\bBearer\s+[A-Za-z0-9._~+/-]{20,}",
    re.IGNORECASE,
)


def _iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


@dataclass(frozen=True, slots=True)
class StoredMemory:
    """One confirmed memory record owned by `(tenant_id, user_id, owner_agent_id)`."""

    record_id: str
    tenant_id: str
    user_id: str
    owner_agent_id: str
    shared_with_agents: frozenset[str]
    text: str
    revision: int
    source: MemorySource
    owner_locked: bool
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class PendingSuggestion:
    """Expiring memory proposal waiting for explicit user confirmation (never searchable)."""

    suggestion_id: str
    tenant_id: str
    user_id: str
    owner_agent_id: str
    proposed_shared_with: frozenset[str]
    text: str
    source: MemorySource
    expires_at: str
    status: Literal["pending", "kept", "discarded"] = "pending"


@dataclass(frozen=True, slots=True)
class RecallOutcome:
    """Memory lookup result with explicit outage/quarantine disclosure."""

    records: tuple[StoredMemory, ...]
    degraded: bool = False
    reason: str | None = None


class MemoryBackendError(RuntimeError):
    """Raised when the underlying memory backend is locked or unavailable."""


class MemoryBackend(Protocol):
    """Replaceable storage backend contract (implemented by fake now, Mem0 OSS in live runs)."""

    mode: str
    requires_cloud: bool

    def bind_records(self, records: Iterable[StoredMemory]) -> None:
        """Bind authoritative host metadata without performing external I/O."""
        ...

    def close(self) -> None: ...

    def put(self, record: StoredMemory, *, infer: bool = False) -> None:
        """Persist confirmed wording without a second LLM extraction pass when `infer=False`."""
        ...

    def get(self, record_id: str) -> StoredMemory | None: ...

    def delete(self, record_id: str) -> bool: ...

    def list_allowed_ids(
        self,
        *,
        allowed_ids: frozenset[str],
        query: str,
        tenant_id: str,
        user_id: str,
    ) -> list[StoredMemory]:
        """Search strictly within host-approved `allowed_ids`."""
        ...

    def export_snapshot(self) -> dict[str, StoredMemory]: ...

    def restore_snapshot(self, snapshot: dict[str, StoredMemory]) -> None: ...


class FakeMemoryBackend:
    """In-memory test double implementing the exact MemoryBackend contract."""

    def __init__(self) -> None:
        self._records: dict[str, StoredMemory] = {}
        self.infer_calls: int = 0
        self.available: bool = True

    mode = "fake"
    requires_cloud = False

    def bind_records(self, records: Iterable[StoredMemory]) -> None:
        self._records = {rec.record_id: rec for rec in records}

    def close(self) -> None:
        pass

    def _check_available(self) -> None:
        if not self.available:
            raise MemoryBackendError("Memory backend is locked or unavailable.")

    def put(self, record: StoredMemory, *, infer: bool = False) -> None:
        self._check_available()
        if infer:
            self.infer_calls += 1
        self._records[record.record_id] = record

    def get(self, record_id: str) -> StoredMemory | None:
        self._check_available()
        return self._records.get(record_id)

    def delete(self, record_id: str) -> bool:
        self._check_available()
        return self._records.pop(record_id, None) is not None

    def list_allowed_ids(
        self,
        *,
        allowed_ids: frozenset[str],
        query: str,
        tenant_id: str,
        user_id: str,
    ) -> list[StoredMemory]:
        self._check_available()
        terms = [t for t in query.lower().split() if t]
        matches: list[StoredMemory] = []
        for rec_id in allowed_ids:
            rec = self._records.get(rec_id)
            if rec is None or rec.tenant_id != tenant_id or rec.user_id != user_id:
                continue
            haystack = rec.text.lower()
            if not terms or any(term in haystack for term in terms):
                matches.append(rec)
        return sorted(matches, key=lambda r: r.updated_at, reverse=True)

    def export_snapshot(self) -> dict[str, StoredMemory]:
        self._check_available()
        return dict(self._records)

    def restore_snapshot(self, snapshot: dict[str, StoredMemory]) -> None:
        self._check_available()
        self._records = dict(snapshot)


class DeletionJournal:
    """Content-free deletion markers stored independently of routine memory backups."""

    def __init__(self, path: Path) -> None:
        self._path = path.resolve()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists():
            self._write(set())

    def _write(self, deleted_ids: set[str]) -> None:
        tmp = self._path.parent / f".{self._path.name}.{uuid4().hex}.tmp"
        fd = os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"version": 1, "deleted_ids": sorted(deleted_ids)}, handle)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        os.replace(tmp, self._path)

    def load(self) -> set[str]:
        """Load content-free deleted record IDs. Raises on missing/corrupt journal."""
        if not self._path.exists():
            raise MemoryBackendError("Deletion journal is missing; memory quarantined.")
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise MemoryBackendError("Deletion journal unreadable; memory quarantined.") from exc
        if not isinstance(raw, dict) or raw.get("version") != 1:
            raise MemoryBackendError("Deletion journal version mismatch; memory quarantined.")
        ids = raw.get("deleted_ids")
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise MemoryBackendError("Deletion journal corrupt; memory quarantined.")
        return set(ids)

    def record(self, record_id: str) -> None:
        """Append only the opaque record ID (never deleted memory text)."""
        current = self.load()
        current.add(record_id)
        self._write(current)


def _serialized[Result](method: Callable[..., Result]) -> Callable[..., Result]:
    @wraps(method)
    def guarded(self: HostMemoryService, *args, **kwargs) -> Result:
        with self._lock:
            return method(self, *args, **kwargs)

    return guarded


class HostMemoryService:
    """Enforces consent, scope filtering, owner locks, revisions, deletion, and recovery."""

    def __init__(
        self,
        *,
        backend: MemoryBackend,
        journal: DeletionJournal,
        engine: Engine | None = None,
    ) -> None:
        self._lock = RLock()
        self._backend = backend
        self._journal = journal
        self._engine = engine
        self._meta: dict[str, StoredMemory] = {}
        self._pending: dict[str, PendingSuggestion] = {}
        self._quarantined: bool = False
        self._cache: dict[tuple[str, str, str, str], tuple[StoredMemory, ...]] = {}
        if self._engine is not None:
            self._load_from_db()
            self._backend.bind_records(self._meta.values())

    @property
    def mode(self) -> str:
        return getattr(self._backend, "mode", "unknown")

    @_serialized
    def close(self) -> None:
        self._backend.close()

    def require_privacy(self, privacy_policy: str) -> None:
        if self._backend.requires_cloud and privacy_policy != "cloud_allowed":
            raise PermissionDeniedError("Cloud memory is blocked by local-only privacy settings.")

    def _load_from_db(self) -> None:
        assert self._engine is not None
        with self._engine.connect() as conn:
            for row in conn.execute(select(memory_records)).all():
                m = row._mapping
                rec = StoredMemory(
                    record_id=m["record_id"],
                    tenant_id=m["tenant_id"],
                    user_id=m["user_id"],
                    owner_agent_id=m["owner_agent_id"],
                    shared_with_agents=frozenset(json.loads(m["shared_with_json"])),
                    text=m["text"],
                    revision=m["revision"],
                    source=m["source"],
                    owner_locked=bool(m["owner_locked"]),
                    created_at=m["created_at"],
                    updated_at=m["updated_at"],
                )
                self._meta[rec.record_id] = rec
            for row in conn.execute(select(memory_suggestions)).all():
                s = row._mapping
                sug = PendingSuggestion(
                    suggestion_id=s["suggestion_id"],
                    tenant_id=s["tenant_id"],
                    user_id=s["user_id"],
                    owner_agent_id=s["owner_agent_id"],
                    proposed_shared_with=frozenset(json.loads(s["proposed_shared_with_json"])),
                    text=s["text"],
                    source=s["source"],
                    expires_at=s["expires_at"],
                    status=s["status"],
                )
                self._pending[sug.suggestion_id] = sug

    def _persist_record(self, rec: StoredMemory) -> None:
        if self._engine is None:
            return
        values = {
            "tenant_id": rec.tenant_id,
            "user_id": rec.user_id,
            "owner_agent_id": rec.owner_agent_id,
            "shared_with_json": json.dumps(sorted(rec.shared_with_agents)),
            "text": rec.text,
            "revision": rec.revision,
            "source": rec.source,
            "owner_locked": 1 if rec.owner_locked else 0,
            "created_at": rec.created_at,
            "updated_at": rec.updated_at,
        }
        with self._engine.begin() as conn:
            exists = conn.execute(
                select(memory_records.c.record_id).where(
                    memory_records.c.record_id == rec.record_id
                )
            ).first()
            if exists is None:
                conn.execute(insert(memory_records).values(record_id=rec.record_id, **values))
            else:
                conn.execute(
                    update(memory_records)
                    .where(memory_records.c.record_id == rec.record_id)
                    .values(**values)
                )

    def _persist_suggestion(self, sug: PendingSuggestion, *, created_at: str | None = None) -> None:
        if self._engine is None:
            return
        with self._engine.begin() as conn:
            exists = conn.execute(
                select(memory_suggestions.c.suggestion_id).where(
                    memory_suggestions.c.suggestion_id == sug.suggestion_id
                )
            ).first()
            if exists is None:
                conn.execute(
                    insert(memory_suggestions).values(
                        suggestion_id=sug.suggestion_id,
                        tenant_id=sug.tenant_id,
                        user_id=sug.user_id,
                        owner_agent_id=sug.owner_agent_id,
                        proposed_shared_with_json=json.dumps(sorted(sug.proposed_shared_with)),
                        text=sug.text,
                        source=sug.source,
                        expires_at=sug.expires_at,
                        status=sug.status,
                        created_at=created_at or _iso_utc(datetime.now(UTC)),
                    )
                )
            else:
                conn.execute(
                    update(memory_suggestions)
                    .where(memory_suggestions.c.suggestion_id == sug.suggestion_id)
                    .values(status=sug.status)
                )

    def _delete_record_db(self, record_id: str) -> None:
        if self._engine is None:
            return
        with self._engine.begin() as conn:
            conn.execute(delete(memory_records).where(memory_records.c.record_id == record_id))

    def _invalidate_caches(self) -> None:
        self._cache.clear()

    def _is_readable(
        self,
        rec: StoredMemory,
        *,
        tenant_id: str,
        user_id: str,
        agent_id: str,
        deleted_ids: set[str],
    ) -> bool:
        if rec.record_id in deleted_ids:
            return False
        if rec.tenant_id != tenant_id or rec.user_id != user_id:
            return False
        return rec.owner_agent_id == agent_id or agent_id in rec.shared_with_agents

    @_serialized
    def propose(
        self,
        *,
        tenant_id: str,
        user_id: str,
        owner_agent_id: str,
        text: str,
        source: MemorySource,
        now: datetime,
        shared_with_agents: frozenset[str] = frozenset(),
        ttl: timedelta = timedelta(days=7),
    ) -> PendingSuggestion:
        """Queue a candidate memory outside search until explicitly confirmed."""
        cleaned = text.strip()
        if not cleaned or "\x00" in cleaned:
            raise ValueError("Memory proposal must be non-blank and free of NUL bytes.")
        if _SECRET_RE.search(cleaned):
            raise PermissionDeniedError("Refusing to store a possible secret in AI memory.")
        suggestion_id = f"msug_{uuid4().hex}"
        suggestion = PendingSuggestion(
            suggestion_id=suggestion_id,
            tenant_id=tenant_id,
            user_id=user_id,
            owner_agent_id=owner_agent_id,
            proposed_shared_with=shared_with_agents,
            text=cleaned,
            source=source,
            expires_at=_iso_utc(now + ttl),
        )
        self._pending[suggestion_id] = suggestion
        self._persist_suggestion(suggestion, created_at=_iso_utc(now))
        return suggestion

    @_serialized
    def confirm(
        self,
        *,
        tenant_id: str,
        user_id: str,
        suggestion_id: str,
        now: datetime,
        owner_locked: bool = False,
        privacy_policy: str = "local_only",
    ) -> StoredMemory:
        """Confirm exact wording with `infer=False` (no second LLM extraction pass)."""
        self.require_privacy(privacy_policy)
        sug = self._pending.get(suggestion_id)
        if sug is None or sug.tenant_id != tenant_id or sug.user_id != user_id:
            raise NotFoundError("Pending memory suggestion not found.")
        if sug.status != "pending":
            raise ApprovalConflictError("Suggestion was already resolved.")
        if datetime.fromisoformat(sug.expires_at) <= now:
            raise ApprovalConflictError("Memory suggestion expired. Create a new suggestion.")
        stamp = _iso_utc(now)
        record = StoredMemory(
            record_id=f"mem_{uuid4().hex}",
            tenant_id=tenant_id,
            user_id=user_id,
            owner_agent_id=sug.owner_agent_id,
            shared_with_agents=sug.proposed_shared_with,
            text=sug.text,
            revision=1,
            source=sug.source,
            owner_locked=owner_locked,
            created_at=stamp,
            updated_at=stamp,
        )
        self._backend.put(record, infer=False)
        self._meta[record.record_id] = record
        self._persist_record(record)
        kept = PendingSuggestion(
            suggestion_id=sug.suggestion_id,
            tenant_id=sug.tenant_id,
            user_id=sug.user_id,
            owner_agent_id=sug.owner_agent_id,
            proposed_shared_with=sug.proposed_shared_with,
            text=sug.text,
            source=sug.source,
            expires_at=sug.expires_at,
            status="kept",
        )
        self._pending[suggestion_id] = kept
        self._persist_suggestion(kept)
        self._invalidate_caches()
        return record

    @_serialized
    def revise(
        self,
        *,
        tenant_id: str,
        user_id: str,
        record_id: str,
        expected_revision: int,
        new_text: str,
        actor: Literal["user", "agent"],
        now: datetime,
        privacy_policy: str = "local_only",
    ) -> StoredMemory:
        """Conditionally update a memory; enforce owner locks and reject stale revisions."""
        self.require_privacy(privacy_policy)
        current = self._meta.get(record_id)
        if current is None or current.tenant_id != tenant_id or current.user_id != user_id:
            raise NotFoundError("Memory record not found.")
        if current.revision != expected_revision:
            raise ApprovalConflictError("Memory revision is stale.")
        if current.owner_locked and actor != "user":
            raise PermissionDeniedError("Owner-locked memory can only be modified by the user.")
        cleaned = new_text.strip()
        if not cleaned or _SECRET_RE.search(cleaned):
            raise PermissionDeniedError("Revised memory rejected by safety check.")
        updated = StoredMemory(
            record_id=current.record_id,
            tenant_id=current.tenant_id,
            user_id=current.user_id,
            owner_agent_id=current.owner_agent_id,
            shared_with_agents=current.shared_with_agents,
            text=cleaned,
            revision=current.revision + 1,
            source=current.source,
            owner_locked=current.owner_locked,
            created_at=current.created_at,
            updated_at=_iso_utc(now),
        )
        self._backend.put(updated, infer=False)
        self._meta[record_id] = updated
        self._persist_record(updated)
        self._invalidate_caches()
        return updated

    @_serialized
    def grant_share(
        self,
        *,
        tenant_id: str,
        user_id: str,
        record_id: str,
        target_agent_id: str,
        now: datetime,
        privacy_policy: str = "local_only",
    ) -> StoredMemory:
        """Explicitly share a confirmed memory with another agent owned by the same user."""
        self.require_privacy(privacy_policy)
        cleaned_target = target_agent_id.strip()
        if not cleaned_target:
            raise ValueError("Target agent_id cannot be blank.")
        current = self._meta.get(record_id)
        if current is None or current.tenant_id != tenant_id or current.user_id != user_id:
            raise NotFoundError("Memory record not found.")
        updated = StoredMemory(
            record_id=current.record_id,
            tenant_id=current.tenant_id,
            user_id=current.user_id,
            owner_agent_id=current.owner_agent_id,
            shared_with_agents=current.shared_with_agents | {cleaned_target},
            text=current.text,
            revision=current.revision + 1,
            source=current.source,
            owner_locked=current.owner_locked,
            created_at=current.created_at,
            updated_at=_iso_utc(now),
        )
        self._backend.put(updated, infer=False)
        self._meta[record_id] = updated
        self._persist_record(updated)
        self._invalidate_caches()
        return updated

    @_serialized
    def revoke_share(
        self,
        *,
        tenant_id: str,
        user_id: str,
        record_id: str,
        target_agent_id: str,
        now: datetime,
        privacy_policy: str = "local_only",
    ) -> StoredMemory:
        """Revoke shared access immediately and purge cached results."""
        self.require_privacy(privacy_policy)
        current = self._meta.get(record_id)
        if current is None or current.tenant_id != tenant_id or current.user_id != user_id:
            raise NotFoundError("Memory record not found.")
        updated = StoredMemory(
            record_id=current.record_id,
            tenant_id=current.tenant_id,
            user_id=current.user_id,
            owner_agent_id=current.owner_agent_id,
            shared_with_agents=current.shared_with_agents - {target_agent_id},
            text=current.text,
            revision=current.revision + 1,
            source=current.source,
            owner_locked=current.owner_locked,
            created_at=current.created_at,
            updated_at=_iso_utc(now),
        )
        self._backend.put(updated, infer=False)
        self._meta[record_id] = updated
        self._persist_record(updated)
        self._invalidate_caches()
        return updated

    @_serialized
    def forget(self, *, tenant_id: str, user_id: str, record_id: str) -> None:
        """Deny reads immediately, record content-free deletion marker, purge backend & caches."""
        current = self._meta.get(record_id)
        if current is None or current.tenant_id != tenant_id or current.user_id != user_id:
            raise NotFoundError("Memory record not found.")
        self._journal.record(record_id)
        self._meta.pop(record_id, None)
        self._delete_record_db(record_id)
        self._invalidate_caches()
        self._backend.delete(record_id)

    @_serialized
    def recall(
        self,
        *,
        tenant_id: str,
        user_id: str,
        agent_id: str,
        query: str,
        privacy_policy: str = "local_only",
    ) -> RecallOutcome:
        """Filter allowed IDs before search, recheck grants after, degrade cleanly on outage."""
        if self._backend.requires_cloud and privacy_policy != "cloud_allowed":
            return RecallOutcome(records=(), degraded=True, reason="blocked_by_privacy")
        if self._quarantined:
            return RecallOutcome(records=(), degraded=True, reason="memory_quarantined")
        try:
            deleted_ids = self._journal.load()
        except MemoryBackendError:
            self._quarantined = True
            return RecallOutcome(records=(), degraded=True, reason="deletion_journal_unavailable")

        allowed_ids = frozenset(
            rec.record_id
            for rec in self._meta.values()
            if self._is_readable(
                rec,
                tenant_id=tenant_id,
                user_id=user_id,
                agent_id=agent_id,
                deleted_ids=deleted_ids,
            )
        )
        if not allowed_ids:
            return RecallOutcome(records=(), degraded=False)

        cache_key = (tenant_id, user_id, agent_id, query)
        if cache_key in self._cache:
            cached = tuple(r for r in self._cache[cache_key] if r.record_id in allowed_ids)
            return RecallOutcome(records=cached, degraded=False)

        try:
            found = self._backend.list_allowed_ids(
                allowed_ids=allowed_ids, query=query, tenant_id=tenant_id, user_id=user_id
            )
        except MemoryBackendError:
            return RecallOutcome(records=(), degraded=True, reason="memory_backend_unavailable")

        # Recheck host authorization & revision on every returned item before exposing.
        verified = tuple(
            rec
            for rec in found
            if rec.record_id in allowed_ids
            and rec.record_id in self._meta
            and rec.revision == self._meta[rec.record_id].revision
        )
        self._cache[cache_key] = verified
        return RecallOutcome(records=verified, degraded=False)

    @_serialized
    def list_records(self, *, tenant_id: str, user_id: str) -> list[StoredMemory]:
        """List confirmed memories belonging strictly to `(tenant_id, user_id)`."""
        try:
            deleted_ids = self._journal.load()
        except MemoryBackendError:
            return []
        return sorted(
            (
                rec
                for rec in self._meta.values()
                if rec.tenant_id == tenant_id
                and rec.user_id == user_id
                and rec.record_id not in deleted_ids
            ),
            key=lambda r: r.updated_at,
            reverse=True,
        )

    @_serialized
    def list_pending(self, *, tenant_id: str, user_id: str) -> list[PendingSuggestion]:
        """List unresolved memory suggestions owned by `(tenant_id, user_id)`."""
        return sorted(
            (
                sug
                for sug in self._pending.values()
                if sug.tenant_id == tenant_id and sug.user_id == user_id and sug.status == "pending"
            ),
            key=lambda s: s.expires_at,
        )

    @_serialized
    def discard(self, *, tenant_id: str, user_id: str, suggestion_id: str) -> None:
        """Discard a pending suggestion without writing it to searchable memory."""
        sug = self._pending.get(suggestion_id)
        if sug is None or sug.tenant_id != tenant_id or sug.user_id != user_id:
            raise NotFoundError("Pending memory suggestion not found.")
        if sug.status != "pending":
            raise ApprovalConflictError("Suggestion was already resolved.")
        discarded = PendingSuggestion(
            suggestion_id=sug.suggestion_id,
            tenant_id=sug.tenant_id,
            user_id=sug.user_id,
            owner_agent_id=sug.owner_agent_id,
            proposed_shared_with=sug.proposed_shared_with,
            text=sug.text,
            source=sug.source,
            expires_at=sug.expires_at,
            status="discarded",
        )
        self._pending[suggestion_id] = discarded
        self._persist_suggestion(discarded)

    @_serialized
    def restore_backup_and_reapply_deletions(
        self,
        snapshot: dict[str, StoredMemory],
        privacy_policy: str = "local_only",
    ) -> int:
        """Restore a backup and purge any record present in the independent deletion journal."""
        self.require_privacy(privacy_policy)
        try:
            deleted_ids = self._journal.load()
        except MemoryBackendError:
            self._quarantined = True
            return 0

        self._backend.restore_snapshot(snapshot)
        self._meta = dict(snapshot)
        purged = 0
        for rec_id in deleted_ids:
            if rec_id in self._meta:
                self._meta.pop(rec_id, None)
                purged += 1
            self._delete_record_db(rec_id)
            self._backend.delete(rec_id)
        for rec in self._meta.values():
            self._persist_record(rec)
        self._invalidate_caches()
        self._quarantined = False
        return purged
