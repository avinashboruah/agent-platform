"""Single host executor enforcing policy, approval binding, CAS claim, and read-back."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import Connection, Engine, and_, select, update

from agent_platform.adapters.calendar.fake import FakeCalendarProvider
from agent_platform.host.errors import InvalidActionError, ReminderConflictError
from agent_platform.host.operations.service import (
    OperationRecord,
    get_latest_receipt_conn,
    get_operation_conn,
    record_receipt_conn,
)
from agent_platform.host.permissions.policy import evaluate_policy
from agent_platform.host.scheduler.reminders import create_reminder_conn
from agent_platform.host.storage.schema import approvals, operations, reminder_occurrences
from agent_platform.host.storage.transactions import write_transaction
from agent_platform.host.tools.tasks import (
    CompleteTaskArgs,
    CreateTaskArgs,
    DeleteTaskArgs,
    UpdateTaskArgs,
    complete_task_conn,
    delete_task_conn,
    get_task_by_id_conn,
    insert_task_conn,
    update_task_conn,
)
from agent_platform.shared.contracts import ActionReceipt

_SUPPORTED_TOOLS = frozenset(
    {
        "tasks.create",
        "tasks.update",
        "tasks.complete",
        "tasks.delete",
        "reminders.create",
        "calendar.event.create",
        "calendar.event.move",
    }
)


class _CreateReminderArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    title: str = Field(min_length=1, max_length=200)
    scheduled_for: str = Field(min_length=1, max_length=64)
    timezone: str = Field(min_length=1, max_length=128)
    recurrence: str = Field(default="once", pattern=r"^(once|daily)$")
    message: str | None = Field(default=None, max_length=1000)

    @field_validator("scheduled_for")
    @classmethod
    def _check_tz(cls, value: str) -> str:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            raise ValueError("scheduled_for must include timezone offset")
        return value


def _iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def _parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


class _CreateEventArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    event_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=1000)
    start: str
    end: str
    fixed: bool = False

    @field_validator("start", "end")
    @classmethod
    def _check_tz(cls, value: str) -> str:
        _parse_iso(value)
        if datetime.fromisoformat(value).tzinfo is None:
            raise ValueError("timestamp must include timezone offset")
        return value

    @model_validator(mode="after")
    def _check_order(self) -> _CreateEventArgs:
        if _parse_iso(self.end) <= _parse_iso(self.start):
            raise ValueError("end must be after start")
        return self


class _MoveEventArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    target: str = Field(min_length=1, max_length=128)
    start: str
    end: str
    eventVersion: str = Field(min_length=1, max_length=64)
    planId: str | None = Field(default=None, max_length=128)
    planRevision: int | None = Field(default=None, ge=1)
    expiresAt: str | None = None

    @field_validator("start", "end")
    @classmethod
    def _check_tz(cls, value: str) -> str:
        if datetime.fromisoformat(value).tzinfo is None:
            raise ValueError("timestamp must include timezone offset")
        return value

    @model_validator(mode="after")
    def _check_order(self) -> _MoveEventArgs:
        if _parse_iso(self.end) <= _parse_iso(self.start):
            raise ValueError("end must be after start")
        return self


def _fail_invalid_args(
    conn: Connection,
    *,
    op: OperationRecord,
    tenant_id: str,
    user_id: str,
    stamp: str,
    now: datetime,
) -> ActionReceipt:
    conn.execute(
        update(operations)
        .where(operations.c.operation_id == op.operation_id)
        .values(state="failed", updated_at=stamp)
    )
    return record_receipt_conn(
        conn,
        tenant_id=tenant_id,
        user_id=user_id,
        receipt=ActionReceipt(
            operation_id=op.operation_id,
            state="failed",
            reason="invalid_arguments",
            next_step="edit_proposal",
            message="Action arguments failed host validation. No change was made.",
        ),
        now=now,
    )


def _execute_reminder_tool(
    conn: Connection,
    *,
    op: OperationRecord,
    raw_args: dict[str, Any],
    tenant_id: str,
    user_id: str,
    stamp: str,
    now: datetime,
) -> ActionReceipt:
    """Create and read back one reminder inside the single host transaction."""
    try:
        args = _CreateReminderArgs.model_validate(raw_args)
        scheduled_dt = datetime.fromisoformat(args.scheduled_for)
        recurrence = "daily" if args.recurrence == "daily" else "once"
        creation = create_reminder_conn(
            conn,
            tenant_id=op.tenant_id,
            user_id=op.user_id,
            account_id=op.account_id,
            agent_id=op.agent_id,
            title=args.title,
            message=args.message or args.title,
            timezone=args.timezone,
            scheduled_for=scheduled_dt,
            recurrence=recurrence,
            channel="apprise",
            source_operation_id=op.operation_id,
            now=now,
        )
    except ReminderConflictError as error:
        conn.execute(
            update(operations)
            .where(operations.c.operation_id == op.operation_id)
            .values(state="failed", updated_at=stamp)
        )
        return record_receipt_conn(
            conn,
            tenant_id=tenant_id,
            user_id=user_id,
            now=now,
            receipt=ActionReceipt(
                operation_id=op.operation_id,
                state="conflict",
                reason="reminder_conflict",
                next_step="edit_proposal",
                message=error.message,
            ),
        )
    except ValidationError, ValueError:
        return _fail_invalid_args(
            conn, op=op, tenant_id=tenant_id, user_id=user_id, stamp=stamp, now=now
        )
    created = creation.record
    prior_status = conn.execute(
        select(reminder_occurrences.c.state)
        .where(
            reminder_occurrences.c.reminder_id == created.reminder_id,
            reminder_occurrences.c.schedule_revision == created.revision,
        )
        .order_by(reminder_occurrences.c.intended_for.desc())
        .limit(1)
    ).scalar_one_or_none()
    duplicate_label = (
        "Already scheduled"
        if created.state != "paused" and prior_status in {"scheduled", "claimed", "dispatching"}
        else "Reminder already exists"
    )
    stored_time = (
        datetime.fromisoformat(created.scheduled_for)
        .astimezone(ZoneInfo(created.timezone))
        .strftime("%Y-%m-%d %H:%M")
    )
    conn.execute(
        update(operations)
        .where(operations.c.operation_id == op.operation_id)
        .values(state="verified", updated_at=stamp)
    )
    return record_receipt_conn(
        conn,
        tenant_id=tenant_id,
        user_id=user_id,
        receipt=ActionReceipt(
            operation_id=op.operation_id,
            state="verified",
            reason="reminder_created" if creation.created else "reminder_already_exists",
            next_step="none",
            evidence_type="read_back",
            target=created.reminder_id,
            resource_version=str(created.revision),
            message=(
                (
                    f"Reminder saved: '{created.title}' at {created.local_time}. "
                    "Delivery requires notifications to be configured and the server running."
                )
                if creation.created
                else (
                    f"{duplicate_label}: '{created.title}' for {stored_time} ({created.timezone}) "
                    f"({created.state}; delivery: {prior_status or 'unknown'}). "
                    "No duplicate created or notification resent."
                )
            ),
        ),
        now=now,
    )


def _execute_task_tool(
    conn: Connection,
    *,
    op: OperationRecord,
    raw_args: dict[str, Any],
    tenant_id: str,
    user_id: str,
    stamp: str,
    now: datetime,
) -> ActionReceipt:
    try:
        if op.tool_name != "tasks.create":
            task = get_task_by_id_conn(
                conn, tenant_id=op.tenant_id, user_id=op.user_id,
                task_id=str(raw_args.get("task_id", "")),
            )
            if task is None or task.account_id != op.account_id:
                raise ValueError("Task is unavailable for this account.")
        if op.tool_name == "tasks.create":
            c_args = CreateTaskArgs.model_validate(raw_args)
            created = insert_task_conn(
                conn,
                tenant_id=op.tenant_id,
                user_id=op.user_id,
                account_id=op.account_id,
                title=c_args.title,
                timezone=c_args.timezone,
                priority=c_args.priority,
                notes=c_args.notes,
                due_at=c_args.due_at,
                next_action=c_args.next_action,
                goal_id=c_args.goal_id,
                source_operation_id=op.operation_id,
                now=now,
            )
            read_back = get_task_by_id_conn(
                conn, tenant_id=op.tenant_id, user_id=op.user_id, task_id=created.task_id
            )
            if read_back is None:
                raise RuntimeError("Task read-back failed after insert.")
            receipt = ActionReceipt(
                operation_id=op.operation_id,
                state="verified",
                reason="task_created",
                next_step="done",
                evidence_type="read_back",
                target=read_back.task_id,
                resource_version=f"v{read_back.version}",
                message=f"Saved task '{read_back.title}'.",
            )
        elif op.tool_name == "tasks.update":
            u_args = UpdateTaskArgs.model_validate(raw_args)
            updated = update_task_conn(
                conn, tenant_id=op.tenant_id, user_id=op.user_id, args=u_args, now=now
            )
            if updated is None:
                conn.execute(
                    update(operations)
                    .where(operations.c.operation_id == op.operation_id)
                    .values(state="failed", updated_at=stamp)
                )
                return record_receipt_conn(
                    conn,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    receipt=ActionReceipt(
                        operation_id=op.operation_id,
                        state="conflict",
                        reason="stale_or_missing_task",
                        next_step="refresh",
                        message="Task was missing or changed version. No edit saved.",
                    ),
                    now=now,
                )
            receipt = ActionReceipt(
                operation_id=op.operation_id,
                state="verified",
                reason="task_updated",
                next_step="done",
                evidence_type="read_back",
                target=updated.task_id,
                resource_version=f"v{updated.version}",
                message=f"Updated task '{updated.title}' (v{updated.version}).",
            )
        elif op.tool_name == "tasks.complete":
            m_args = CompleteTaskArgs.model_validate(raw_args)
            done = complete_task_conn(
                conn, tenant_id=op.tenant_id, user_id=op.user_id, args=m_args, now=now
            )
            if done is None:
                conn.execute(
                    update(operations)
                    .where(operations.c.operation_id == op.operation_id)
                    .values(state="failed", updated_at=stamp)
                )
                return record_receipt_conn(
                    conn,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    receipt=ActionReceipt(
                        operation_id=op.operation_id,
                        state="conflict",
                        reason="stale_or_missing_task",
                        next_step="refresh",
                        message="Task was missing or changed version. Not completed.",
                    ),
                    now=now,
                )
            receipt = ActionReceipt(
                operation_id=op.operation_id,
                state="verified",
                reason="task_completed",
                next_step="done",
                evidence_type="read_back",
                target=done.task_id,
                resource_version=f"v{done.version}",
                message=f"Completed task '{done.title}'.",
            )
        else:
            d_args = DeleteTaskArgs.model_validate(raw_args)
            deleted = delete_task_conn(
                conn, tenant_id=op.tenant_id, user_id=op.user_id, args=d_args, now=now
            )
            if deleted is None:
                conn.execute(
                    update(operations)
                    .where(operations.c.operation_id == op.operation_id)
                    .values(state="failed", updated_at=stamp)
                )
                return record_receipt_conn(
                    conn,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    receipt=ActionReceipt(
                        operation_id=op.operation_id,
                        state="conflict",
                        reason="stale_or_missing_task",
                        next_step="refresh",
                        message="Task was missing or changed version. Not deleted.",
                    ),
                    now=now,
                )
            receipt = ActionReceipt(
                operation_id=op.operation_id,
                state="verified",
                reason="task_deleted",
                next_step="done",
                evidence_type="read_back",
                target=deleted.task_id,
                resource_version=f"v{deleted.version}",
                message=f"Deleted task '{deleted.title}'.",
            )
    except ValidationError, ValueError:
        return _fail_invalid_args(
            conn, op=op, tenant_id=tenant_id, user_id=user_id, stamp=stamp, now=now
        )

    conn.execute(
        update(operations)
        .where(operations.c.operation_id == op.operation_id)
        .values(state="verified", updated_at=stamp)
    )
    return record_receipt_conn(conn, tenant_id=tenant_id, user_id=user_id, receipt=receipt, now=now)


def _execute_calendar_tool(
    op: OperationRecord,
    raw_args: dict[str, Any],
    calendar: FakeCalendarProvider | None,
) -> ActionReceipt:
    if calendar is None:
        return ActionReceipt(
            operation_id=op.operation_id,
            state="blocked",
            reason="calendar_not_configured",
            next_step="connect_calendar",
            message="No calendar provider is connected.",
        )
    if op.tool_name == "calendar.event.create":
        c_args = _CreateEventArgs.model_validate(raw_args)
        return calendar.create_event(
            operation_id=op.operation_id,
            event_id=c_args.event_id,
            title=c_args.title,
            start=datetime.fromisoformat(c_args.start),
            end=datetime.fromisoformat(c_args.end),
            fixed=c_args.fixed,
            approved=True,
        )
    m_args = _MoveEventArgs.model_validate(raw_args)
    return calendar.move_event(
        operation_id=op.operation_id,
        event_id=m_args.target,
        expected_version=m_args.eventVersion,
        new_start=datetime.fromisoformat(m_args.start),
        new_end=datetime.fromisoformat(m_args.end),
        approved=True,
    )


def execute_operation(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    operation_id: str,
    expected_revision: int,
    now: datetime,
    cancel_requested: bool = False,
    calendar: FakeCalendarProvider | None = None,
) -> ActionReceipt:
    """Validate, claim once, execute through one path, and verify by read-back."""
    stamp = _iso_utc(now)
    claimed_op: OperationRecord | None = None
    with write_transaction(engine) as conn:
        op = get_operation_conn(
            conn, tenant_id=tenant_id, user_id=user_id, operation_id=operation_id
        )
        if op.revision != expected_revision:
            return record_receipt_conn(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                receipt=ActionReceipt(
                    operation_id=op.operation_id,
                    state="conflict",
                    reason="stale_revision",
                    next_step="refresh",
                    message="Operation revision is stale. No change was made.",
                ),
                now=now,
            )

        if op.state == "verified":
            existing = get_latest_receipt_conn(
                conn, tenant_id=tenant_id, user_id=user_id, operation_id=op.operation_id
            )
            if existing is not None:
                return existing

        if cancel_requested or op.cancelled_at is not None or op.state == "cancelled":
            return record_receipt_conn(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                receipt=ActionReceipt(
                    operation_id=op.operation_id,
                    state="blocked",
                    reason="cancelled",
                    next_step="none",
                    message="Operation was cancelled before execution. No change was made.",
                ),
                now=now,
            )

        if op.state in {"declined", "superseded", "claiming"}:
            return ActionReceipt(
                operation_id=op.operation_id,
                state="conflict",
                reason=f"operation_{op.state}",
                next_step="none",
                message="Operation cannot be executed in its current state.",
            )

        raw_sources = json.loads(op.sources_json)
        op_sources = (
            tuple(str(item) for item in raw_sources) if isinstance(raw_sources, list) else ()
        )
        policy = evaluate_policy(
            conn,
            tenant_id=op.tenant_id,
            user_id=op.user_id,
            agent_id=op.agent_id,
            account_id=op.account_id,
            tool_name=op.tool_name,
            sources=op_sources,
        )
        if policy == "deny":
            return record_receipt_conn(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                receipt=ActionReceipt(
                    operation_id=op.operation_id,
                    state="blocked",
                    reason="permission_denied",
                    next_step="grant_permission",
                    message="Permission denied by host policy. No change was made.",
                ),
                now=now,
            )

        # Previously staged operations must keep waiting for explicit approval
        # even if the tool permission later changes to `allow_auto`.
        if policy == "needs_approval" or op.state == "needs_approval":
            approval = conn.execute(
                select(
                    approvals.c.decision,
                    approvals.c.snapshot_hash,
                    approvals.c.expires_at,
                ).where(
                    and_(
                        approvals.c.operation_id == op.operation_id,
                        approvals.c.revision == op.revision,
                        approvals.c.tenant_id == tenant_id,
                        approvals.c.user_id == user_id,
                    )
                )
            ).first()
            if approval is None or approval[0] != "approved":
                return ActionReceipt(
                    operation_id=op.operation_id,
                    state="needs_approval",
                    reason="approval_required",
                    next_step="approve",
                    message="Explicit user approval is required before executing this action.",
                )
            if approval[1] != op.snapshot_hash:
                return record_receipt_conn(
                    conn,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    receipt=ActionReceipt(
                        operation_id=op.operation_id,
                        state="conflict",
                        reason="approval_snapshot_mismatch",
                        next_step="reapprove",
                        message="Approval does not match the current action snapshot.",
                    ),
                    now=now,
                )
            if now.astimezone(UTC) >= _parse_iso(approval[2]):
                return record_receipt_conn(
                    conn,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    receipt=ActionReceipt(
                        operation_id=op.operation_id,
                        state="blocked",
                        reason="approval_expired",
                        next_step="reapprove",
                        message="Approval has expired. Request a fresh approval.",
                    ),
                    now=now,
                )

        if op.tool_name not in _SUPPORTED_TOOLS:
            raise InvalidActionError(f"Unsupported tool: {op.tool_name}")

        allowed_claim_states = ["approved"] if policy == "needs_approval" else ["draft", "approved"]
        claimed = conn.execute(
            update(operations)
            .where(
                and_(
                    operations.c.operation_id == op.operation_id,
                    operations.c.tenant_id == tenant_id,
                    operations.c.user_id == user_id,
                    operations.c.revision == expected_revision,
                    operations.c.state.in_(allowed_claim_states),
                    operations.c.cancelled_at.is_(None),
                )
            )
            .values(
                state="claiming",
                claim_count=operations.c.claim_count + 1,
                updated_at=stamp,
            )
        )
        if claimed.rowcount != 1:
            return ActionReceipt(
                operation_id=op.operation_id,
                state="conflict",
                reason="claim_failed",
                next_step="refresh",
                message="Operation was already claimed or changed state.",
            )

        try:
            raw_args = json.loads(op.canonical_args_json)
            if not isinstance(raw_args, dict):
                raise ValueError("canonical_args_json must be an object")
        except ValueError, json.JSONDecodeError:
            return _fail_invalid_args(
                conn, op=op, tenant_id=tenant_id, user_id=user_id, stamp=stamp, now=now
            )

        if op.tool_name.startswith("tasks."):
            return _execute_task_tool(
                conn,
                op=op,
                raw_args=raw_args,
                tenant_id=tenant_id,
                user_id=user_id,
                stamp=stamp,
                now=now,
            )

        if op.tool_name == "reminders.create":
            return _execute_reminder_tool(
                conn,
                op=op,
                raw_args=raw_args,
                tenant_id=tenant_id,
                user_id=user_id,
                stamp=stamp,
                now=now,
            )

        claimed_op = op

    # Keep SQLite locks out of external/remote calendar provider calls!
    try:
        cal_receipt = _execute_calendar_tool(claimed_op, raw_args, calendar)
    except ValidationError, ValueError:
        cal_receipt = ActionReceipt(
            operation_id=claimed_op.operation_id,
            state="failed",
            reason="invalid_arguments",
            next_step="edit_proposal",
            message="Calendar arguments failed host validation.",
        )

    final_op_state = (
        "verified"
        if cal_receipt.state == "verified"
        else "unknown"
        if cal_receipt.state == "unknown"
        else "blocked"
        if cal_receipt.state == "blocked"
        else "failed"
    )
    with engine.begin() as conn:
        conn.execute(
            update(operations)
            .where(operations.c.operation_id == claimed_op.operation_id)
            .values(state=final_op_state, updated_at=_iso_utc(now))
        )
        return record_receipt_conn(
            conn,
            tenant_id=tenant_id,
            user_id=user_id,
            receipt=cal_receipt,
            now=now,
        )
