"""Unit tests for Phase 1C permissions, approvals, expiry, edit, and cancellation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine, select

from agent_platform.host.approvals.service import (
    cancel_operation,
    create_approval,
    decide_approval,
    edit_operation,
)
from agent_platform.host.errors import ApprovalConflictError
from agent_platform.host.operations.service import register_request_operation
from agent_platform.host.permissions.policy import (
    PolicyEffect,
    evaluate_policy,
    revoke_permission,
    seed_local_task_policy,
)
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import approvals
from agent_platform.host.tools.executor import execute_operation
from agent_platform.host.tools.tasks import list_tasks
from agent_platform.shared.contracts import (
    ClientInput,
    HostContext,
    ProposedAction,
    bind_host_request,
)

BASE_TIME = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)


def _setup_engine(
    tmp_path: Path,
    *,
    seed: bool = True,
    tasks_create_effect: PolicyEffect = "needs_approval",
) -> Engine:
    db_path = tmp_path / "host.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    if seed:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect=tasks_create_effect,
                now=BASE_TIME,
            )
    return engine


def _register_task(
    engine: Engine,
    *,
    request_key: str = "rk-1",
    title: str = "Start the job application",
    mode: str = "execute",
) -> tuple[str, int]:
    client = ClientInput(
        text=title,
        request_key=request_key,
        timezone="Asia/Kolkata",
        mode="execute" if mode == "execute" else "preview",
    )
    context = HostContext(
        tenant_id="local",
        user_id="user-a",
        actor_id="user-a",
        agent_id="life-agent",
        account_id="local",
        session_id="sess-1",
        source="cli",
    )
    req = bind_host_request(client, context, request_id="req_1")
    proposal = ProposedAction.from_args(
        operation_id="op_client_hint",
        revision=1,
        tool_name="tasks.create",
        provider="local",
        account_id="local",
        sources=("user",),
        args={"title": title, "timezone": "Asia/Kolkata"},
    )
    reg = register_request_operation(engine, req, proposal, now=BASE_TIME)
    return reg.operation.operation_id, reg.operation.revision


def test_default_policy_is_deny(tmp_path: Path) -> None:
    """Missing permission rows fail closed to `deny`."""
    engine = _setup_engine(tmp_path, seed=False)
    try:
        with engine.connect() as conn:
            assert (
                evaluate_policy(
                    conn,
                    tenant_id="local",
                    user_id="user-a",
                    agent_id="life-agent",
                    account_id="local",
                    tool_name="tasks.create",
                )
                == "deny"
            )
    finally:
        engine.dispose()


def test_expired_approval_fails_at_decision_and_execution(tmp_path: Path) -> None:
    """An expired approval cannot be accepted or executed."""
    engine = _setup_engine(tmp_path)
    try:
        op_id, rev = _register_task(engine)
        ticket = create_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_id,
            authorized_actor_id="user-a",
            now=BASE_TIME,
            ttl=timedelta(minutes=5),
        )
        with pytest.raises(ApprovalConflictError, match="expired"):
            decide_approval(
                engine,
                tenant_id="local",
                user_id="user-a",
                actor_id="user-a",
                approval_id=ticket.approval_id,
                expected_revision=rev,
                decision="approve",
                now=BASE_TIME + timedelta(minutes=6),
            )
        with engine.connect() as conn:
            saved_decision = conn.execute(
                select(approvals.c.decision).where(approvals.c.approval_id == ticket.approval_id)
            ).scalar_one()
        assert saved_decision == "expired"
        assert list_tasks(engine, tenant_id="local", user_id="user-a") == []

        # Also verify execution blocks an approved ticket that later expires.
        op_id_2, rev_2 = _register_task(engine, request_key="rk-2")
        ticket_2 = create_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_id_2,
            authorized_actor_id="user-a",
            now=BASE_TIME,
            ttl=timedelta(minutes=5),
        )
        decide_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            approval_id=ticket_2.approval_id,
            expected_revision=rev_2,
            decision="approve",
            now=BASE_TIME + timedelta(minutes=1),
        )
        receipt = execute_operation(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_id_2,
            expected_revision=rev_2,
            now=BASE_TIME + timedelta(minutes=6),
        )
        assert receipt.state == "blocked"
        assert receipt.reason == "approval_expired"
        assert list_tasks(engine, tenant_id="local", user_id="user-a") == []
    finally:
        engine.dispose()


def test_decline_and_cancel_leave_zero_tasks(tmp_path: Path) -> None:
    """Declining or cancelling an operation prevents any task write."""
    engine = _setup_engine(tmp_path)
    try:
        op_1, rev_1 = _register_task(engine, request_key="rk-decline", title="Decline me")
        t_1 = create_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_1,
            authorized_actor_id="user-a",
            now=BASE_TIME,
        )
        decide_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            approval_id=t_1.approval_id,
            expected_revision=rev_1,
            decision="decline",
            now=BASE_TIME,
        )
        r_1 = execute_operation(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_1,
            expected_revision=rev_1,
            now=BASE_TIME,
        )
        assert r_1.state == "conflict"

        op_2, rev_2 = _register_task(engine, request_key="rk-cancel", title="Cancel me")
        cancel_operation(
            engine, tenant_id="local", user_id="user-a", operation_id=op_2, now=BASE_TIME
        )
        r_2 = execute_operation(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_2,
            expected_revision=rev_2,
            now=BASE_TIME,
        )
        assert r_2.state == "blocked"
        assert r_2.reason == "cancelled"
        assert list_tasks(engine, tenant_id="local", user_id="user-a") == []
    finally:
        engine.dispose()


def test_edit_and_revoked_access_invalidate_old_approval(tmp_path: Path) -> None:
    """Editing arguments or revoking permission stops the old approval from executing."""
    engine = _setup_engine(tmp_path)
    try:
        op_1, rev_1 = _register_task(engine, request_key="rk-edit", title="Old title")
        t_1 = create_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_1,
            authorized_actor_id="user-a",
            now=BASE_TIME,
        )
        decide_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            approval_id=t_1.approval_id,
            expected_revision=rev_1,
            decision="approve",
            now=BASE_TIME,
        )
        edited = edit_operation(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_1,
            new_args={"title": "Edited title", "timezone": "Asia/Kolkata"},
            now=BASE_TIME,
        )
        assert edited.operation_id != op_1
        assert edited.revision == rev_1 + 1
        old_res = execute_operation(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_1,
            expected_revision=rev_1,
            now=BASE_TIME,
        )
        assert old_res.state == "conflict"
        assert list_tasks(engine, tenant_id="local", user_id="user-a") == []

        # Revoke permission after approval -> execution blocked.
        op_2, rev_2 = _register_task(engine, request_key="rk-revoke", title="Blocked after revoke")
        t_2 = create_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_2,
            authorized_actor_id="user-a",
            now=BASE_TIME,
        )
        decide_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            approval_id=t_2.approval_id,
            expected_revision=rev_2,
            decision="approve",
            now=BASE_TIME,
        )
        with engine.begin() as conn:
            revoke_permission(
                conn,
                tenant_id="local",
                user_id="user-a",
                agent_id="life-agent",
                account_id="local",
                tool_name="tasks.create",
                now=BASE_TIME,
            )
        revoked_res = execute_operation(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_2,
            expected_revision=rev_2,
            now=BASE_TIME,
        )
        assert revoked_res.state == "blocked"
        assert revoked_res.reason == "permission_denied"
        assert list_tasks(engine, tenant_id="local", user_id="user-a") == []
    finally:
        engine.dispose()


def test_wrong_actor_cannot_decide_approval(tmp_path: Path) -> None:
    """Only the authorized actor can approve or decline a ticket."""
    engine = _setup_engine(tmp_path)
    try:
        op_id, rev = _register_task(engine)
        ticket = create_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_id,
            authorized_actor_id="user-a",
            now=BASE_TIME,
        )
        with pytest.raises(ApprovalConflictError, match="not authorized"):
            decide_approval(
                engine,
                tenant_id="local",
                user_id="user-a",
                actor_id="user-impostor",
                approval_id=ticket.approval_id,
                expected_revision=rev,
                decision="approve",
                now=BASE_TIME,
            )
    finally:
        engine.dispose()


def test_indirect_source_downgrades_allow_auto_tasks_create(tmp_path: Path) -> None:
    """`allow_auto` on `tasks.create` applies only to direct user sources and channels."""
    engine = _setup_engine(tmp_path, tasks_create_effect="allow_auto")
    try:
        with engine.connect() as conn:
            # Direct user origins are allowed automatically.
            for src in (("user",), ("local",)):
                for req_src in ("cli", "web", "livekit"):
                    assert (
                        evaluate_policy(
                            conn,
                            tenant_id="local",
                            user_id="user-a",
                            agent_id="life-agent",
                            account_id="local",
                            tool_name="tasks.create",
                            sources=src,
                            request_source=req_src,
                        )
                        == "allow_auto"
                    )

            # Untrusted, mixed, empty, missing, or non-user request sources require approval.
            for bad_sources in (
                ("email",),
                ("web",),
                ("mcp",),
                ("external-file",),
                ("user", "email"),
                (),
                None,
            ):
                assert (
                    evaluate_policy(
                        conn,
                        tenant_id="local",
                        user_id="user-a",
                        agent_id="life-agent",
                        account_id="local",
                        tool_name="tasks.create",
                        sources=bad_sources,
                        request_source="web",
                    )
                    == "needs_approval"
                )
            assert (
                evaluate_policy(
                    conn,
                    tenant_id="local",
                    user_id="user-a",
                    agent_id="life-agent",
                    account_id="local",
                    tool_name="tasks.create",
                    sources=("user",),
                    request_source="scheduler",
                )
                == "needs_approval"
            )

        # Execution layer also blocks indirect email-sourced task without approval.
        client = ClientInput(
            text="Follow up with sender",
            request_key="rk-email-task",
            timezone="Asia/Kolkata",
            mode="execute",
        )
        ctx = HostContext(
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            agent_id="life-agent",
            account_id="local",
            session_id="sess-email",
            source="web",
        )
        req = bind_host_request(client, ctx, request_id="req_email")
        proposal = ProposedAction.from_args(
            operation_id="op_email_hint",
            revision=1,
            tool_name="tasks.create",
            provider="local",
            account_id="local",
            sources=("user", "email"),
            args={"title": "Follow up with sender", "timezone": "Asia/Kolkata"},
        )
        reg = register_request_operation(engine, req, proposal, now=BASE_TIME)
        receipt = execute_operation(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=reg.operation.operation_id,
            expected_revision=reg.operation.revision,
            now=BASE_TIME,
        )
        assert receipt.state == "needs_approval"
        assert list_tasks(engine, tenant_id="local", user_id="user-a") == []
    finally:
        engine.dispose()


def test_seed_local_task_policy_preserves_existing_choice(tmp_path: Path) -> None:
    """Re-seeding defaults never overwrites an existing user permission choice."""
    engine = _setup_engine(tmp_path, tasks_create_effect="needs_approval")
    try:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="allow_auto",
                now=BASE_TIME + timedelta(minutes=1),
            )
        with engine.connect() as conn:
            assert (
                evaluate_policy(
                    conn,
                    tenant_id="local",
                    user_id="user-a",
                    agent_id="life-agent",
                    account_id="local",
                    tool_name="tasks.create",
                    sources=("user",),
                    request_source="web",
                )
                == "needs_approval"
            )
    finally:
        engine.dispose()
