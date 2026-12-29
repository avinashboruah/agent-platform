"""Durable intent registration, request-key deduplication, and owner-scoped recovery."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import Connection, Engine, and_, insert, select

from agent_platform.host.errors import NotFoundError, RequestKeyConflictError
from agent_platform.host.storage.schema import operations, receipts, request_keys
from agent_platform.host.storage.transactions import write_transaction
from agent_platform.shared.contracts import (
    ActionReceipt,
    HostRequest,
    ProposedAction,
    canonical_json,
)


def _iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def compute_snapshot_hash(
    *,
    tenant_id: str,
    user_id: str,
    agent_id: str,
    account_id: str,
    tool_name: str,
    provider: str,
    expected_resource_version: str | None,
    canonical_args_json: str,
) -> str:
    """Compute a deterministic SHA-256 hash binding scope, target, and exact arguments."""
    envelope = canonical_json(
        {
            "account_id": account_id,
            "agent_id": agent_id,
            "args": json.loads(canonical_args_json),
            "expected_resource_version": expected_resource_version,
            "provider": provider,
            "tenant_id": tenant_id,
            "tool_name": tool_name,
            "user_id": user_id,
        }
    )
    return hashlib.sha256(envelope.encode("utf-8")).hexdigest()


def compute_intent_hash(
    *,
    agent_id: str,
    account_id: str,
    mode: str,
    text: str,
    timezone: str,
    tool_name: str,
    canonical_args_json: str,
) -> str:
    """Hash normalized request intent so request-key reuse with different content fails."""
    envelope = canonical_json(
        {
            "account_id": account_id,
            "agent_id": agent_id,
            "args": json.loads(canonical_args_json),
            "mode": mode,
            "text": text,
            "timezone": timezone,
            "tool_name": tool_name,
        }
    )
    return hashlib.sha256(envelope.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class OperationRecord:
    """Owner-scoped snapshot of a registered operation."""

    operation_id: str
    tenant_id: str
    user_id: str
    actor_id: str
    agent_id: str
    account_id: str
    request_id: str
    request_key: str
    action_slot: str
    revision: int
    tool_name: str
    provider: str
    expected_resource_version: str | None
    sources_json: str
    canonical_args_json: str
    snapshot_hash: str
    state: str
    claim_count: int
    expires_at: str | None
    cancelled_at: str | None
    superseded_by: str | None


@dataclass(frozen=True, slots=True)
class RegisteredOperation:
    """Result of registering an operation for a request key."""

    operation: OperationRecord
    replayed: bool


def _row_to_operation(row: Any) -> OperationRecord:
    m = row._mapping
    return OperationRecord(
        operation_id=m["operation_id"],
        tenant_id=m["tenant_id"],
        user_id=m["user_id"],
        actor_id=m["actor_id"],
        agent_id=m["agent_id"],
        account_id=m["account_id"],
        request_id=m["request_id"],
        request_key=m["request_key"],
        action_slot=m["action_slot"],
        revision=m["revision"],
        tool_name=m["tool_name"],
        provider=m["provider"],
        expected_resource_version=m["expected_resource_version"],
        sources_json=m["sources_json"],
        canonical_args_json=m["canonical_args_json"],
        snapshot_hash=m["snapshot_hash"],
        state=m["state"],
        claim_count=m["claim_count"],
        expires_at=m["expires_at"],
        cancelled_at=m["cancelled_at"],
        superseded_by=m["superseded_by"],
    )


def get_operation_conn(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    operation_id: str,
) -> OperationRecord:
    """Load an operation strictly scoped to `(tenant_id, user_id)`."""
    stmt = select(operations).where(
        and_(
            operations.c.operation_id == operation_id,
            operations.c.tenant_id == tenant_id,
            operations.c.user_id == user_id,
        )
    )
    row = conn.execute(stmt).first()
    if row is None:
        raise NotFoundError("Operation not found.")
    return _row_to_operation(row)


def get_latest_receipt_conn(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    operation_id: str,
) -> ActionReceipt | None:
    """Return the most recent owner-scoped receipt for an operation, if any."""
    stmt = (
        select(receipts)
        .where(
            and_(
                receipts.c.operation_id == operation_id,
                receipts.c.tenant_id == tenant_id,
                receipts.c.user_id == user_id,
            )
        )
        .order_by(receipts.c.created_at.desc(), receipts.c.receipt_id.desc())
        .limit(1)
    )
    row = conn.execute(stmt).first()
    if row is None:
        return None
    m = row._mapping
    return ActionReceipt(
        operation_id=m["operation_id"],
        state=m["state"],
        reason=m["reason"],
        next_step=m["next_step"],
        evidence_type=m["evidence_type"],
        target=m["target"],
        resource_version=m["resource_version"],
        message=m["message"],
    )


def register_request_operation(
    engine: Engine,
    request: HostRequest,
    proposal: ProposedAction,
    *,
    action_slot: str = "task_1",
    now: datetime,
) -> RegisteredOperation:
    """Register a proposal idempotently under `(tenant, user, request_key)`."""
    intent_hash = compute_intent_hash(
        agent_id=request.agent_id,
        account_id=request.account_id,
        mode=request.mode,
        text=request.text,
        timezone=request.timezone,
        tool_name=proposal.tool_name,
        canonical_args_json=proposal.canonical_args_json,
    )
    snapshot_hash = compute_snapshot_hash(
        tenant_id=request.tenant_id,
        user_id=request.user_id,
        agent_id=request.agent_id,
        account_id=request.account_id,
        tool_name=proposal.tool_name,
        provider=proposal.provider,
        expected_resource_version=proposal.expected_resource_version,
        canonical_args_json=proposal.canonical_args_json,
    )
    stamp = _iso_utc(now)
    with write_transaction(engine) as conn:
        existing_key = conn.execute(
            select(request_keys.c.intent_hash, request_keys.c.operation_id).where(
                and_(
                    request_keys.c.tenant_id == request.tenant_id,
                    request_keys.c.user_id == request.user_id,
                    request_keys.c.request_key == request.request_key,
                )
            )
        ).first()
        if existing_key is not None:
            saved_hash, saved_op_id = existing_key[0], existing_key[1]
            if saved_hash != intent_hash:
                raise RequestKeyConflictError(
                    "Request key was already used with different request content."
                )
            existing_op = get_operation_conn(
                conn,
                tenant_id=request.tenant_id,
                user_id=request.user_id,
                operation_id=saved_op_id,
            )
            return RegisteredOperation(operation=existing_op, replayed=True)

        op_id = f"op_{uuid4().hex}"
        conn.execute(
            insert(operations).values(
                operation_id=op_id,
                tenant_id=request.tenant_id,
                user_id=request.user_id,
                actor_id=request.actor_id,
                agent_id=request.agent_id,
                account_id=request.account_id,
                request_id=request.request_id,
                request_key=request.request_key,
                action_slot=action_slot,
                revision=1,
                tool_name=proposal.tool_name,
                provider=proposal.provider,
                expected_resource_version=proposal.expected_resource_version,
                sources_json=json.dumps(list(proposal.sources)),
                canonical_args_json=proposal.canonical_args_json,
                snapshot_hash=snapshot_hash,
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
            insert(request_keys).values(
                tenant_id=request.tenant_id,
                user_id=request.user_id,
                request_key=request.request_key,
                intent_hash=intent_hash,
                operation_id=op_id,
                created_at=stamp,
            )
        )
        saved_op = get_operation_conn(
            conn,
            tenant_id=request.tenant_id,
            user_id=request.user_id,
            operation_id=op_id,
        )
        return RegisteredOperation(operation=saved_op, replayed=False)


def record_receipt_conn(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    receipt: ActionReceipt,
    now: datetime,
) -> ActionReceipt:
    """Persist an execution or decision receipt inside the caller's transaction."""
    conn.execute(
        insert(receipts).values(
            receipt_id=f"rcpt_{uuid4().hex}",
            operation_id=receipt.operation_id,
            tenant_id=tenant_id,
            user_id=user_id,
            state=receipt.state,
            reason=receipt.reason,
            next_step=receipt.next_step,
            evidence_type=receipt.evidence_type,
            target=receipt.target,
            resource_version=receipt.resource_version,
            message=receipt.message,
            created_at=_iso_utc(now),
        )
    )
    return receipt


def get_operation_outcome(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    operation_id: str,
) -> tuple[OperationRecord, ActionReceipt | None]:
    """Recover an operation and its latest receipt for the authenticated owner."""
    with engine.connect() as conn:
        op = get_operation_conn(
            conn,
            tenant_id=tenant_id,
            user_id=user_id,
            operation_id=operation_id,
        )
        receipt = get_latest_receipt_conn(
            conn,
            tenant_id=tenant_id,
            user_id=user_id,
            operation_id=operation_id,
        )
        return op, receipt
