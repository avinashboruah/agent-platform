"""Single host executor enforcing policy, approval binding, CAS claim, and read-back."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy import Engine, and_, select, update

from agent_platform.host.errors import InvalidActionError
from agent_platform.host.operations.service import (
    get_latest_receipt_conn,
    get_operation_conn,
    record_receipt_conn,
)
from agent_platform.host.permissions.policy import evaluate_policy
from agent_platform.host.storage.schema import approvals, operations
from agent_platform.host.tools.tasks import CreateTaskArgs, get_task_by_id_conn, insert_task_conn
from agent_platform.shared.contracts import ActionReceipt


def _iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def _parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def execute_operation(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    operation_id: str,
    expected_revision: int,
    now: datetime,
    cancel_requested: bool = False,
) -> ActionReceipt:
    """Validate, claim once, commit task + receipt atomically, and verify by read-back."""
    stamp = _iso_utc(now)
    with engine.begin() as conn:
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

        policy = evaluate_policy(
            conn,
            tenant_id=op.tenant_id,
            user_id=op.user_id,
            agent_id=op.agent_id,
            account_id=op.account_id,
            tool_name=op.tool_name,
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

        if policy == "needs_approval":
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

        if op.tool_name != "tasks.create":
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
            args = CreateTaskArgs.model_validate(json.loads(op.canonical_args_json))
        except (ValidationError, ValueError, json.JSONDecodeError):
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
                    message="Action arguments failed host validation. No task was saved.",
                ),
                now=now,
            )

        created = insert_task_conn(
            conn,
            tenant_id=op.tenant_id,
            user_id=op.user_id,
            account_id=op.account_id,
            title=args.title,
            timezone=args.timezone,
            source_operation_id=op.operation_id,
            now=now,
        )
        # Verify by read-back inside the same transaction before marking verified.
        read_back = get_task_by_id_conn(
            conn,
            tenant_id=op.tenant_id,
            user_id=op.user_id,
            task_id=created.task_id,
        )
        if read_back is None:
            raise RuntimeError("Task read-back failed after insert.")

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
                reason="task_created",
                next_step="done",
                evidence_type="read_back",
                target=read_back.task_id,
                resource_version=f"v{read_back.version}",
                message=f"Saved task '{read_back.title}'.",
            ),
            now=now,
        )
