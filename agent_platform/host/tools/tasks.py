"""Native owner-scoped task CRUD and next-action queries."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import Connection, Engine, and_, insert, select, update

from agent_platform.host.storage.schema import goals, tasks
from agent_platform.shared.contracts import validate_timezone


def _clean_text(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned or "\x00" in value:
        raise ValueError(f"{field_name} must be non-blank and free of NUL bytes")
    return cleaned


def _clean_optional_iso(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError(f"{field_name} must include a timezone offset")
    return value


class _TaskArgsBase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class CreateTaskArgs(_TaskArgsBase):
    """Strict schema validated by the host executor before inserting a task."""

    title: str = Field(min_length=1, max_length=1000)
    timezone: str
    priority: int = Field(default=1, ge=1, le=5)
    notes: str | None = Field(default=None, max_length=4000)
    due_at: str | None = None
    next_action: str | None = Field(default=None, max_length=1000)
    goal_id: str | None = Field(default=None, max_length=128)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        return _clean_text(value, "title")

    @field_validator("timezone")
    @classmethod
    def _clean_timezone(cls, value: str) -> str:
        return validate_timezone(value)

    @field_validator("due_at")
    @classmethod
    def _check_due_at(cls, value: str | None) -> str | None:
        return _clean_optional_iso(value, "due_at")


class UpdateTaskArgs(_TaskArgsBase):
    """Optimistic-concurrency update payload for an existing task."""

    task_id: str = Field(min_length=1, max_length=128)
    expected_version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=1000)
    timezone: str | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    notes: str | None = Field(default=None, max_length=4000)
    due_at: str | None = None
    next_action: str | None = Field(default=None, max_length=1000)
    goal_id: str | None = Field(default=None, max_length=128)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        return None if value is None else _clean_text(value, "title")

    @field_validator("timezone")
    @classmethod
    def _clean_timezone(cls, value: str | None) -> str | None:
        return None if value is None else validate_timezone(value)

    @field_validator("due_at")
    @classmethod
    def _check_due_at(cls, value: str | None) -> str | None:
        return _clean_optional_iso(value, "due_at")


class CompleteTaskArgs(_TaskArgsBase):
    """Mark an open task completed with optimistic concurrency."""

    task_id: str = Field(min_length=1, max_length=128)
    expected_version: int = Field(ge=1)


class DeleteTaskArgs(_TaskArgsBase):
    """Soft-delete a task; requires explicit `confirmed=True`."""

    task_id: str = Field(min_length=1, max_length=128)
    expected_version: int = Field(ge=1)
    confirmed: Literal[True]


@dataclass(frozen=True, slots=True)
class TaskRecord:
    """Persisted local task scoped to an owner."""

    task_id: str
    tenant_id: str
    user_id: str
    account_id: str
    title: str
    timezone: str
    status: str
    version: int
    source_operation_id: str
    created_at: str
    updated_at: str
    priority: int = 1
    notes: str | None = None
    due_at: str | None = None
    next_action: str | None = None
    goal_id: str | None = None
    deleted_at: str | None = None


def _row_to_task(row: Any) -> TaskRecord:
    m = row._mapping
    return TaskRecord(
        task_id=m["task_id"],
        tenant_id=m["tenant_id"],
        user_id=m["user_id"],
        account_id=m["account_id"],
        title=m["title"],
        timezone=m["timezone"],
        status=m["status"],
        priority=m["priority"],
        notes=m["notes"],
        due_at=m["due_at"],
        next_action=m["next_action"],
        goal_id=m["goal_id"],
        version=m["version"],
        source_operation_id=m["source_operation_id"],
        deleted_at=m["deleted_at"],
        created_at=m["created_at"],
        updated_at=m["updated_at"],
    )


def _assert_owned_goal(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    goal_id: str | None,
) -> None:
    """Reject linking a task to a goal missing or owned by another user."""
    if goal_id is None:
        return
    row = conn.execute(
        select(goals.c.goal_id).where(
            and_(
                goals.c.goal_id == goal_id,
                goals.c.tenant_id == tenant_id,
                goals.c.user_id == user_id,
            )
        )
    ).first()
    if row is None:
        raise ValueError("goal_id not found for authenticated owner")


def insert_task_conn(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    account_id: str,
    title: str,
    timezone: str,
    source_operation_id: str,
    now: datetime,
    priority: int = 1,
    notes: str | None = None,
    due_at: str | None = None,
    next_action: str | None = None,
    goal_id: str | None = None,
) -> TaskRecord:
    """Insert a new open task inside the caller's transaction."""
    _assert_owned_goal(conn, tenant_id=tenant_id, user_id=user_id, goal_id=goal_id)
    stamp = now.astimezone(UTC).isoformat()
    task_id = f"task_{uuid4().hex}"
    conn.execute(
        insert(tasks).values(
            task_id=task_id,
            tenant_id=tenant_id,
            user_id=user_id,
            account_id=account_id,
            title=title,
            timezone=timezone,
            status="open",
            priority=priority,
            notes=notes,
            due_at=due_at,
            next_action=next_action,
            goal_id=goal_id,
            version=1,
            source_operation_id=source_operation_id,
            deleted_at=None,
            created_at=stamp,
            updated_at=stamp,
        )
    )
    row = conn.execute(
        select(tasks).where(
            and_(
                tasks.c.task_id == task_id,
                tasks.c.tenant_id == tenant_id,
                tasks.c.user_id == user_id,
            )
        )
    ).one()
    return _row_to_task(row)


