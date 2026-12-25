"""Integration tests for Step 2 native task CRUD, calendar executor wiring, and life records."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine

from agent_platform.adapters.calendar.fake import FakeCalendarProvider
from agent_platform.host.approvals.service import create_approval, decide_approval
from agent_platform.host.operations.service import register_request_operation
from agent_platform.host.permissions.policy import seed_local_task_policy, set_permission
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.tools.executor import execute_operation
from agent_platform.host.tools.life_records import (
    build_review_summary,
    create_goal,
    create_routine,
    list_goals,
    list_habit_checkins,
    list_routines,
    record_habit_checkin,
)
from agent_platform.host.tools.tasks import get_task, list_tasks, query_next_action
from agent_platform.shared.contracts import (
    ClientInput,
    HostContext,
    ProposedAction,
    bind_host_request,
)

BASE_TIME = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)
IST = ZoneInfo("Asia/Kolkata")


def _setup_engine(tmp_path: Path) -> Engine:
    db_path = tmp_path / "host.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    with engine.begin() as conn:
        seed_local_task_policy(conn, tenant_id="local", user_id="user-a", now=BASE_TIME)
        for tool in ("tasks.update", "tasks.complete", "tasks.delete"):
            set_permission(
                conn,
                tenant_id="local",
                user_id="user-a",
                agent_id="life-agent",
                account_id="local",
                tool_name=tool,
                effect="needs_approval",
                now=BASE_TIME,
            )
        for tool in ("calendar.event.create", "calendar.event.move"):
            set_permission(
                conn,
                tenant_id="local",
                user_id="user-a",
                agent_id="life-agent",
                account_id="local",
                tool_name=tool,
                effect="needs_approval",
                now=BASE_TIME,
            )
    return engine


def _approve_and_execute(
    engine: Engine,
    *,
    request_key: str,
    tool_name: str,
    args: dict[str, Any],
    provider: str = "local",
    calendar: FakeCalendarProvider | None = None,
) -> Any:
    req = bind_host_request(
        ClientInput(
            text=f"run {tool_name}",
            request_key=request_key,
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
        request_id=f"req_{request_key}",
    )
    prop = ProposedAction.from_args(
        operation_id="op_hint",
        revision=1,
        tool_name=tool_name,
        provider=provider,
        account_id="local",
        sources=("user",),
        args=args,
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
    return execute_operation(
        engine,
        tenant_id="local",
        user_id="user-a",
        operation_id=reg.operation.operation_id,
        expected_revision=1,
        now=BASE_TIME,
        calendar=calendar,
    )


def test_alembic_upgrade_from_0001_to_0002_preserves_tasks(tmp_path: Path) -> None:
    """Upgrading an existing 0001 database preserves rows and adds Step 2 fields."""
    db_path = tmp_path / "host.db"
    alembic_dir = Path(__file__).resolve().parents[2] / "host" / "storage" / "alembic"
    cfg = Config()
    cfg.set_main_option("script_location", str(alembic_dir))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")

    command.upgrade(cfg, "0001_initial")
    engine = create_host_engine(db_path)
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql(
                "INSERT INTO operations (operation_id, tenant_id, user_id, actor_id, agent_id, "
                "account_id, request_id, request_key, action_slot, revision, tool_name, provider, "
                "sources_json, canonical_args_json, snapshot_hash, state, claim_count, created_at, "
                "updated_at) VALUES ('op_old', 'local', 'user-a', 'user-a', 'life-agent', 'local', "
                "'req_old', 'rk_old', 'task_1', 1, 'tasks.create', 'local', '[]', '{}', 'abc', "
                "'verified', 1, '2026-12-25T09:00:00+00:00', '2026-12-25T09:00:00+00:00')"
            )
            conn.exec_driver_sql(
                "INSERT INTO tasks (task_id, tenant_id, user_id, account_id, title, timezone, "
                "status, version, source_operation_id, created_at, updated_at) VALUES "
                "('task_old', 'local', 'user-a', 'local', 'Pre-migration task', 'Asia/Kolkata', "
                "'open', 1, 'op_old', '2026-12-25T09:00:00+00:00', '2026-12-25T09:00:00+00:00')"
            )
    finally:
        engine.dispose()

    command.upgrade(cfg, "head")
    upgraded = create_host_engine(db_path)
    try:
        saved = list_tasks(upgraded, tenant_id="local", user_id="user-a")
        assert len(saved) == 1
        assert saved[0].title == "Pre-migration task"
        assert saved[0].priority == 1
        assert saved[0].deleted_at is None
    finally:
        upgraded.dispose()


def test_native_task_crud_next_action_and_confirmed_delete(tmp_path: Path) -> None:
    """Create, read, update, query next action, complete, and confirmed-delete without a skill."""
    engine = _setup_engine(tmp_path)
    try:
        goal = create_goal(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Land an AI engineering role",
            now=BASE_TIME,
            target_date="2027-01-31",
        )
        r_low = _approve_and_execute(
            engine,
            request_key="t-low",
            tool_name="tasks.create",
            args={
                "title": "Clean repo notes",
                "timezone": "Asia/Kolkata",
                "priority": 3,
            },
        )
        r_high = _approve_and_execute(
            engine,
            request_key="t-high",
            tool_name="tasks.create",
            args={
                "title": "Start the job application",
                "timezone": "Asia/Kolkata",
                "priority": 1,
                "next_action": "Open the saved listing.",
                "goal_id": goal.goal_id,
            },
        )
        assert r_low.state == "verified"
        assert r_high.state == "verified"
        high_id = r_high.target

        # Next action picks priority 1 task first.
        nxt = query_next_action(engine, tenant_id="local", user_id="user-a")
        assert nxt is not None
        assert nxt.task_id == high_id
        assert nxt.next_action == "Open the saved listing."

        # Update advances v1 -> v2; stale v1 conflicts.
        upd = _approve_and_execute(
            engine,
            request_key="t-upd",
            tool_name="tasks.update",
            args={
                "task_id": high_id,
                "expected_version": 1,
                "notes": "Focus for 30 minutes.",
            },
        )
        assert upd.state == "verified"
        assert upd.resource_version == "v2"

        stale = _approve_and_execute(
            engine,
            request_key="t-stale",
            tool_name="tasks.update",
            args={"task_id": high_id, "expected_version": 1, "title": "Should fail"},
        )
        assert stale.state == "conflict"

        # Complete task (v2 -> v3).
        done = _approve_and_execute(
            engine,
            request_key="t-done",
            tool_name="tasks.complete",
            args={"task_id": high_id, "expected_version": 2},
        )
        assert done.state == "verified"
        assert done.resource_version == "v3"
        loaded = get_task(engine, tenant_id="local", user_id="user-a", task_id=high_id)
        assert loaded is not None and loaded.status == "completed"

        # Unconfirmed delete rejected.
        unconfirmed = _approve_and_execute(
            engine,
            request_key="t-del-no",
            tool_name="tasks.delete",
            args={"task_id": r_low.target, "expected_version": 1, "confirmed": False},
        )
        assert unconfirmed.state == "failed"
        assert unconfirmed.reason == "invalid_arguments"

        # Confirmed delete soft-deletes task and hides it from normal listings.
        deleted = _approve_and_execute(
            engine,
            request_key="t-del-yes",
            tool_name="tasks.delete",
            args={"task_id": r_low.target, "expected_version": 1, "confirmed": True},
        )
        assert deleted.state == "verified"
        assert len(list_tasks(engine, tenant_id="local", user_id="user-a")) == 1
        assert (
            len(list_tasks(engine, tenant_id="local", user_id="user-a", include_deleted=True)) == 2
        )
    finally:
        engine.dispose()


def test_calendar_ops_routed_through_single_executor(tmp_path: Path) -> None:
    """Fake calendar create/move/conflict/offline all execute through host policy + ledger."""
    engine = _setup_engine(tmp_path)
    cal = FakeCalendarProvider()
    start_9 = datetime(2026, 12, 26, 9, 0, tzinfo=IST).isoformat()
    end_930 = datetime(2026, 12, 26, 9, 30, tzinfo=IST).isoformat()
    start_10 = datetime(2026, 12, 26, 10, 0, tzinfo=IST).isoformat()
    end_1030 = datetime(2026, 12, 26, 10, 30, tzinfo=IST).isoformat()
    try:
        created = _approve_and_execute(
            engine,
            request_key="cal-create",
            tool_name="calendar.event.create",
            provider="fake-calendar",
            calendar=cal,
            args={
                "event_id": "study",
                "title": "Study block",
                "start": start_9,
                "end": end_930,
                "fixed": False,
            },
        )
        assert created.state == "verified"
        assert created.resource_version == "v1"

        moved = _approve_and_execute(
            engine,
            request_key="cal-move",
            tool_name="calendar.event.move",
            provider="fake-calendar",
            calendar=cal,
            args={
                "target": "study",
                "start": start_10,
                "end": end_1030,
                "eventVersion": "v1",
            },
        )
        assert moved.state == "verified"
        assert moved.resource_version == "v2"

        stale = _approve_and_execute(
            engine,
            request_key="cal-stale",
            tool_name="calendar.event.move",
            provider="fake-calendar",
            calendar=cal,
            args={
                "target": "study",
                "start": start_9,
                "end": end_930,
                "eventVersion": "v1",
            },
        )
        assert stale.state == "conflict"

        cal.available = False
        offline = _approve_and_execute(
            engine,
            request_key="cal-off",
            tool_name="calendar.event.move",
            provider="fake-calendar",
            calendar=cal,
            args={
                "target": "study",
                "start": start_9,
                "end": end_930,
                "eventVersion": "v2",
            },
        )
        assert offline.state == "unknown"
    finally:
        engine.dispose()


def test_routines_habits_goals_review_and_isolation(tmp_path: Path) -> None:
    """Goals, routines, habit check-ins, and review summary work natively and stay owner-scoped."""
    engine = _setup_engine(tmp_path)
    try:
        goal = create_goal(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Finish MVP",
            now=BASE_TIME,
        )
        routine = create_routine(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Evening workout",
            cadence="daily",
            now=BASE_TIME,
        )
        record_habit_checkin(
            engine,
            tenant_id="local",
            user_id="user-a",
            routine_id=routine.routine_id,
            local_date="2026-12-25",
            status="done",
            now=BASE_TIME,
        )
        record_habit_checkin(
            engine,
            tenant_id="local",
            user_id="user-a",
            routine_id=routine.routine_id,
            local_date="2026-12-26",
            status="missed",
            note="Late coding session",
            now=BASE_TIME,
        )
        # Re-recording same day updates idempotently (no duplicate row).
        record_habit_checkin(
            engine,
            tenant_id="local",
            user_id="user-a",
            routine_id=routine.routine_id,
            local_date="2026-12-26",
            status="skipped",
            note="Sick day",
            now=BASE_TIME,
        )

        _approve_and_execute(
            engine,
            request_key="g-t1",
            tool_name="tasks.create",
            args={
                "title": "Run Step 2 checks",
                "timezone": "Asia/Kolkata",
                "priority": 1,
                "next_action": "Run pytest.",
                "goal_id": goal.goal_id,
            },
        )
        summary = build_review_summary(
            period="weekly",
            goal_records=list_goals(engine, tenant_id="local", user_id="user-a"),
            task_records=list_tasks(engine, tenant_id="local", user_id="user-a"),
            checkin_records=list_habit_checkins(engine, tenant_id="local", user_id="user-a"),
        )
        assert summary.open_task_count == 1
        assert summary.completed_checkins == 1
        assert summary.missed_or_skipped_checkins == 1
        assert summary.goal_progress[0].total_tasks == 1
        assert summary.suggested_next_action == "Run pytest."

        # User B cannot see or write to User A's records, and User A cannot link to User B's goal.
        assert list_goals(engine, tenant_id="local", user_id="user-b") == []
        assert list_routines(engine, tenant_id="local", user_id="user-b") == []
        other_goal = create_goal(
            engine,
            tenant_id="local",
            user_id="user-b",
            account_id="local",
            title="User B private goal",
            now=BASE_TIME,
        )
        cross_link = _approve_and_execute(
            engine,
            request_key="g-cross",
            tool_name="tasks.create",
            args={
                "title": "Should fail cross-link",
                "timezone": "Asia/Kolkata",
                "goal_id": other_goal.goal_id,
            },
        )
        assert cross_link.state == "failed"
        assert cross_link.reason == "invalid_arguments"
        with pytest.raises(ValueError, match="Routine not found"):
            record_habit_checkin(
                engine,
                tenant_id="local",
                user_id="user-b",
                routine_id=routine.routine_id,
                local_date="2026-12-26",
                status="done",
                now=BASE_TIME,
            )
    finally:
        engine.dispose()
