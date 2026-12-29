"""Minimal owner-scoped goals, routines, habit check-ins, and review summaries."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from sqlalchemy import Connection, Engine, and_, insert, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from agent_platform.host.errors import NotFoundError, RecordConflictError
from agent_platform.host.storage.schema import goals, habit_checkins, routines
from agent_platform.host.tools.tasks import TaskRecord

CheckinStatus = Literal["done", "skipped", "missed"]
ReviewPeriod = Literal["daily", "weekly"]


@dataclass(frozen=True, slots=True)
class GoalRecord:
    goal_id: str
    tenant_id: str
    user_id: str
    account_id: str
    title: str
    status: str
    target_date: str | None
    version: int


@dataclass(frozen=True, slots=True)
class RoutineRecord:
    routine_id: str
    tenant_id: str
    user_id: str
    account_id: str
    title: str
    cadence: str
    status: str
    version: int


@dataclass(frozen=True, slots=True)
class HabitCheckinRecord:
    checkin_id: str
    routine_id: str
    local_date: str
    status: str
    note: str | None


@dataclass(frozen=True, slots=True)
class GoalProgress:
    goal_id: str
    title: str
    total_tasks: int
    completed_tasks: int
    open_tasks: int


@dataclass(frozen=True, slots=True)
class ReviewSummary:
    """Host-generated factual summary usable both natively and by Life Management."""

    period: ReviewPeriod
    open_task_count: int
    completed_task_count: int
    missed_or_skipped_checkins: int
    completed_checkins: int
    goal_progress: tuple[GoalProgress, ...]
    suggested_next_action: str | None


def _row_to_goal(row: Any) -> GoalRecord:
    m = row._mapping
    return GoalRecord(
        goal_id=m["goal_id"],
        tenant_id=m["tenant_id"],
        user_id=m["user_id"],
        account_id=m["account_id"],
        title=m["title"],
        status=m["status"],
        target_date=m["target_date"],
        version=m["version"],
    )


def _row_to_routine(row: Any) -> RoutineRecord:
    m = row._mapping
    return RoutineRecord(
        routine_id=m["routine_id"],
        tenant_id=m["tenant_id"],
        user_id=m["user_id"],
        account_id=m["account_id"],
        title=m["title"],
        cadence=m["cadence"],
        status=m["status"],
        version=m["version"],
    )


def _row_to_checkin(row: Any) -> HabitCheckinRecord:
    m = row._mapping
    return HabitCheckinRecord(
        checkin_id=m["checkin_id"],
        routine_id=m["routine_id"],
        local_date=m["local_date"],
        status=m["status"],
        note=m["note"],
    )


def save_goal_conn(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    account_id: str,
    title: str,
    target_date: str | None,
    now: datetime,
    goal_id: str | None = None,
    expected_version: int | None = None,
) -> GoalRecord:
    """Create or edit an owned goal inside the caller's atomic transaction."""
    stamp = now.astimezone(UTC).isoformat()
    if goal_id is None:
        goal_id = f"goal_{uuid4().hex}"
        conn.execute(
            insert(goals).values(
                goal_id=goal_id,
                tenant_id=tenant_id,
                user_id=user_id,
                account_id=account_id,
                title=title.strip(),
                target_date=target_date,
                status="active",
                version=1,
                created_at=stamp,
                updated_at=stamp,
            )
        )
    else:
        owned = conn.execute(
            select(goals).where(
                goals.c.goal_id == goal_id,
                goals.c.tenant_id == tenant_id,
                goals.c.user_id == user_id,
                goals.c.account_id == account_id,
            )
        ).first()
        if owned is None:
            raise NotFoundError("Goal not found for this account.")
        if expected_version is None or owned._mapping["version"] != expected_version:
            raise RecordConflictError("A goal changed elsewhere. Reload the profile before saving.")
        if (owned._mapping["title"], owned._mapping["target_date"]) != (title.strip(), target_date):
            conn.execute(
                update(goals)
                .where(goals.c.goal_id == goal_id)
                .values(
                    title=title.strip(),
                    target_date=target_date,
                    version=expected_version + 1,
                    updated_at=stamp,
                )
            )
    return _row_to_goal(conn.execute(select(goals).where(goals.c.goal_id == goal_id)).one())


def save_routine_conn(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    account_id: str,
    title: str,
    cadence: str,
    now: datetime,
    routine_id: str | None = None,
    expected_version: int | None = None,
) -> RoutineRecord:
    """Create or edit an owned routine without changing check-ins or scheduling effects."""
    stamp = now.astimezone(UTC).isoformat()
    if routine_id is None:
        routine_id = f"rtn_{uuid4().hex}"
        conn.execute(
            insert(routines).values(
                routine_id=routine_id,
                tenant_id=tenant_id,
                user_id=user_id,
                account_id=account_id,
                title=title.strip(),
                cadence=cadence.strip(),
                status="active",
                version=1,
                created_at=stamp,
                updated_at=stamp,
            )
        )
    else:
        owned = conn.execute(
            select(routines).where(
                routines.c.routine_id == routine_id,
                routines.c.tenant_id == tenant_id,
                routines.c.user_id == user_id,
                routines.c.account_id == account_id,
            )
        ).first()
        if owned is None:
            raise NotFoundError("Routine not found for this account.")
        if expected_version is None or owned._mapping["version"] != expected_version:
            raise RecordConflictError(
                "A routine changed elsewhere. Reload the profile before saving."
            )
        if (owned._mapping["title"], owned._mapping["cadence"]) != (title.strip(), cadence.strip()):
            conn.execute(
                update(routines)
                .where(routines.c.routine_id == routine_id)
                .values(
                    title=title.strip(),
                    cadence=cadence.strip(),
                    version=expected_version + 1,
                    updated_at=stamp,
                )
            )
    return _row_to_routine(
        conn.execute(select(routines).where(routines.c.routine_id == routine_id)).one()
    )


