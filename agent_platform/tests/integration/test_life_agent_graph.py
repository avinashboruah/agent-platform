"""Integration tests for Phase 1D LangGraph workflow, restart, security, and CLI demo."""

from __future__ import annotations

import json
import stat
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from langgraph.types import Command
from sqlalchemy import func, select

from agent_platform.adapters.models.scripted import ScriptedModel
from agent_platform.agents.life_agent.agent import LifeAgent
from agent_platform.agents.life_agent.harness import build_life_agent_graph
from agent_platform.host.checkpoints.store import assert_checkpoint_owner, open_checkpointer
from agent_platform.host.errors import PermissionDeniedError, RequestKeyConflictError
from agent_platform.host.memory.fake import FakeMemoryProvider
from agent_platform.host.permissions.policy import (
    revoke_permission,
    seed_local_task_policy,
    set_permission,
)
from agent_platform.host.runtime import (
    LocalHostBridge,
    resume_life_agent_approval,
    run_life_agent_request,
)
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import receipts, tasks
from agent_platform.host.tools.tasks import list_tasks
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request

BASE_TIME = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)


def _req(
    *,
    user_id: str = "user-a",
    request_key: str = "demo-1",
    text: str = "Start the job application",
    mode: str = "execute",
) -> Any:
    return bind_host_request(
        ClientInput(
            text=text,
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


def test_graph_approve_restart_replay_and_decline(tmp_path: Path) -> None:
    """Full Phase 1D demo: approve across restart, replay once, decline second task."""
    host_db = tmp_path / "host.db"
    checkpoints_db = tmp_path / "checkpoints.db"
    upgrade_schema(host_db)

    engine_1 = create_host_engine(host_db)
    try:
        with engine_1.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="needs_approval",
                now=BASE_TIME,
            )

        paused = run_life_agent_request(
            engine=engine_1,
            checkpoints_path=checkpoints_db,
            request=_req(),
            clock=lambda: BASE_TIME,
        )
        assert paused.result.status == "awaiting_approval"
        assert paused.approval_id is not None
        assert paused.revision == 1
        assert stat.S_IMODE(checkpoints_db.stat().st_mode) == 0o600
        assert list_tasks(engine_1, tenant_id="local", user_id="user-a") == []
    finally:
        engine_1.dispose()

    # Restart process (new engine) before resuming approval.
    engine_2 = create_host_engine(host_db)
    try:
        resumed = resume_life_agent_approval(
            engine=engine_2,
            checkpoints_path=checkpoints_db,
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            agent_id="life-agent",
            approval_id=paused.approval_id,
            expected_revision=1,
            decision="approve",
            clock=lambda: BASE_TIME + timedelta(minutes=1),
        )
        assert resumed.result.status == "completed"
        assert len(resumed.result.receipts) == 1
        assert resumed.result.receipts[0].state == "verified"

        # Replay identical request -> original result, still 1 task.
        replay = run_life_agent_request(
            engine=engine_2,
            checkpoints_path=checkpoints_db,
            request=_req(),
            clock=lambda: BASE_TIME + timedelta(minutes=2),
        )
        assert replay.replayed is True
        assert replay.result.receipts == resumed.result.receipts
        assert len(list_tasks(engine_2, tenant_id="local", user_id="user-a")) == 1

        # Reuse same request key with changed content -> conflict.
        with pytest.raises(RequestKeyConflictError):
            run_life_agent_request(
                engine=engine_2,
                checkpoints_path=checkpoints_db,
                request=_req(text="Completely different task"),
                clock=lambda: BASE_TIME + timedelta(minutes=2),
            )

        # Decline a second task -> task list remains unchanged.
        paused_2 = run_life_agent_request(
            engine=engine_2,
            checkpoints_path=checkpoints_db,
            request=_req(request_key="demo-2", text="Decline this task"),
            clock=lambda: BASE_TIME + timedelta(minutes=3),
        )
        assert paused_2.approval_id is not None
        declined = resume_life_agent_approval(
            engine=engine_2,
            checkpoints_path=checkpoints_db,
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            agent_id="life-agent",
            approval_id=paused_2.approval_id,
            expected_revision=1,
            decision="decline",
            clock=lambda: BASE_TIME + timedelta(minutes=4),
        )
        assert declined.result.status == "failed"
        assert len(list_tasks(engine_2, tenant_id="local", user_id="user-a")) == 1
    finally:
        engine_2.dispose()


def test_fake_checkpoint_resume_cannot_bypass_host_approval(tmp_path: Path) -> None:
    """Resuming LangGraph directly with decision='approve' writes nothing without host approval."""
    host_db = tmp_path / "host.db"
    checkpoints_db = tmp_path / "checkpoints.db"
    upgrade_schema(host_db)
    engine = create_host_engine(host_db)
    try:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="needs_approval",
                now=BASE_TIME,
            )

        paused = run_life_agent_request(
            engine=engine,
            checkpoints_path=checkpoints_db,
            request=_req(request_key="bypass-test"),
            clock=lambda: BASE_TIME,
        )
        assert paused.result.status == "awaiting_approval"

        bridge = LocalHostBridge(engine, clock=lambda: BASE_TIME)
        agent = LifeAgent(model=ScriptedModel(), memory=FakeMemoryProvider())
        with open_checkpointer(checkpoints_db) as saver:
            graph = build_life_agent_graph(agent=agent, bridge=bridge, checkpointer=saver)
            out = graph.invoke(
                Command(resume={"decision": "approve"}),
                config={"configurable": {"thread_id": paused.thread_id}},
            )
        assert out["status"] == "awaiting_approval"
        assert list_tasks(engine, tenant_id="local", user_id="user-a") == []
    finally:
        engine.dispose()


