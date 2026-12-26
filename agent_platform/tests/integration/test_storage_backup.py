"""Integration tests for Alembic migration, WAL mode, backup, and restore."""

from __future__ import annotations

import stat
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text

from agent_platform.host.approvals.service import create_approval, decide_approval
from agent_platform.host.operations.service import register_request_operation
from agent_platform.host.permissions.policy import seed_local_task_policy
from agent_platform.host.storage.db import (
    backup_database,
    create_host_engine,
    restore_database,
    upgrade_schema,
)
from agent_platform.host.tools.executor import execute_operation
from agent_platform.host.tools.tasks import list_tasks
from agent_platform.shared.contracts import (
    ClientInput,
    HostContext,
    ProposedAction,
    bind_host_request,
)

BASE_TIME = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)


def test_fresh_db_wal_foreign_keys_and_backup_restore(tmp_path: Path) -> None:
    """Migrations configure WAL + FKs and backup/restore preserves committed tasks."""
    db_path = tmp_path / "host.db"
    backup_path = tmp_path / "backups" / "host.bak.db"
    restored_path = tmp_path / "restored" / "host.db"

    upgrade_schema(db_path)
    assert stat.S_IMODE(db_path.stat().st_mode) == 0o600

    engine = create_host_engine(db_path)
    try:
        with engine.begin() as conn:
            journal_mode = conn.execute(text("PRAGMA journal_mode")).scalar_one()
            foreign_keys = conn.execute(text("PRAGMA foreign_keys")).scalar_one()
            assert str(journal_mode).lower() == "wal"
            assert foreign_keys == 1
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="needs_approval",
                now=BASE_TIME,
            )

        req = bind_host_request(
            ClientInput(
                text="Backup test task",
                request_key="rk-backup",
                timezone="Asia/Kolkata",
                mode="execute",
            ),
            HostContext(
                tenant_id="local",
                user_id="user-a",
                actor_id="user-a",
                agent_id="life-agent",
                account_id="local",
                session_id="sess-1",
                source="cli",
            ),
            request_id="req_backup",
        )
        prop = ProposedAction.from_args(
            operation_id="op_hint",
            revision=1,
            tool_name="tasks.create",
            provider="local",
            account_id="local",
            sources=("user",),
            args={"title": "Backup test task", "timezone": "Asia/Kolkata"},
        )
        reg = register_request_operation(engine, req, prop, now=BASE_TIME)
        ticket = create_approval(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=reg.operation.operation_id,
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
        receipt = execute_operation(
            engine,
            tenant_id="local",
            user_id="user-a",
            operation_id=reg.operation.operation_id,
            expected_revision=1,
            now=BASE_TIME,
        )
        assert receipt.state == "verified"

        backup_database(db_path, backup_path)
        assert stat.S_IMODE(backup_path.stat().st_mode) == 0o600
    finally:
        engine.dispose()

    restore_database(backup_path, restored_path)
    assert stat.S_IMODE(restored_path.stat().st_mode) == 0o600

    restored_engine = create_host_engine(restored_path)
    try:
        items = list_tasks(restored_engine, tenant_id="local", user_id="user-a")
        assert len(items) == 1
        assert items[0].title == "Backup test task"
    finally:
        restored_engine.dispose()