def create_goal(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    account_id: str,
    title: str,
    now: datetime,
    target_date: str | None = None,
) -> GoalRecord:
    """Create a minimal owner-scoped goal record."""
    with engine.begin() as conn:
        return save_goal_conn(
            conn,
            tenant_id=tenant_id,
            user_id=user_id,
            account_id=account_id,
            title=title,
            target_date=target_date,
            now=now,
        )


def list_goals(engine: Engine, *, tenant_id: str, user_id: str) -> list[GoalRecord]:
    """List goals belonging strictly to `(tenant_id, user_id)`."""
    stmt = (
        select(goals)
        .where(and_(goals.c.tenant_id == tenant_id, goals.c.user_id == user_id))
        .order_by(goals.c.created_at.asc())
    )
    with engine.connect() as conn:
        return [_row_to_goal(row) for row in conn.execute(stmt).all()]


def create_routine(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    account_id: str,
    title: str,
    cadence: str,
    now: datetime,
) -> RoutineRecord:
    """Create a minimal owner-scoped routine record."""
    with engine.begin() as conn:
        return save_routine_conn(
            conn,
            tenant_id=tenant_id,
            user_id=user_id,
            account_id=account_id,
            title=title,
            cadence=cadence,
            now=now,
        )


def list_routines(engine: Engine, *, tenant_id: str, user_id: str) -> list[RoutineRecord]:
    """List routines belonging strictly to `(tenant_id, user_id)`."""
    stmt = (
        select(routines)
        .where(and_(routines.c.tenant_id == tenant_id, routines.c.user_id == user_id))
        .order_by(routines.c.created_at.asc())
    )
    with engine.connect() as conn:
        return [_row_to_routine(row) for row in conn.execute(stmt).all()]


def record_habit_checkin(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    routine_id: str,
    local_date: str,
    status: CheckinStatus,
    now: datetime,
    note: str | None = None,
) -> HabitCheckinRecord:
    """Idempotently record or update one daily check-in for an owner's routine."""
    stamp = now.astimezone(UTC).isoformat()
    checkin_id = f"chk_{uuid4().hex}"
    with engine.begin() as conn:
        owned_routine = conn.execute(
            select(routines.c.routine_id).where(
                and_(
                    routines.c.routine_id == routine_id,
                    routines.c.tenant_id == tenant_id,
                    routines.c.user_id == user_id,
                )
            )
        ).first()
        if owned_routine is None:
            raise ValueError("Routine not found for authenticated owner.")

        stmt = sqlite_insert(habit_checkins).values(
            checkin_id=checkin_id,
            routine_id=routine_id,
            tenant_id=tenant_id,
            user_id=user_id,
            local_date=local_date,
            status=status,
            note=note,
            created_at=stamp,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["tenant_id", "user_id", "routine_id", "local_date"],
            set_={"status": status, "note": note},
        )
        conn.execute(stmt)
        row = conn.execute(
            select(habit_checkins).where(
                and_(
                    habit_checkins.c.tenant_id == tenant_id,
                    habit_checkins.c.user_id == user_id,
                    habit_checkins.c.routine_id == routine_id,
                    habit_checkins.c.local_date == local_date,
                )
            )
        ).one()
        return _row_to_checkin(row)


def list_habit_checkins(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    routine_id: str | None = None,
) -> list[HabitCheckinRecord]:
    """List habit check-ins strictly scoped to `(tenant_id, user_id)`."""
    conditions = [
        habit_checkins.c.tenant_id == tenant_id,
        habit_checkins.c.user_id == user_id,
    ]
    if routine_id is not None:
        conditions.append(habit_checkins.c.routine_id == routine_id)
    stmt = (
        select(habit_checkins).where(and_(*conditions)).order_by(habit_checkins.c.local_date.asc())
    )
    with engine.connect() as conn:
        return [_row_to_checkin(row) for row in conn.execute(stmt).all()]


def build_review_summary(
    *,
    period: ReviewPeriod,
    goal_records: list[GoalRecord],
    task_records: list[TaskRecord],
    checkin_records: list[HabitCheckinRecord],
) -> ReviewSummary:
    """Build a deterministic daily/weekly review summary from authorized host records."""
    active_tasks = [t for t in task_records if t.deleted_at is None]
    open_tasks = sorted(
        (t for t in active_tasks if t.status == "open"),
        key=lambda t: (t.priority, t.created_at),
    )
    completed_tasks = [t for t in active_tasks if t.status == "completed"]
    missed_or_skipped = sum(1 for c in checkin_records if c.status in {"missed", "skipped"})
    completed_checkins = sum(1 for c in checkin_records if c.status == "done")

    progress: list[GoalProgress] = []
    for goal in goal_records:
        linked = [t for t in active_tasks if t.goal_id == goal.goal_id]
        done = sum(1 for t in linked if t.status == "completed")
        progress.append(
            GoalProgress(
                goal_id=goal.goal_id,
                title=goal.title,
                total_tasks=len(linked),
                completed_tasks=done,
                open_tasks=len(linked) - done,
            )
        )

    suggestion: str | None = None
    if open_tasks:
        top = open_tasks[0]
        suggestion = top.next_action or f"Start with '{top.title}'."

    return ReviewSummary(
        period=period,
        open_task_count=len(open_tasks),
        completed_task_count=len(completed_tasks),
        missed_or_skipped_checkins=missed_or_skipped,
        completed_checkins=completed_checkins,
        goal_progress=tuple(progress),
        suggested_next_action=suggestion,
    )