def test_checkpoint_owner_check_and_lost_checkpoint_recovery(tmp_path: Path) -> None:
    """Wrong caller cannot access checkpoint; losing checkpoints.db still recovers via host.db."""
    with pytest.raises(PermissionDeniedError):
        assert_checkpoint_owner(
            {"tenant_id": "local", "user_id": "user-a", "agent_id": "life-agent"},
            tenant_id="local",
            user_id="user-b",
            agent_id="life-agent",
        )

    host_db = tmp_path / "host.db"
    checkpoints_db = tmp_path / "checkpoints.db"
    upgrade_schema(host_db)
    engine = create_host_engine(host_db)
    try:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="needs_approval",
                now=BASE_TIME,
            )

        paused = run_life_agent_request(
            engine=engine,
            checkpoints_path=checkpoints_db,
            request=_req(request_key="lost-cp"),
            clock=lambda: BASE_TIME,
        )
        assert paused.approval_id is not None

        # Delete checkpoints.db to simulate lost checkpoint storage.
        checkpoints_db.unlink()
        recovered = resume_life_agent_approval(
            engine=engine,
            checkpoints_path=checkpoints_db,
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            agent_id="life-agent",
            approval_id=paused.approval_id,
            expected_revision=1,
            decision="approve",
            clock=lambda: BASE_TIME + timedelta(minutes=1),
        )
        assert recovered.result.status == "completed"
        assert len(list_tasks(engine, tenant_id="local", user_id="user-a")) == 1
    finally:
        engine.dispose()


def test_revoked_permission_blocks_resumed_graph(tmp_path: Path) -> None:
    """Revoking access while paused blocks execution on resume."""
    host_db = tmp_path / "host.db"
    checkpoints_db = tmp_path / "checkpoints.db"
    upgrade_schema(host_db)
    engine = create_host_engine(host_db)
    try:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="needs_approval",
                now=BASE_TIME,
            )

        paused = run_life_agent_request(
            engine=engine,
            checkpoints_path=checkpoints_db,
            request=_req(request_key="revoke-mid-pause"),
            clock=lambda: BASE_TIME,
        )
        assert paused.approval_id is not None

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

        res = resume_life_agent_approval(
            engine=engine,
            checkpoints_path=checkpoints_db,
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            agent_id="life-agent",
            approval_id=paused.approval_id,
            expected_revision=1,
            decision="approve",
            clock=lambda: BASE_TIME + timedelta(minutes=1),
        )
        assert res.result.status == "failed"
        assert res.result.receipts[0].reason == "permission_denied"
        with engine.connect() as conn:
            assert conn.execute(select(func.count()).select_from(tasks)).scalar_one() == 0
            assert conn.execute(select(func.count()).select_from(receipts)).scalar_one() == 1
    finally:
        engine.dispose()