def get_task_by_id_conn(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    task_id: str,
    include_deleted: bool = False,
) -> TaskRecord | None:
    """Read back a single owner-scoped task."""
    conditions = [
        tasks.c.task_id == task_id,
        tasks.c.tenant_id == tenant_id,
        tasks.c.user_id == user_id,
    ]
    if not include_deleted:
        conditions.append(tasks.c.deleted_at.is_(None))
    row = conn.execute(select(tasks).where(and_(*conditions))).first()
    return _row_to_task(row) if row is not None else None


def update_task_conn(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    args: UpdateTaskArgs,
    now: datetime,
) -> TaskRecord | None:
    """Update task fields conditionally on `expected_version`. Returns None on missing/stale."""
    values: dict[str, Any] = {
        "version": tasks.c.version + 1,
        "updated_at": now.astimezone(UTC).isoformat(),
    }
    for field_name in (
        "title",
        "timezone",
        "priority",
        "notes",
        "due_at",
        "next_action",
        "goal_id",
    ):
        if field_name in args.model_fields_set:
            values[field_name] = getattr(args, field_name)
    if "goal_id" in args.model_fields_set:
        _assert_owned_goal(conn, tenant_id=tenant_id, user_id=user_id, goal_id=args.goal_id)
    res = conn.execute(
        update(tasks)
        .where(
            and_(
                tasks.c.task_id == args.task_id,
                tasks.c.tenant_id == tenant_id,
                tasks.c.user_id == user_id,
                tasks.c.version == args.expected_version,
                tasks.c.deleted_at.is_(None),
            )
        )
        .values(**values)
    )
    if res.rowcount != 1:
        return None
    return get_task_by_id_conn(conn, tenant_id=tenant_id, user_id=user_id, task_id=args.task_id)


def complete_task_conn(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    args: CompleteTaskArgs,
    now: datetime,
) -> TaskRecord | None:
    """Mark an active task completed conditionally on `expected_version`."""
    res = conn.execute(
        update(tasks)
        .where(
            and_(
                tasks.c.task_id == args.task_id,
                tasks.c.tenant_id == tenant_id,
                tasks.c.user_id == user_id,
                tasks.c.version == args.expected_version,
                tasks.c.deleted_at.is_(None),
            )
        )
        .values(
            status="completed",
            version=tasks.c.version + 1,
            updated_at=now.astimezone(UTC).isoformat(),
        )
    )
    if res.rowcount != 1:
        return None
    return get_task_by_id_conn(conn, tenant_id=tenant_id, user_id=user_id, task_id=args.task_id)


def delete_task_conn(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    args: DeleteTaskArgs,
    now: datetime,
) -> TaskRecord | None:
    """Soft-delete a task conditionally on `expected_version` and `confirmed=True`."""
    stamp = now.astimezone(UTC).isoformat()
    res = conn.execute(
        update(tasks)
        .where(
            and_(
                tasks.c.task_id == args.task_id,
                tasks.c.tenant_id == tenant_id,
                tasks.c.user_id == user_id,
                tasks.c.version == args.expected_version,
                tasks.c.deleted_at.is_(None),
            )
        )
        .values(
            deleted_at=stamp,
            version=tasks.c.version + 1,
            updated_at=stamp,
        )
    )
    if res.rowcount != 1:
        return None
    return get_task_by_id_conn(
        conn,
        tenant_id=tenant_id,
        user_id=user_id,
        task_id=args.task_id,
        include_deleted=True,
    )


def get_task(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    task_id: str,
    include_deleted: bool = False,
) -> TaskRecord | None:
    """Read a single owner-scoped task."""
    with engine.connect() as conn:
        return get_task_by_id_conn(
            conn,
            tenant_id=tenant_id,
            user_id=user_id,
            task_id=task_id,
            include_deleted=include_deleted,
        )


def list_tasks(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    account_id: str | None = None,
    include_deleted: bool = False,
) -> list[TaskRecord]:
    """List tasks belonging strictly to `(tenant_id, user_id)`."""
    conditions = [tasks.c.tenant_id == tenant_id, tasks.c.user_id == user_id]
    if account_id is not None:
        conditions.append(tasks.c.account_id == account_id)
    if not include_deleted:
        conditions.append(tasks.c.deleted_at.is_(None))
    stmt = select(tasks).where(and_(*conditions)).order_by(tasks.c.created_at.asc())
    with engine.connect() as conn:
        return [_row_to_task(row) for row in conn.execute(stmt).all()]


def query_next_action(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    account_id: str | None = None,
) -> TaskRecord | None:
    """Return the highest-priority open task (earliest due date / creation as tie-breaker)."""
    conditions = [
        tasks.c.tenant_id == tenant_id,
        tasks.c.user_id == user_id,
        tasks.c.status == "open",
        tasks.c.deleted_at.is_(None),
    ]
    if account_id is not None:
        conditions.append(tasks.c.account_id == account_id)
    stmt = (
        select(tasks)
        .where(and_(*conditions))
        .order_by(
            tasks.c.priority.asc(),
            tasks.c.due_at.is_(None).asc(),
            tasks.c.due_at.asc(),
            tasks.c.created_at.asc(),
        )
        .limit(1)
    )
    with engine.connect() as conn:
        row = conn.execute(stmt).first()
        return _row_to_task(row) if row is not None else None
