"""Owner-scoped conversation store with 10-day inactivity expiry and tombstone safety."""

from __future__ import annotations

import hashlib
import json
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Any, Literal
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import Engine, and_, delete, insert, or_, select, true, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from agent_platform.agents.life_agent.context import (
    HISTORY_MAX_EXCHANGES,
    ConversationExchange,
)
from agent_platform.host.errors import NotFoundError, RecordConflictError, RequestKeyConflictError
from agent_platform.host.storage.schema import (
    conversation_settings,
    conversation_turns,
    conversations,
)
from agent_platform.host.storage.transactions import write_transaction
from agent_platform.shared.calendar_evidence import CalendarReadEvidence

DEFAULT_RETENTION_DAYS = 10
ACTIVE_CLAIM_TTL = timedelta(minutes=5)
MAX_LIST_LIMIT = 50
MAX_TURN_LIMIT = 100
_TITLE_MAX_LEN = 60

TurnStatus = Literal["processing", "completed", "awaiting_approval", "failed", "unknown"]
RETAINED_SEPARATELY = (
    "tasks",
    "reminders",
    "receipts",
    "approvals",
    "checkpoints",
    "backups",
    "external_providers",
)


def _iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def _parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _hash_input(*, text: str, mode: str) -> str:
    payload = json.dumps([text, mode], separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _derive_title(text: str) -> str:
    compact = " ".join(text.split())
    if not compact:
        return "New conversation"
    return compact[:_TITLE_MAX_LEN] if len(compact) <= _TITLE_MAX_LEN else f"{compact[:57]}..."


@dataclass(frozen=True, slots=True)
class ConversationSummary:
    conversation_id: str
    title: str
    revision: int
    next_sequence: int
    created_at: str
    last_activity_at: str
    updated_at: str
    has_active_turn: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "conversation_id": self.conversation_id,
            "title": self.title,
            "revision": self.revision,
            "next_sequence": self.next_sequence,
            "created_at": self.created_at,
            "last_activity_at": self.last_activity_at,
            "updated_at": self.updated_at,
            "has_active_turn": self.has_active_turn,
        }


@dataclass(frozen=True, slots=True)
class TurnRecord:
    turn_id: str
    conversation_id: str
    request_key: str
    request_id: str
    sequence: int
    mode: str
    source: str
    privacy_policy: str
    user_text: str
    assistant_reply: str | None
    status: TurnStatus
    used_skill: str | None
    operation_ids: tuple[str, ...]
    suggested_tasks: tuple[str, ...]
    suggested_reminders: tuple[dict[str, str], ...]
    approval_id: str | None
    approval_revision: int | None
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "turn_id": self.turn_id,
            "conversation_id": self.conversation_id,
            "request_key": self.request_key,
            "request_id": self.request_id,
            "sequence": self.sequence,
            "mode": self.mode,
            "source": self.source,
            "privacy_policy": self.privacy_policy,
            "user_text": self.user_text,
            "assistant_reply": self.assistant_reply,
            "status": self.status,
            "used_skill": self.used_skill,
            "operation_ids": list(self.operation_ids),
            "suggested_tasks": list(self.suggested_tasks),
            "suggested_reminders": list(self.suggested_reminders),
            "approval_id": self.approval_id,
            "approval_revision": self.approval_revision,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True, slots=True)
class ClaimOutcome:
    status: Literal["claimed", "existing"]
    turn: TurnRecord
    claim_id: str | None


def _row_to_summary(row: Any, *, now: datetime) -> ConversationSummary:
    m = row._mapping
    expires = m["active_claim_expires_at"]
    active = bool(m["active_claim_id"] and expires and _parse_iso(expires) > now.astimezone(UTC))
    return ConversationSummary(
        conversation_id=m["conversation_id"],
        title=m["title"],
        revision=m["revision"],
        next_sequence=m["next_sequence"],
        created_at=m["created_at"],
        last_activity_at=m["last_activity_at"],
        updated_at=m["updated_at"],
        has_active_turn=active,
    )


