"""Native owner-scoped task creation and listing helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import Connection, Engine, and_, insert, select

from agent_platform.host.storage.schema import tasks
from agent_platform.shared.contracts import validate_timezone


class CreateTaskArgs(BaseModel):
    """Strict schema validated by the host executor before inserting a task."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    title: str = Field(min_length=1, max_length=1000)
    timezone: str

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or "\x00" in value:
            raise ValueError("title must be non-blank and free of NUL bytes")
        return cleaned

    @field_validator("timezone")
    @classmethod
    def _clean_timezone(cls, value: str) -> str:
        return validate_timezone(value)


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
        version=m["version"],
        source_operation_id=m["source_operation_id"],
        created_at=m["created_at"],
        updated_at=m["updated_at"],
    )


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
) -> TaskRecord:
    """Insert a new open task inside the caller's transaction."""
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
            version=1,
            source_operation_id=source_operation_id,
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
) -> TaskRecord | None:
    """Read back a single owner-scoped task."""
    row = conn.execute(
        select(tasks).where(
            and_(
                tasks.c.task_id == task_id,
                tasks.c.tenant_id == tenant_id,
                tasks.c.user_id == user_id,
            )
        )
    ).first()
    return _row_to_task(row) if row is not None else None


def list_tasks(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    account_id: str | None = None,
) -> list[TaskRecord]:
    """List tasks belonging strictly to `(tenant_id, user_id)`."""
    conditions = [tasks.c.tenant_id == tenant_id, tasks.c.user_id == user_id]
    if account_id is not None:
        conditions.append(tasks.c.account_id == account_id)
    stmt = select(tasks).where(and_(*conditions)).order_by(tasks.c.created_at.asc())
    with engine.connect() as conn:
        return [_row_to_task(row) for row in conn.execute(stmt).all()]
