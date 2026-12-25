"""Approval creation, decision binding, cancellation, and safe revision edits."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import uuid4

from sqlalchemy import Engine, and_, insert, select, update

from agent_platform.host.errors import ApprovalConflictError, NotFoundError
from agent_platform.host.operations.service import (
    OperationRecord,
    compute_snapshot_hash,
    get_operation_conn,
    record_receipt_conn,
)
from agent_platform.host.storage.schema import approvals, operations
from agent_platform.shared.contracts import ActionReceipt, canonical_json

ApprovalDecision = Literal["approve", "decline"]


@dataclass(frozen=True, slots=True)
class ApprovalTicket:
    """Owner-scoped approval ticket bound to one immutable operation snapshot."""

    approval_id: str
    operation_id: str
    tenant_id: str
    user_id: str
    authorized_actor_id: str
    revision: int
    snapshot_hash: str
    decision: str
    expires_at: str


def _iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def _parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _row_to_ticket(row: Any) -> ApprovalTicket:
    m = row._mapping
    return ApprovalTicket(
        approval_id=m["approval_id"],
        operation_id=m["operation_id"],
        tenant_id=m["tenant_id"],
        user_id=m["user_id"],
        authorized_actor_id=m["authorized_actor_id"],
        revision=m["revision"],
        snapshot_hash=m["snapshot_hash"],
        decision=m["decision"],
        expires_at=m["expires_at"],
    )


def create_approval(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    operation_id: str,
    authorized_actor_id: str,
    now: datetime,
    ttl: timedelta = timedelta(minutes=15),
) -> ApprovalTicket:
    """Create a pending approval bound to the exact operation revision and snapshot."""
    if ttl.total_seconds() <= 0:
        raise ValueError("ttl must be positive")
    stamp = _iso_utc(now)
    expires_at = _iso_utc(now + ttl)
    with engine.begin() as conn:
        op = get_operation_conn(
            conn, tenant_id=tenant_id, user_id=user_id, operation_id=operation_id
        )
        if op.cancelled_at is not None or op.state in {
            "verified",
            "declined",
            "claiming",
            "superseded",
            "cancelled",
        }:
            raise ApprovalConflictError("Operation cannot request approval in its current state.")

        existing = conn.execute(
            select(approvals).where(
                and_(
                    approvals.c.operation_id == op.operation_id,
                    approvals.c.revision == op.revision,
                    approvals.c.tenant_id == tenant_id,
                    approvals.c.user_id == user_id,
                )
            )
        ).first()
        if existing is not None:
            return _row_to_ticket(existing)

        approval_id = f"apr_{uuid4().hex}"
        conn.execute(
            insert(approvals).values(
                approval_id=approval_id,
                operation_id=op.operation_id,
                tenant_id=tenant_id,
                user_id=user_id,
                authorized_actor_id=authorized_actor_id,
                revision=op.revision,
                snapshot_hash=op.snapshot_hash,
                decision="pending",
                decided_by=None,
                decided_at=None,
                expires_at=expires_at,
                created_at=stamp,
            )
        )
        conn.execute(
            update(operations)
            .where(
                and_(
                    operations.c.operation_id == op.operation_id,
                    operations.c.tenant_id == tenant_id,
                    operations.c.user_id == user_id,
                    operations.c.revision == op.revision,
                    operations.c.state == "draft",
                )
            )
            .values(state="needs_approval", expires_at=expires_at, updated_at=stamp)
        )
        row = conn.execute(select(approvals).where(approvals.c.approval_id == approval_id)).one()
        return _row_to_ticket(row)


def decide_approval(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    actor_id: str,
    approval_id: str,
    expected_revision: int,
    decision: ApprovalDecision,
    now: datetime,
) -> ApprovalTicket:
    """Record an approve/decline decision on the exact snapshot; never accepts edited args."""
    if decision not in ("approve", "decline"):
        raise ValueError("decision must be 'approve' or 'decline'")
    stamp = _iso_utc(now)
    conflict_error: str | None = None
    with engine.begin() as conn:
        row = conn.execute(
            select(approvals).where(
                and_(
                    approvals.c.approval_id == approval_id,
                    approvals.c.tenant_id == tenant_id,
                    approvals.c.user_id == user_id,
                )
            )
        ).first()
        if row is None:
            raise NotFoundError("Approval ticket not found.")
        ticket = _row_to_ticket(row)
        if ticket.authorized_actor_id != actor_id:
            raise ApprovalConflictError("Actor is not authorized to decide this approval.")
        if ticket.revision != expected_revision:
            raise ApprovalConflictError("Approval revision is stale.")
        if ticket.decision != "pending":
            raise ApprovalConflictError("Approval has already been decided or invalidated.")

        op = get_operation_conn(
            conn, tenant_id=tenant_id, user_id=user_id, operation_id=ticket.operation_id
        )
        if op.snapshot_hash != ticket.snapshot_hash or op.revision != ticket.revision:
            conn.execute(
                update(approvals)
                .where(approvals.c.approval_id == approval_id)
                .values(decision="invalidated", decided_by=actor_id, decided_at=stamp)
            )
            conflict_error = "Approval no longer matches the operation snapshot."
        elif op.cancelled_at is not None or op.state == "superseded":
            raise ApprovalConflictError("Operation is cancelled or superseded.")
        elif now.astimezone(UTC) >= _parse_iso(ticket.expires_at):
            conn.execute(
                update(approvals)
                .where(
                    and_(
                        approvals.c.approval_id == approval_id,
                        approvals.c.decision == "pending",
                    )
                )
                .values(decision="expired", decided_by=actor_id, decided_at=stamp)
            )
            conflict_error = "Approval ticket has expired."

        if conflict_error is None:
            next_decision = "approved" if decision == "approve" else "declined"
            updated = conn.execute(
                update(approvals)
                .where(
                    and_(
                        approvals.c.approval_id == approval_id,
                        approvals.c.tenant_id == tenant_id,
                        approvals.c.user_id == user_id,
                        approvals.c.revision == expected_revision,
                        approvals.c.decision == "pending",
                    )
                )
                .values(decision=next_decision, decided_by=actor_id, decided_at=stamp)
            )
            if updated.rowcount != 1:
                raise ApprovalConflictError(
                    "Approval decision conflicted with a concurrent update."
                )

            next_op_state = "approved" if decision == "approve" else "declined"
            op_updated = conn.execute(
                update(operations)
                .where(
                    and_(
                        operations.c.operation_id == ticket.operation_id,
                        operations.c.tenant_id == tenant_id,
                        operations.c.user_id == user_id,
                        operations.c.revision == expected_revision,
                        operations.c.state == "needs_approval",
                        operations.c.cancelled_at.is_(None),
                    )
                )
                .values(state=next_op_state, updated_at=stamp)
            )
            if op_updated.rowcount != 1:
                raise ApprovalConflictError("Operation state changed before decision could apply.")

            if decision == "decline":
                record_receipt_conn(
                    conn,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    receipt=ActionReceipt(
                        operation_id=ticket.operation_id,
                        state="blocked",
                        reason="approval_declined",
                        next_step="none",
                        message="Action declined by user. No change was made.",
                    ),
                    now=now,
                )

            refreshed = conn.execute(
                select(approvals).where(approvals.c.approval_id == approval_id)
            ).one()
            return _row_to_ticket(refreshed)

    # Raising outside the transaction guarantees the `expired`/`invalidated` status persists.
    raise ApprovalConflictError(conflict_error)


def cancel_operation(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    operation_id: str,
    now: datetime,
) -> OperationRecord:
    """Cancel an unexecuted operation and invalidate any pending approvals."""
    stamp = _iso_utc(now)
    with engine.begin() as conn:
        op = get_operation_conn(
            conn, tenant_id=tenant_id, user_id=user_id, operation_id=operation_id
        )
        if op.state in {"verified", "claiming"}:
            raise ApprovalConflictError("Operation already claimed or verified.")
        conn.execute(
            update(operations)
            .where(
                and_(
                    operations.c.operation_id == operation_id,
                    operations.c.tenant_id == tenant_id,
                    operations.c.user_id == user_id,
                    operations.c.state.notin_(["verified", "claiming"]),
                )
            )
            .values(state="cancelled", cancelled_at=stamp, updated_at=stamp)
        )
        conn.execute(
            update(approvals)
            .where(
                and_(
                    approvals.c.operation_id == operation_id,
                    approvals.c.tenant_id == tenant_id,
                    approvals.c.user_id == user_id,
                    approvals.c.decision.in_(["pending", "approved"]),
                )
            )
            .values(decision="invalidated", decided_at=stamp)
        )
        record_receipt_conn(
            conn,
            tenant_id=tenant_id,
            user_id=user_id,
            receipt=ActionReceipt(
                operation_id=operation_id,
                state="blocked",
                reason="cancelled",
                next_step="none",
                message="Operation cancelled before execution. No change was made.",
            ),
            now=now,
        )
        return get_operation_conn(
            conn, tenant_id=tenant_id, user_id=user_id, operation_id=operation_id
        )


def edit_operation(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    operation_id: str,
    new_args: Mapping[str, Any],
    now: datetime,
) -> OperationRecord:
    """Create a fresh operation ID/revision for edited arguments and invalidate old approvals."""
    stamp = _iso_utc(now)
    new_canonical = canonical_json(new_args)
    with engine.begin() as conn:
        old = get_operation_conn(
            conn, tenant_id=tenant_id, user_id=user_id, operation_id=operation_id
        )
        if old.state in {"verified", "claiming", "superseded", "cancelled"}:
            raise ApprovalConflictError("Operation cannot be edited in its current state.")

        new_op_id = f"op_{uuid4().hex}"
        new_revision = old.revision + 1
        new_hash = compute_snapshot_hash(
            tenant_id=old.tenant_id,
            user_id=old.user_id,
            agent_id=old.agent_id,
            account_id=old.account_id,
            tool_name=old.tool_name,
            provider=old.provider,
            expected_resource_version=old.expected_resource_version,
            canonical_args_json=new_canonical,
        )
        conn.execute(
            insert(operations).values(
                operation_id=new_op_id,
                tenant_id=old.tenant_id,
                user_id=old.user_id,
                actor_id=old.actor_id,
                agent_id=old.agent_id,
                account_id=old.account_id,
                request_id=old.request_id,
                request_key=old.request_key,
                action_slot=old.action_slot,
                revision=new_revision,
                tool_name=old.tool_name,
                provider=old.provider,
                expected_resource_version=old.expected_resource_version,
                sources_json=old.sources_json,
                canonical_args_json=new_canonical,
                snapshot_hash=new_hash,
                state="draft",
                claim_count=0,
                expires_at=None,
                cancelled_at=None,
                superseded_by=None,
                created_at=stamp,
                updated_at=stamp,
            )
        )
        conn.execute(
            update(operations)
            .where(
                and_(
                    operations.c.operation_id == old.operation_id,
                    operations.c.tenant_id == tenant_id,
                    operations.c.user_id == user_id,
                )
            )
            .values(state="superseded", superseded_by=new_op_id, updated_at=stamp)
        )
        conn.execute(
            update(approvals)
            .where(
                and_(
                    approvals.c.operation_id == old.operation_id,
                    approvals.c.tenant_id == tenant_id,
                    approvals.c.user_id == user_id,
                    approvals.c.decision.in_(["pending", "approved"]),
                )
            )
            .values(decision="invalidated", decided_at=stamp)
        )
        return get_operation_conn(
            conn, tenant_id=tenant_id, user_id=user_id, operation_id=new_op_id
        )