def _row_to_turn(row: Any) -> TurnRecord:
    m = row._mapping
    op_ids = json.loads(m["operation_ids_json"] or "[]")
    s_tasks = json.loads(m["suggested_tasks_json"] or "[]")
    s_rems = json.loads(m["suggested_reminders_json"] or "[]")
    return TurnRecord(
        turn_id=m["turn_id"],
        conversation_id=m["conversation_id"],
        request_key=m["request_key"],
        request_id=m["request_id"],
        sequence=m["sequence"],
        mode=m["mode"],
        source=m["source"],
        privacy_policy=m["privacy_policy"],
        user_text=m["user_text"],
        assistant_reply=m["assistant_reply"],
        status=m["status"],
        used_skill=m["used_skill"],
        operation_ids=tuple(str(x) for x in op_ids) if isinstance(op_ids, list) else (),
        suggested_tasks=tuple(str(x) for x in s_tasks) if isinstance(s_tasks, list) else (),
        suggested_reminders=tuple(x for x in s_rems if isinstance(x, dict))
        if isinstance(s_rems, list)
        else (),
        approval_id=m["approval_id"],
        approval_revision=m["approval_revision"],
        created_at=m["created_at"],
        updated_at=m["updated_at"],
    )


class ConversationStore:
    """Authoritative SQLite store for saved conversations and persistence opt-out."""

    def __init__(
        self,
        engine: Engine,
        *,
        retention_days: int = DEFAULT_RETENTION_DAYS,
        claim_ttl: timedelta = ACTIVE_CLAIM_TTL,
    ) -> None:
        if retention_days < 1:
            raise ValueError("retention_days must be >= 1")
        self._engine = engine
        self._retention_days = retention_days
        self._claim_ttl = claim_ttl
        # Single-worker host: an executing thread must never be mistaken for a crash.
        self._running_claims: set[str] = set()
        self._running_lock = Lock()

    def mark_running(self, claim_id: str) -> None:
        with self._running_lock:
            self._running_claims.add(claim_id)

    def mark_stopped(self, claim_id: str) -> None:
        with self._running_lock:
            self._running_claims.discard(claim_id)

    @property
    def retention_days(self) -> int:
        return self._retention_days

    def get_settings(
        self,
        *,
        tenant_id: str,
        user_id: str,
        account_id: str,
    ) -> dict[str, Any]:
        with self._engine.connect() as conn:
            row = conn.execute(
                select(conversation_settings.c.persistence_enabled).where(
                    and_(
                        conversation_settings.c.tenant_id == tenant_id,
                        conversation_settings.c.user_id == user_id,
                        conversation_settings.c.account_id == account_id,
                    )
                )
            ).first()
        enabled = True if row is None else bool(row[0])
        return {
            "persistence_enabled": enabled,
            "retention_days": self._retention_days,
            "retained_separately": list(RETAINED_SEPARATELY),
        }

    def set_persistence(
        self,
        *,
        tenant_id: str,
        user_id: str,
        account_id: str,
        enabled: bool,
        now: datetime,
    ) -> dict[str, Any]:
        stamp = _iso_utc(now)
        stmt = sqlite_insert(conversation_settings).values(
            tenant_id=tenant_id,
            user_id=user_id,
            account_id=account_id,
            persistence_enabled=enabled,
            updated_at=stamp,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["tenant_id", "user_id", "account_id"],
            set_={"persistence_enabled": enabled, "updated_at": stamp},
        )
        with write_transaction(self._engine) as conn:
            conn.execute(stmt)
        return {
            "persistence_enabled": enabled,
            "retention_days": self._retention_days,
            "retained_separately": list(RETAINED_SEPARATELY),
        }

    def _prune_expired_conn(
        self,
        conn: Any,
        *,
        now: datetime,
        tenant_id: str | None = None,
        user_id: str | None = None,
        account_id: str | None = None,
        agent_id: str | None = None,
    ) -> int:
        cutoff = _iso_utc(now - timedelta(days=self._retention_days))
        stamp = _iso_utc(now)
        filters = [
            conversations.c.deleted_at.is_(None),
            conversations.c.last_activity_at <= cutoff,
        ]
        if tenant_id is not None:
            filters.append(conversations.c.tenant_id == tenant_id)
        if user_id is not None:
            filters.append(conversations.c.user_id == user_id)
        if account_id is not None:
            filters.append(conversations.c.account_id == account_id)
        if agent_id is not None:
            filters.append(conversations.c.agent_id == agent_id)
        expired_ids = list(
            conn.execute(select(conversations.c.conversation_id).where(and_(*filters)))
            .scalars()
            .all()
        )
        if not expired_ids:
            return 0
        conn.execute(
            delete(conversation_turns).where(conversation_turns.c.conversation_id.in_(expired_ids))
        )
        conn.execute(
            update(conversations)
            .where(conversations.c.conversation_id.in_(expired_ids))
            .values(
                title="",
                active_claim_id=None,
                active_claim_expires_at=None,
                deleted_at=stamp,
                updated_at=stamp,
                revision=conversations.c.revision + 1,
            )
        )
        return len(expired_ids)

    def prune_expired(
        self,
        *,
        now: datetime,
        tenant_id: str | None = None,
        user_id: str | None = None,
        account_id: str | None = None,
        agent_id: str | None = None,
    ) -> int:
        """Delete turns and tombstone conversations idle for at least `retention_days`."""
        with write_transaction(self._engine) as conn:
            return self._prune_expired_conn(
                conn,
                now=now,
                tenant_id=tenant_id,
                user_id=user_id,
                account_id=account_id,
                agent_id=agent_id,
            )

    def get_or_create_active_conversation(
        self,
        *,
        tenant_id: str,
        user_id: str,
        account_id: str,
        agent_id: str,
        now: datetime,
        title: str | None = None,
    ) -> tuple[ConversationSummary, bool]:
        """Return the single active conversation for this scope, creating one only if absent.

        Returns `(summary, created)`. Safe under concurrent callers via SQLite write lock.
        """
        stamp = _iso_utc(now)
        with write_transaction(self._engine) as conn:
            self._prune_expired_conn(
                conn,
                now=now,
                tenant_id=tenant_id,
                user_id=user_id,
                account_id=account_id,
                agent_id=agent_id,
            )
            existing = conn.execute(
                select(conversations)
                .where(
                    and_(
                        conversations.c.tenant_id == tenant_id,
                        conversations.c.user_id == user_id,
                        conversations.c.account_id == account_id,
                        conversations.c.agent_id == agent_id,
                        conversations.c.deleted_at.is_(None),
                    )
                )
                .order_by(
                    conversations.c.last_activity_at.desc(),
                    conversations.c.conversation_id.desc(),
                )
                .limit(1)
            ).first()
            if existing is not None:
                return _row_to_summary(existing, now=now), False

            conv_id = f"conv_{uuid4().hex}"
            clean_title = _derive_title(title) if title else "Life Agent chat"
            conn.execute(
                insert(conversations).values(
                    conversation_id=conv_id,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    account_id=account_id,
                    agent_id=agent_id,
                    title=clean_title,
                    revision=1,
                    next_sequence=1,
                    active_claim_id=None,
                    active_claim_expires_at=None,
                    deleted_at=None,
                    created_at=stamp,
                    last_activity_at=stamp,
                    updated_at=stamp,
                )
            )
            row = conn.execute(
                select(conversations).where(conversations.c.conversation_id == conv_id)
            ).one()
        return _row_to_summary(row, now=now), True

    def clear_all_conversations(
        self,
        *,
        tenant_id: str,
        user_id: str,
        account_id: str,
        agent_id: str,
        now: datetime,
    ) -> int:
        """Delete all turns and tombstone every active conversation for this scope."""
        stamp = _iso_utc(now)
        with write_transaction(self._engine) as conn:
            active_ids = [
                r[0]
                for r in conn.execute(
                    select(conversations.c.conversation_id).where(
                        and_(
                            conversations.c.tenant_id == tenant_id,
                            conversations.c.user_id == user_id,
                            conversations.c.account_id == account_id,
                            conversations.c.agent_id == agent_id,
                            conversations.c.deleted_at.is_(None),
                        )
                    )
                ).all()
            ]
            if not active_ids:
                return 0
            conn.execute(
                delete(conversation_turns).where(
                    conversation_turns.c.conversation_id.in_(active_ids)
                )
            )
            conn.execute(
                update(conversations)
                .where(conversations.c.conversation_id.in_(active_ids))
                .values(
                    deleted_at=stamp,
                    updated_at=stamp,
                    active_claim_id=None,
                    active_claim_expires_at=None,
                    title="",
                    revision=conversations.c.revision + 1,
                )
            )
            return len(active_ids)

    def create_conversation(
        self,
        *,
        tenant_id: str,
        user_id: str,
        account_id: str,
        agent_id: str,
        now: datetime,
        title: str | None = None,
    ) -> ConversationSummary:
        stamp = _iso_utc(now)
        conv_id = f"conv_{uuid4().hex}"
        clean_title = _derive_title(title) if title else "New conversation"
        with write_transaction(self._engine) as conn:
            self._prune_expired_conn(
                conn,
                now=now,
                tenant_id=tenant_id,
                user_id=user_id,
                account_id=account_id,
                agent_id=agent_id,
            )
            conn.execute(
                insert(conversations).values(
                    conversation_id=conv_id,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    account_id=account_id,
                    agent_id=agent_id,
                    title=clean_title,
                    revision=1,
                    next_sequence=1,
                    active_claim_id=None,
                    active_claim_expires_at=None,
                    deleted_at=None,
                    created_at=stamp,
                    last_activity_at=stamp,
                    updated_at=stamp,
                )
            )
            row = conn.execute(
                select(conversations).where(conversations.c.conversation_id == conv_id)
            ).one()
        return _row_to_summary(row, now=now)

    def list_conversations(
        self,
        *,
        tenant_id: str,
        user_id: str,
        account_id: str,
        agent_id: str,
        now: datetime,
        limit: int = 20,
        cursor: str | None = None,
    ) -> tuple[list[ConversationSummary], str | None]:
        page_size = max(1, min(limit, MAX_LIST_LIMIT))
        with write_transaction(self._engine) as conn:
            self._prune_expired_conn(
                conn,
                now=now,
                tenant_id=tenant_id,
                user_id=user_id,
                account_id=account_id,
                agent_id=agent_id,
            )
            filters = [
                conversations.c.tenant_id == tenant_id,
                conversations.c.user_id == user_id,
                conversations.c.account_id == account_id,
                conversations.c.agent_id == agent_id,
                conversations.c.deleted_at.is_(None),
            ]
            if cursor:
                try:
                    cur_ts, cur_id = cursor.split("|", 1)
                except ValueError as exc:
                    raise ValueError("Invalid pagination cursor.") from exc
                filters.append(
                    or_(
                        conversations.c.last_activity_at < cur_ts,
                        and_(
                            conversations.c.last_activity_at == cur_ts,
                            conversations.c.conversation_id < cur_id,
                        ),
                    )
                )
            rows = conn.execute(
                select(conversations)
                .where(and_(*filters))
                .order_by(
                    conversations.c.last_activity_at.desc(),
                    conversations.c.conversation_id.desc(),
                )
                .limit(page_size + 1)
            ).all()
        has_more = len(rows) > page_size
        page = [_row_to_summary(r, now=now) for r in rows[:page_size]]
        next_cursor = (
            f"{page[-1].last_activity_at}|{page[-1].conversation_id}" if has_more and page else None
        )
        return page, next_cursor

    def get_conversation(
        self,
        *,
        tenant_id: str,
        user_id: str,
        account_id: str,
        agent_id: str,
        conversation_id: str,
        now: datetime,
        limit: int = 50,
        before_sequence: int | None = None,
    ) -> tuple[ConversationSummary, list[TurnRecord], int | None]:
        page_size = max(1, min(limit, MAX_TURN_LIMIT))
        with write_transaction(self._engine) as conn:
            self._prune_expired_conn(
                conn,
                now=now,
                tenant_id=tenant_id,
                user_id=user_id,
                account_id=account_id,
                agent_id=agent_id,
            )
            conv_row = conn.execute(
                select(conversations).where(
                    and_(
                        conversations.c.conversation_id == conversation_id,
                        conversations.c.tenant_id == tenant_id,
                        conversations.c.user_id == user_id,
                        conversations.c.account_id == account_id,
                        conversations.c.agent_id == agent_id,
                        conversations.c.deleted_at.is_(None),
                    )
                )
            ).first()
            if conv_row is None:
                raise NotFoundError("Conversation not found.")
            turn_filters = [
                conversation_turns.c.conversation_id == conversation_id,
                conversation_turns.c.tenant_id == tenant_id,
                conversation_turns.c.user_id == user_id,
                conversation_turns.c.account_id == account_id,
                conversation_turns.c.agent_id == agent_id,
            ]
            if before_sequence is not None:
                turn_filters.append(conversation_turns.c.sequence < before_sequence)
            rows = conn.execute(
                select(conversation_turns)
                .where(and_(*turn_filters))
                .order_by(conversation_turns.c.sequence.desc())
                .limit(page_size + 1)
            ).all()
        has_more = len(rows) > page_size
        page_desc = rows[:page_size]
        turns = [_row_to_turn(r) for r in reversed(page_desc)]
        next_before = turns[0].sequence if has_more and turns else None
        return _row_to_summary(conv_row, now=now), turns, next_before

    def get_context_exchanges(
        self,
        *,
        tenant_id: str,
        user_id: str,
        account_id: str,
        agent_id: str,
        conversation_id: str,
        before_sequence: int,
        now: datetime,
        limit: int = HISTORY_MAX_EXCHANGES,
        privacy_policy: str = "local_only",
    ) -> tuple[ConversationExchange, ...]:
        """Return bounded eligible prior exchanges strictly before `before_sequence`."""
        page_size = max(1, min(limit, HISTORY_MAX_EXCHANGES))
        with write_transaction(self._engine) as conn:
            self._prune_expired_conn(
                conn,
                now=now,
                tenant_id=tenant_id,
                user_id=user_id,
                account_id=account_id,
                agent_id=agent_id,
            )
            exists = conn.execute(
                select(conversations.c.conversation_id).where(
                    and_(
                        conversations.c.conversation_id == conversation_id,
                        conversations.c.tenant_id == tenant_id,
                        conversations.c.user_id == user_id,
                        conversations.c.account_id == account_id,
                        conversations.c.agent_id == agent_id,
                        conversations.c.deleted_at.is_(None),
                    )
                )
            ).first()
            if exists is None:
                return ()
            rows = conn.execute(
                select(conversation_turns)
                .where(
                    and_(
                        conversation_turns.c.conversation_id == conversation_id,
                        conversation_turns.c.tenant_id == tenant_id,
                        conversation_turns.c.user_id == user_id,
                        conversation_turns.c.account_id == account_id,
                        conversation_turns.c.agent_id == agent_id,
                        conversation_turns.c.sequence < before_sequence,
                        conversation_turns.c.status.in_(["completed", "awaiting_approval"]),
                        conversation_turns.c.assistant_reply.is_not(None),
                        # A later cloud-enabled turn is not retroactive consent.
                        (conversation_turns.c.privacy_policy == "cloud_allowed")
                        if privacy_policy == "cloud_allowed"
                        else true(),
                    )
                )
                .order_by(conversation_turns.c.sequence.desc())
                .limit(page_size)
            ).all()
        exchanges: list[ConversationExchange] = []
        for row in reversed(rows):
            t = _row_to_turn(row)
            if not t.assistant_reply:
                continue
            calendar_read = None
            if raw_evidence := row._mapping["calendar_read_json"]:
                # Invalid metadata must not break an otherwise usable thread.
                with suppress(ValidationError):
                    calendar_read = CalendarReadEvidence.model_validate_json(raw_evidence)
            exchanges.append(
                ConversationExchange(
                    sequence=t.sequence,
                    user_text=t.user_text,
                    assistant_reply=t.assistant_reply,
                    status=t.status,
                    source=t.source,
                    operation_ids=t.operation_ids,
                    calendar_read=calendar_read,
                    used_external_tools=bool(row._mapping["used_external_tools"]),
                )
            )
        return tuple(exchanges)

    def delete_conversation(
        self,
        *,
        tenant_id: str,
        user_id: str,
        account_id: str,
        agent_id: str,
        conversation_id: str,
        now: datetime,
    ) -> None:
        stamp = _iso_utc(now)
        with write_transaction(self._engine) as conn:
            row = conn.execute(
                select(conversations.c.conversation_id, conversations.c.deleted_at).where(
                    and_(
                        conversations.c.conversation_id == conversation_id,
                        conversations.c.tenant_id == tenant_id,
                        conversations.c.user_id == user_id,
                        conversations.c.account_id == account_id,
                        conversations.c.agent_id == agent_id,
                    )
                )
            ).first()
            if row is None or row[1] is not None:
                raise NotFoundError("Conversation not found.")
            conn.execute(
                delete(conversation_turns).where(
                    conversation_turns.c.conversation_id == conversation_id
                )
            )
            conn.execute(
                update(conversations)
                .where(conversations.c.conversation_id == conversation_id)
                .values(
                    title="",
                    active_claim_id=None,
                    active_claim_expires_at=None,
                    deleted_at=stamp,
                    updated_at=stamp,
                    revision=conversations.c.revision + 1,
                )
            )

    def claim_turn(
        self,
        *,
        tenant_id: str,
        user_id: str,
        account_id: str,
        agent_id: str,
        conversation_id: str,
        request_key: str,
        request_id: str,
        text: str,
        mode: str,
        source: str,
        privacy_policy: str,
        now: datetime,
    ) -> ClaimOutcome:
        """Atomically reserve one active turn slot or return the existing durable turn."""
        stamp = _iso_utc(now)
        input_hash = _hash_input(text=text, mode=mode)
        with write_transaction(self._engine) as conn:
            self._prune_expired_conn(
                conn,
                now=now,
                tenant_id=tenant_id,
                user_id=user_id,
                account_id=account_id,
                agent_id=agent_id,
            )
            existing_row = conn.execute(
                select(conversation_turns).where(
                    and_(
                        conversation_turns.c.tenant_id == tenant_id,
                        conversation_turns.c.user_id == user_id,
                        conversation_turns.c.request_key == request_key,
                    )
                )
            ).first()
            if existing_row is not None:
                m = existing_row._mapping
                if (
                    m["conversation_id"] != conversation_id
                    or m["input_hash"] != input_hash
                    or m["account_id"] != account_id
                    or m["agent_id"] != agent_id
                ):
                    raise RequestKeyConflictError(
                        "Request key was already used for a different message or conversation."
                    )
                return ClaimOutcome(
                    status="existing", turn=_row_to_turn(existing_row), claim_id=None
                )

            conv_row = conn.execute(
                select(conversations).where(
                    and_(
                        conversations.c.conversation_id == conversation_id,
                        conversations.c.tenant_id == tenant_id,
                        conversations.c.user_id == user_id,
                        conversations.c.account_id == account_id,
                        conversations.c.agent_id == agent_id,
                        conversations.c.deleted_at.is_(None),
                    )
                )
            ).first()
            if conv_row is None:
                raise NotFoundError("Conversation not found.")
            conv = conv_row._mapping

            active_claim = conv["active_claim_id"]
            active_exp = conv["active_claim_expires_at"]
            with self._running_lock:
                running = active_claim in self._running_claims
            if active_claim and (
                running or (active_exp and _parse_iso(active_exp) > now.astimezone(UTC))
            ):
                raise RecordConflictError(
                    "Another message is still processing in this conversation. Wait and refresh."
                )

            # Crash recovery: expire stale processing turns as `unknown`; never replay writes.
            if active_claim:
                conn.execute(
                    update(conversation_turns)
                    .where(
                        and_(
                            conversation_turns.c.conversation_id == conversation_id,
                            conversation_turns.c.status == "processing",
                        )
                    )
                    .values(
                        status="unknown",
                        assistant_reply=(
                            "Interrupted before completion. Check Tasks, Reminders, or Activity "
                            "before retrying."
                        ),
                        updated_at=stamp,
                    )
                )

            seq = int(conv["next_sequence"])
            claim_id = f"clm_{uuid4().hex}"
            turn_id = f"turn_{uuid4().hex}"
            claim_exp = _iso_utc(now + self._claim_ttl)
            conn.execute(
                insert(conversation_turns).values(
                    turn_id=turn_id,
                    conversation_id=conversation_id,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    account_id=account_id,
                    agent_id=agent_id,
                    request_key=request_key,
                    request_id=request_id,
                    sequence=seq,
                    mode=mode,
                    source=source,
                    privacy_policy=privacy_policy,
                    user_text=text,
                    assistant_reply=None,
                    status="processing",
                    used_skill=None,
                    operation_ids_json="[]",
                    suggested_tasks_json="[]",
                    suggested_reminders_json="[]",
                    approval_id=None,
                    approval_revision=None,
                    input_hash=input_hash,
                    created_at=stamp,
                    updated_at=stamp,
                )
            )
            new_title = (
                _derive_title(text)
                if seq == 1 and conv["title"] == "New conversation"
                else conv["title"]
            )
            conn.execute(
                update(conversations)
                .where(conversations.c.conversation_id == conversation_id)
                .values(
                    title=new_title,
                    next_sequence=seq + 1,
                    revision=int(conv["revision"]) + 1,
                    active_claim_id=claim_id,
                    active_claim_expires_at=claim_exp,
                    last_activity_at=stamp,
                    updated_at=stamp,
                )
            )
            turn_row = conn.execute(
                select(conversation_turns).where(conversation_turns.c.turn_id == turn_id)
            ).one()
        return ClaimOutcome(status="claimed", turn=_row_to_turn(turn_row), claim_id=claim_id)

    def complete_turn(
        self,
        *,
        tenant_id: str,
        user_id: str,
        account_id: str,
        agent_id: str,
        conversation_id: str,
        turn_id: str,
        claim_id: str,
        status: TurnStatus,
        assistant_reply: str | None,
        used_skill: str | None = None,
        operation_ids: tuple[str, ...] = (),
        suggested_tasks: tuple[str, ...] = (),
        suggested_reminders: tuple[dict[str, str], ...] = (),
        approval_id: str | None = None,
        approval_revision: int | None = None,
        calendar_read: CalendarReadEvidence | None = None,
        used_external_tools: bool = False,
        now: datetime,
    ) -> TurnRecord | None:
        """Persist a turn's final state unless the conversation was deleted in flight."""
        stamp = _iso_utc(now)
        with write_transaction(self._engine) as conn:
            conv_row = conn.execute(
                select(
                    conversations.c.deleted_at,
                    conversations.c.active_claim_id,
                    conversations.c.revision,
                ).where(
                    and_(
                        conversations.c.conversation_id == conversation_id,
                        conversations.c.tenant_id == tenant_id,
                        conversations.c.user_id == user_id,
                        conversations.c.account_id == account_id,
                        conversations.c.agent_id == agent_id,
                    )
                )
            ).first()
            # Tombstone check: never resurrect content after deletion or expiry.
            if conv_row is None or conv_row[0] is not None or conv_row[1] != claim_id:
                return None
            turn_res = conn.execute(
                update(conversation_turns)
                .where(
                    and_(
                        conversation_turns.c.turn_id == turn_id,
                        conversation_turns.c.conversation_id == conversation_id,
                        conversation_turns.c.tenant_id == tenant_id,
                        conversation_turns.c.user_id == user_id,
                        conversation_turns.c.account_id == account_id,
                        conversation_turns.c.agent_id == agent_id,
                        conversation_turns.c.status == "processing",
                    )
                )
                .values(
                    status=status,
                    assistant_reply=assistant_reply,
                    calendar_read_json=calendar_read.model_dump_json() if calendar_read else None,
                    used_external_tools=used_external_tools,
                    used_skill=used_skill,
                    operation_ids_json=json.dumps(list(operation_ids)),
                    suggested_tasks_json=json.dumps(list(suggested_tasks)),
                    suggested_reminders_json=json.dumps(list(suggested_reminders)),
                    approval_id=approval_id,
                    approval_revision=approval_revision,
                    updated_at=stamp,
                )
            )
            if turn_res.rowcount != 1:
                return None
            conv_updates: dict[str, Any] = {
                "last_activity_at": stamp,
                "updated_at": stamp,
                "revision": int(conv_row[2]) + 1,
            }
            if conv_row[1] == claim_id:
                conv_updates["active_claim_id"] = None
                conv_updates["active_claim_expires_at"] = None
            conn.execute(
                update(conversations)
                .where(conversations.c.conversation_id == conversation_id)
                .values(**conv_updates)
            )
            row = conn.execute(
                select(conversation_turns).where(conversation_turns.c.turn_id == turn_id)
            ).one()
        return _row_to_turn(row)