def test_terminal_demo_end_to_end_across_subprocesses(tmp_path: Path) -> None:
    """Exact Phase 1D terminal workflow across separate Python processes."""
    data_dir = tmp_path / "demo_state"

    def cli(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "agent_platform", *args],
            check=False,
            capture_output=True,
            text=True,
        )

    r1 = cli(
        "run",
        "--data-dir",
        str(data_dir),
        "--text",
        "Start the job application",
        "--request-key",
        "term-1",
        "--timezone",
        "Asia/Kolkata",
    )
    assert r1.returncode == 0
    d1 = json.loads(r1.stdout)
    assert d1["result"]["status"] == "completed"
    assert d1["result"]["receipts"][0]["state"] == "verified"

    # Repeat the original request -> returns original receipt, still 1 task.
    r3 = cli(
        "run",
        "--data-dir",
        str(data_dir),
        "--text",
        "Start the job application",
        "--request-key",
        "term-1",
        "--timezone",
        "Asia/Kolkata",
    )
    assert r3.returncode == 0
    d3 = json.loads(r3.stdout)
    assert d3["replayed"] is True
    assert d3["result"]["receipts"] == d1["result"]["receipts"]

    listed = cli("tasks", "--data-dir", str(data_dir))
    assert listed.returncode == 0
    tasks_data = json.loads(listed.stdout)["tasks"]
    assert len(tasks_data) == 1
    assert tasks_data[0]["title"] == "Start the job application"


def test_pending_approval_does_not_auto_execute_after_policy_change(tmp_path: Path) -> None:
    """A task staged under `needs_approval` stays paused even after switching to `allow_auto`."""
    host_db = tmp_path / "host.db"
    checkpoints_db = tmp_path / "checkpoints.db"
    upgrade_schema(host_db)
    engine = create_host_engine(host_db)
    try:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="needs_approval",
                now=BASE_TIME,
            )

        paused = run_life_agent_request(
            engine=engine,
            checkpoints_path=checkpoints_db,
            request=_req(request_key="staged-before-change", text="Wait for approval"),
            clock=lambda: BASE_TIME,
        )
        assert paused.result.status == "awaiting_approval"
        assert paused.approval_id is not None
        assert list_tasks(engine, tenant_id="local", user_id="user-a") == []

        # Flip policy to allow_auto after the task was already staged.
        with engine.begin() as conn:
            set_permission(
                conn,
                tenant_id="local",
                user_id="user-a",
                agent_id="life-agent",
                account_id="local",
                tool_name="tasks.create",
                effect="allow_auto",
                now=BASE_TIME + timedelta(minutes=1),
            )

        # Replaying the staged request does NOT silently execute it.
        replayed = run_life_agent_request(
            engine=engine,
            checkpoints_path=checkpoints_db,
            request=_req(request_key="staged-before-change", text="Wait for approval"),
            clock=lambda: BASE_TIME + timedelta(minutes=2),
        )
        assert replayed.result.status == "awaiting_approval"
        assert list_tasks(engine, tenant_id="local", user_id="user-a") == []

        # Direct executor call on the staged op also refuses to skip approval.
        bridge = LocalHostBridge(engine, clock=lambda: BASE_TIME + timedelta(minutes=2))
        receipt = bridge.execute(
            tenant_id="local",
            user_id="user-a",
            operation_id=paused.result.proposals[0].operation_id,
            expected_revision=1,
        )
        assert receipt.state == "needs_approval"
        assert list_tasks(engine, tenant_id="local", user_id="user-a") == []
    finally:
        engine.dispose()
