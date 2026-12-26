"""Integration tests for idempotency, double-approval, restart replay, atomicity, and isolation."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select

from agent_platform.host.approvals.service import create_approval, decide_approval
from agent_platform.host.errors import ApprovalConflictError, NotFoundError, RequestKeyConflictError
from agent_platform.host.operations.service import get_operation_outcome, register_request_operation
from agent_platform.host.permissions.policy import seed_local_task_policy
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import receipts, tasks
from agent_platform.host.tools import executor as executor_mod
from agent_platform.host.tools.executor import execute_operation
from agent_platform.host.tools.tasks import list_tasks
from agent_platform.shared.contracts import (
    ClientInput,
    HostContext,
    ProposedAction,
    bind_host_request,
)

BASE_TIME = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)


def _make_req_and_proposal(
    *,
    user_id: str = "user-a",
    request_key: str = "rk-1",
    title: str = "Start the job application",
    mode: str = "execute",
) -> tuple[object, ProposedAction]:
    req = bind_host_request(
        ClientInput(
            text=title,
            request_key=request_key,
            timezone="Asia/Kolkata",
            mode="execute" if mode == "execute" else "preview",
        ),
        HostContext(
            tenant_id="local",
            user_id=user_id,
            actor_id=user_id,
            agent_id="life-agent",
            account_id="local",
            session_id="sess-1",
            source="cli",
        ),
        request_id=f"req_{request_key}",
    )
    prop = ProposedAction.from_args(
        operation_id="op_hint",
        revision=1,
        tool_name="tasks.create",
        provider="local",
        account_id="local",
        sources=("user",),
        args={"title": title, "timezone": "Asia/Kolkata"},
    )
    return req, prop


def test_double_approve_restart_replay_and_key_conflict(tmp_path: Path) -> None:
    """One claim succeeds, restart replay returns the same receipt, changed reuse conflicts."""
    db_path = tmp_path / "host.db"
    upgrade_schema(db_path)

    engine = create_host_engine(db_path)
    try:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="needs_approval",
                now=BASE_TIME,
            )

        req, prop = _make_req_and_proposal()
        reg = register_request_operation(engine, req, prop, now=BASE_TIME)  # type: ignore[arg-type]
        op_id = reg.operation.operation_id
        ticket = create_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_id,
            authorized_actor_id="user-a",
            now=BASE_TIME,
        )
        decide_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            approval_id=ticket.approval_id,
            expected_revision=1,
            decision="approve",
            now=BASE_TIME,
        )
        # Second approve attempt must fail.
        with pytest.raises(ApprovalConflictError):
            decide_approval(
                engine,
                tenant_id="local",
                user_id="user-a",
                actor_id="user-a",
                approval_id=ticket.approval_id,
                expected_revision=1,
                decision="approve",
                now=BASE_TIME,
            )

        receipt = execute_operation(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_id,
            expected_revision=1,
            now=BASE_TIME,
        )
        assert receipt.state == "verified"
        assert receipt.evidence_type == "read_back"
    finally:
        engine.dispose()

    # Simulate process restart with a brand-new engine.
    restarted = create_host_engine(db_path)
    try:
        req_same, prop_same = _make_req_and_proposal()
        replay = register_request_operation(restarted, req_same, prop_same, now=BASE_TIME)  # type: ignore[arg-type]
        assert replay.replayed is True
        assert replay.operation.operation_id == op_id

        replay_receipt = execute_operation(
            restarted,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_id,
            expected_revision=1,
            now=BASE_TIME,
        )
        assert replay_receipt == receipt

        saved_tasks = list_tasks(restarted, tenant_id="local", user_id="user-a")
        assert len(saved_tasks) == 1

        # Reusing the same request key with different content fails without altering state.
        req_changed, prop_changed = _make_req_and_proposal(title="Different task")
        with pytest.raises(RequestKeyConflictError):
            register_request_operation(restarted, req_changed, prop_changed, now=BASE_TIME)  # type: ignore[arg-type]

        assert len(list_tasks(restarted, tenant_id="local", user_id="user-a")) == 1
        assert list_tasks(restarted, tenant_id="local", user_id="user-a")[0].title == (
            "Start the job application"
        )
    finally:
        restarted.dispose()


def test_crash_during_local_write_rolls_back_atomically(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If read-back fails mid-transaction, neither task nor receipt is persisted."""
    db_path = tmp_path / "host.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    try:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="needs_approval",
                now=BASE_TIME,
            )

        req, prop = _make_req_and_proposal(request_key="rk-crash")
        reg = register_request_operation(engine, req, prop, now=BASE_TIME)  # type: ignore[arg-type]
        op_id = reg.operation.operation_id
        ticket = create_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_id,
            authorized_actor_id="user-a",
            now=BASE_TIME,
        )
        decide_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            approval_id=ticket.approval_id,
            expected_revision=1,
            decision="approve",
            now=BASE_TIME,
        )

        monkeypatch.setattr(executor_mod, "get_task_by_id_conn", lambda *args, **kwargs: None)
        with pytest.raises(RuntimeError, match="read-back failed"):
            execute_operation(
                engine,
                tenant_id="local",
                user_id="user-a",
                operation_id=op_id,
                expected_revision=1,
                now=BASE_TIME,
            )

        with engine.connect() as conn:
            task_count = conn.execute(select(func.count()).select_from(tasks)).scalar_one()
            receipt_count = conn.execute(select(func.count()).select_from(receipts)).scalar_one()
        assert task_count == 0
        assert receipt_count == 0
    finally:
        engine.dispose()


def test_user_isolation_blocks_cross_user_reads(tmp_path: Path) -> None:
    """A second synthetic user cannot see the first user's task, operation, or receipt."""
    db_path = tmp_path / "host.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    try:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="needs_approval",
                now=BASE_TIME,
            )
            seed_local_task_policy(conn, tenant_id="local", user_id="user-b", now=BASE_TIME)

        req, prop = _make_req_and_proposal(user_id="user-a", request_key="rk-priv")
        reg = register_request_operation(engine, req, prop, now=BASE_TIME)  # type: ignore[arg-type]
        op_id = reg.operation.operation_id
        ticket = create_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_id,
            authorized_actor_id="user-a",
            now=BASE_TIME,
        )
        decide_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            approval_id=ticket.approval_id,
            expected_revision=1,
            decision="approve",
            now=BASE_TIME,
        )
        execute_operation(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=op_id,
            expected_revision=1,
            now=BASE_TIME,
        )

        assert list_tasks(engine, tenant_id="local", user_id="user-b") == []
        with pytest.raises(NotFoundError):
            get_operation_outcome(engine, tenant_id="local", user_id="user-b", operation_id=op_id)
    finally:
        engine.dispose()
