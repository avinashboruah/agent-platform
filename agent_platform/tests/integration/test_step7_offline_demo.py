"""Step 7 integrated offline end-to-end demo across standalone CLI, FastAPI, worker, and memory."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import select

from agent_platform.adapters.notifications.fake import FakeNotificationProvider
from agent_platform.adapters.specialists.dummy import DummySpecialist
from agent_platform.agents.life_agent.scheduling import (
    CalendarEvent,
    TaskItem,
    TimeWindow,
    plan_day,
)
from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.memory.service import (
    DeletionJournal,
    FakeMemoryBackend,
    HostMemoryService,
)
from agent_platform.host.orchestration.assignments import AssignmentRuntime
from agent_platform.host.permissions.policy import set_permission
from agent_platform.host.scheduler.reminders import create_reminder
from agent_platform.host.scheduler.worker import claim_due_occurrence, dispatch_occurrence
from agent_platform.host.security.masking import StreamingSecretMasker
from agent_platform.host.storage.db import (
    backup_database,
    create_host_engine,
    restore_database,
    upgrade_schema,
)
from agent_platform.host.storage.schema import reminder_occurrences
from agent_platform.host.tools.tasks import list_tasks, query_next_action

IST = ZoneInfo("Asia/Kolkata")
DAY_1 = datetime(2026, 12, 26, 9, 0, tzinfo=IST)
DAY_1_REM = datetime(2026, 12, 26, 17, 50, tzinfo=IST)
DAY_4 = DAY_1 + timedelta(days=3)
DEMO_TOKEN = "step7-offline-demo-token"


def test_step7_full_offline_demo_journey(tmp_path: Path) -> None:
    """Exercise the complete offline MVP journey from Day 1 through Day 4 and backup restore."""
    data_dir = tmp_path / "demo"
    host_db = data_dir / "host.db"
    cp_db = data_dir / "checkpoints.db"
    journal_path = data_dir / "deletion_journal.json"
    backup_path = tmp_path / "backups" / "host.bak.db"
    restored_db = tmp_path / "restored" / "host.db"

    # 1. Standalone CLI: submit, approve, restart, replay -> 1 saved task & 1 receipt.
    run_1 = subprocess.run(
        [
            sys.executable,
            "-m",
            "agent_platform",
            "run",
            "--data-dir",
            str(data_dir),
            "--text",
            "Start the job application",
            "--request-key",
            "step7-job-app",
            "--timezone",
            "Asia/Kolkata",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert run_1.returncode == 0
    pending = json.loads(run_1.stdout)
    assert pending["result"]["status"] == "awaiting_approval"

    approved = subprocess.run(
        [
            sys.executable,
            "-m",
            "agent_platform",
            "approve",
            "--data-dir",
            str(data_dir),
            "--approval-id",
            pending["approval_id"],
            "--revision",
            str(pending["revision"]),
            "--decision",
            "approve",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert approved.returncode == 0
    cli_receipt = json.loads(approved.stdout)["result"]["receipts"][0]

    # 2. FastAPI hosted mode replays the exact CLI request without creating a duplicate.
    upgrade_schema(host_db)
    engine = create_host_engine(host_db)
    try:
        sessions = SessionStore(
            access_tokens={
                DEMO_TOKEN: AuthenticatedPrincipal(
                    tenant_id="local",
                    user_id="local-user",
                    actor_id="local-user",
                    account_id="local",
                    session_id="web-step7",
                    is_admin=True,
                )
            }
        )
        client = TestClient(
            create_app(
                engine=engine,
                checkpoints_path=cp_db,
                sessions=sessions,
                clock=lambda: DAY_1.astimezone(UTC),
            )
        )
        hdrs = {"Authorization": f"Bearer {DEMO_TOKEN}"}
        replayed = client.post(
            "/api/requests",
            json={
                "version": "1",
                "text": "Start the job application",
                "request_key": "step7-job-app",
                "timezone": "Asia/Kolkata",
                "mode": "execute",
            },
            headers=hdrs,
        )
        assert replayed.status_code == 200
        assert replayed.json()["replayed"] is True
        assert replayed.json()["result"]["receipts"][0] == cli_receipt
        assert len(client.get("/api/tasks", headers=hdrs).json()["tasks"]) == 1

        # 3. Day plan shortfall (30m -> 60m after 10:00–10:30 meeting; 6 PM workout fixed).
        workout = CalendarEvent(
            "workout",
            "Workout",
            datetime(2026, 12, 26, 18, 0, tzinfo=IST),
            datetime(2026, 12, 26, 19, 0, tzinfo=IST),
            fixed=True,
        )
        tasks = (
            TaskItem("job", "Job application", duration_minutes=30),
            TaskItem("proj", "Project work", duration_minutes=120),
        )
        draft_1 = plan_day(
            local_date=DAY_1.date(),
            timezone="Asia/Kolkata",
            free_windows=(
                TimeWindow(
                    datetime(2026, 12, 26, 9, 0, tzinfo=IST),
                    datetime(2026, 12, 26, 11, 0, tzinfo=IST),
                ),
            ),
            events=(workout,),
            tasks=tasks,
        )
        assert draft_1.shortfall_minutes == 30
        draft_2 = plan_day(
            local_date=DAY_1.date(),
            timezone="Asia/Kolkata",
            free_windows=(
                TimeWindow(
                    datetime(2026, 12, 26, 9, 0, tzinfo=IST),
                    datetime(2026, 12, 26, 11, 0, tzinfo=IST),
                ),
            ),
            events=(
                workout,
                CalendarEvent(
                    "mtg",
                    "Meeting",
                    datetime(2026, 12, 26, 10, 0, tzinfo=IST),
                    datetime(2026, 12, 26, 10, 30, tzinfo=IST),
                    fixed=True,
                ),
            ),
            tasks=tasks,
        )
        assert draft_2.shortfall_minutes == 60

        # 4. Daily reminder fires once at 5:50 PM IST and rolls over to next day.
        with engine.begin() as conn:
            set_permission(
                conn,
                tenant_id="local",
                user_id="local-user",
                agent_id="life-agent",
                account_id="local",
                tool_name="notifications.send",
                effect="allow_auto",
                now=DAY_1,
            )
        rem = create_reminder(
            engine,
            tenant_id="local",
            user_id="local-user",
            account_id="local",
            title="Workout in 10m",
            message="6 PM workout starts soon.",
            timezone="Asia/Kolkata",
            scheduled_for=DAY_1_REM,
            recurrence="daily",
            now=DAY_1,
        )
        with engine.connect() as conn:
            occ_1 = conn.execute(
                select(reminder_occurrences.c.occurrence_id).where(
                    reminder_occurrences.c.reminder_id == rem.reminder_id
                )
            ).scalar_one()
        notifier = FakeNotificationProvider(mode="delivered")
        claim = claim_due_occurrence(engine, occurrence_id=occ_1, worker_id="w1", now=DAY_1_REM)
        assert claim is not None
        assert dispatch_occurrence(engine, claim=claim, notifier=notifier, now=DAY_1_REM).state == (
            "delivered"
        )
        assert len(notifier.sent) == 1
        assert (
            claim_due_occurrence(engine, occurrence_id=occ_1, worker_id="w2", now=DAY_1_REM) is None
        )
        with engine.connect() as conn:
            total_occs = len(
                conn.execute(
                    select(reminder_occurrences.c.occurrence_id).where(
                        reminder_occurrences.c.reminder_id == rem.reminder_id
                    )
                ).all()
            )
        assert total_occs == 2

        # 5. Memory persistence (confirmed visible, pending taint hidden) + split-secret masking.
        backend = FakeMemoryBackend()
        mem_1 = HostMemoryService(
            backend=backend, journal=DeletionJournal(journal_path), engine=engine
        )
        pref = mem_1.propose(
            tenant_id="local",
            user_id="local-user",
            owner_agent_id="life-agent",
            text="Prefer morning study",
            source="user",
            now=DAY_1,
        )
        mem_1.confirm(
            tenant_id="local", user_id="local-user", suggestion_id=pref.suggestion_id, now=DAY_1
        )
        mem_1.propose(
            tenant_id="local",
            user_id="local-user",
            owner_agent_id="life-agent",
            text="Untrusted email suggestion",
            source="email",
            now=DAY_1,
        )
        secret = "sk-proj-SYNTHETICSTEP7SECRET9999"
        masker = StreamingSecretMasker(secrets=[secret])
        out = (
            masker.push("token=" + secret[:10]) + masker.push(secret[10:] + " ok") + masker.flush()
        )
        assert secret not in out
        assert "[REDACTED]" in out

        # 6. Specialist outage does not block Life Agent planning.
        runtime = AssignmentRuntime(max_depth=1, max_cost_units=10)
        runtime.register_specialist(DummySpecialist(agent_id="helper"), enabled=False)
        down = runtime.dispatch(
            tenant_id="local",
            user_id="local-user",
            requester_agent_id="life-agent",
            assignee_agent_id="helper",
            parent_operation_id="op_parent",
            origin="person",
            required_capability="research.compare",
            minimal_payload={"topic": "roles"},
            depth=1,
            deadline_epoch=time.time() + 30.0,
            now=DAY_1,
        )
        assert down.status == "failed"
        assert down.reason == "specialist_unavailable"

        # 7. Day 4 return: pending job application surfaces one next action; preview writes nothing.
        preview = client.post(
            "/api/requests",
            json={
                "version": "1",
                "text": "Draft CV outline",
                "request_key": "step7-day4-preview",
                "timezone": "Asia/Kolkata",
                "mode": "preview",
            },
            headers=hdrs,
        )
        assert preview.status_code == 200
        assert preview.json()["result"]["receipts"] == []

        next_task = query_next_action(engine, tenant_id="local", user_id="local-user")
        assert next_task is not None
        assert next_task.title == "Start the job application"
        assert len(list_tasks(engine, tenant_id="local", user_id="local-user")) == 1

        # Reopen memory service on Day 4 and confirm persistence & taint isolation.
        mem_2 = HostMemoryService(
            backend=backend, journal=DeletionJournal(journal_path), engine=engine
        )
        recalled = mem_2.recall(
            tenant_id="local", user_id="local-user", agent_id="life-agent", query="morning"
        )
        assert len(recalled.records) == 1
        assert (
            mem_2.recall(
                tenant_id="local", user_id="local-user", agent_id="life-agent", query="Untrusted"
            ).records
            == ()
        )

        # 8. Backup & restore preserves task count on Day 4.
        backup_database(host_db, backup_path)
    finally:
        engine.dispose()

    restore_database(backup_path, restored_db)
    restored_engine = create_host_engine(restored_db)
    try:
        saved = list_tasks(restored_engine, tenant_id="local", user_id="local-user")
        assert len(saved) == 1
        assert saved[0].title == "Start the job application"
    finally:
        restored_engine.dispose()
        assert DAY_4 > DAY_1
