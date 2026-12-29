"""Creation identity, operation replay, concurrency and legacy-data migration."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from typing import Any

import httpx2
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import IntegrityError

from agent_platform.adapters.models.scripted import ModelPlan
from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.errors import ReminderConflictError
from agent_platform.host.operations.service import record_receipt_conn, register_request_operation
from agent_platform.host.permissions.policy import seed_local_task_policy
from agent_platform.host.runtime import run_life_agent_request
from agent_platform.host.scheduler.reminders import (
    cancel_reminder,
    create_reminder,
    schedule_next_daily_occurrence,
    snooze_reminder,
)
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import operations, receipts, reminder_occurrences, reminders
from agent_platform.shared.contracts import (
    ActionReceipt,
    ClientInput,
    HostContext,
    ProposedAction,
    bind_host_request,
)

NOW = datetime(2026, 12, 28, 10, tzinfo=UTC)
WHEN = NOW + timedelta(hours=1)


@pytest.fixture
def engine(tmp_path):
    path = tmp_path / "host.db"
    upgrade_schema(path)
    db = create_host_engine(path)
    with db.begin() as conn:
        seed_local_task_policy(conn, tenant_id="local", user_id="a", now=NOW)
    yield db
    db.dispose()


def create(db, **overrides):
    values: dict[str, Any] = dict(
        tenant_id="local",
        user_id="a",
        account_id="local",
        title="Buy milk",
        message="Buy milk",
        timezone="UTC",
        scheduled_for=WHEN,
        now=NOW,
        channel="apprise",
    )
    values.update(overrides)
    return create_reminder(db, **values)


def count(db):
    with db.connect() as conn:
        return conn.scalar(sa.select(sa.func.count()).select_from(reminders))


def test_equivalent_requests_paused_and_cancelled_slots(engine):
    first = create(engine)
    assert (
        create(engine, title="  BUY   milk ", message=" BUY milk ").reminder_id == first.reminder_id
    )
    with engine.begin() as conn:
        conn.execute(
            sa.update(reminders)
            .where(reminders.c.reminder_id == first.reminder_id)
            .values(state="paused")
        )
    assert create(engine).state == "paused"
    cancel_reminder(engine, tenant_id="local", user_id="a", reminder_id=first.reminder_id, now=NOW)
    replacement = create(engine)
    assert replacement.reminder_id != first.reminder_id
    assert count(engine) == 2


@pytest.mark.parametrize(
    "different",
    [
        {"message": "Use the shared grocery budget"},
        {"channel": "other"},
        {"timezone": "Europe/London"},
        {"quiet_start": "22:00", "quiet_end": "07:00"},
        {"expires_at": WHEN + timedelta(hours=1)},
    ],
)
def test_setting_conflicts_are_explicit_without_partial_writes(engine, different):
    create(engine)
    with pytest.raises(ReminderConflictError, match="different settings"):
        create(engine, **different)
    assert count(engine) == 1


def test_different_owners_agents_kinds_and_times_stay_independent(engine):
    ids = {
        create(engine, **changes).reminder_id
        for changes in (
            {},
            {"user_id": "b"},
            {"agent_id": "other"},
            {"account_id": "other"},
            {"kind": "checkin"},
            {"scheduled_for": WHEN + timedelta(days=1)},
        )
    }
    assert len(ids) == 6


def test_source_operation_is_unique_and_does_not_revive_cancelled_records(engine):
    first = create(engine, source_operation_id="op_one")
    cancel_reminder(engine, tenant_id="local", user_id="a", reminder_id=first.reminder_id, now=NOW)
    assert create(engine, source_operation_id="op_one").state == "cancelled"
    with pytest.raises(ReminderConflictError, match="operation"):
        create(engine, source_operation_id="op_one", title="Another task")
    with engine.connect() as conn:
        raw = dict(conn.execute(sa.select(reminders)).one()._mapping)
    raw.update(
        reminder_id="rem_other", state="active", normalized_title="another", schedule_key="other"
    )
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(sa.insert(reminders).values(**raw))
    assert count(engine) == 1


def test_daily_requires_whole_minutes(engine):
    with pytest.raises(ValueError, match="whole-minute"):
        create(engine, recurrence="daily", scheduled_for=WHEN + timedelta(seconds=1))
    assert count(engine) == 0


def test_concurrent_creation_and_database_constraint(engine):
    barrier = Barrier(4)

    def submit(_):
        barrier.wait(timeout=3)
        return create(engine).reminder_id

    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = list(pool.map(submit, range(4)))
    assert len(set(ids)) == 1
    assert count(engine) == 1
    with engine.connect() as conn:
        original = dict(conn.execute(sa.select(reminders)).one()._mapping)
    original["reminder_id"] = "rem_bypass"
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(sa.insert(reminders).values(**original))


def test_daily_identity_survives_rollover_and_snooze(engine):
    first = create(engine, recurrence="daily")
    with engine.begin() as conn:
        conn.execute(
            sa.update(reminder_occurrences)
            .where(
                reminder_occurrences.c.reminder_id == first.reminder_id,
            )
            .values(state="accepted")
        )
    schedule_next_daily_occurrence(engine, reminder_id=first.reminder_id, after_utc=WHEN, now=WHEN)
    tomorrow = WHEN + timedelta(days=1)
    assert (
        create(engine, recurrence="daily", scheduled_for=tomorrow).reminder_id == first.reminder_id
    )
    snoozed = snooze_reminder(
        engine,
        tenant_id="local",
        user_id="a",
        reminder_id=first.reminder_id,
        new_time=tomorrow + timedelta(hours=1),
        now=WHEN,
    )
    assert snoozed.local_time == first.local_time
    assert (
        create(engine, recurrence="daily", scheduled_for=tomorrow).reminder_id == first.reminder_id
    )


def test_snooze_conflict_rolls_back_and_failed_send_is_not_recreated(engine):
    first = create(engine)
    later = WHEN + timedelta(hours=1)
    create(engine, scheduled_for=later)
    with pytest.raises(ReminderConflictError):
        snooze_reminder(
            engine,
            tenant_id="local",
            user_id="a",
            reminder_id=first.reminder_id,
            new_time=later,
            now=NOW,
        )
    with engine.begin() as conn:
        assert (
            conn.execute(
                sa.select(reminders.c.revision).where(
                    reminders.c.reminder_id == first.reminder_id,
                )
            ).scalar_one()
            == 1
        )
        conn.execute(
            sa.update(reminder_occurrences)
            .where(
                reminder_occurrences.c.reminder_id == first.reminder_id,
            )
            .values(state="unknown")
        )
    assert create(engine).reminder_id == first.reminder_id
    assert count(engine) == 2


def request(key):
    return bind_host_request(
        ClientInput(text="Remind me to buy milk", request_key=key, timezone="UTC", mode="execute"),
        HostContext(
            tenant_id="local",
            user_id="a",
            actor_id="a",
            account_id="local",
            agent_id="life-agent",
            source="web",
            session_id="s",
        ),
        request_id="req_" + key,
    )


class ReminderModel:
    def plan(self, request, *, memory_notes):
        return ModelPlan(
            reply="I saved a new reminder.",
            proposal=ProposedAction.from_args(
                operation_id="op_hint",
                revision=1,
                tool_name="reminders.create",
                provider="local",
                account_id="local",
                sources=("user",),
                args={
                    "title": "Buy milk",
                    "timezone": "UTC",
                    "scheduled_for": WHEN.isoformat(),
                    "recurrence": "once",
                },
            ),
        )


def test_chat_distinct_operations_share_one_reminder_and_truthful_receipt(engine, tmp_path):
    outcomes = [
        run_life_agent_request(
            engine=engine,
            checkpoints_path=tmp_path / "checkpoints.db",
            request=request(key),
            model=ReminderModel(),
            clock=lambda: NOW,
        )
        for key in ("one", "two")
    ]
    assert count(engine) == 1
    first, duplicate = [result.result.receipts[0] for result in outcomes]
    assert first.reason == "reminder_created"
    assert duplicate.reason == "reminder_already_exists"
    assert duplicate.target == first.target
    assert "Already scheduled" in outcomes[1].result.reply
    with engine.connect() as conn:
        assert conn.scalar(sa.select(reminders.c.source_operation_id)) == first.operation_id


def test_api_retry_new_key_conflict_and_chat_share_executor(engine, tmp_path):
    sessions = SessionStore(
        access_tokens={"synthetic": AuthenticatedPrincipal("local", "a", "a", "local", "s")}
    )
    app = create_app(
        engine=engine,
        checkpoints_path=tmp_path / "checkpoints.db",
        sessions=sessions,
        clock=lambda: NOW,
    )

    async def exercise():
        async def pulse():
            while True:
                await asyncio.sleep(0.01)

        heartbeat = asyncio.create_task(pulse())
        try:
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app), base_url="http://testserver"
            ) as client:
                headers = {"Authorization": "Bearer synthetic"}
                payload = {
                    "title": "Buy milk",
                    "scheduled_for": WHEN.isoformat(),
                    "timezone": "UTC",
                    "request_key": "ui-one",
                }
                assert (await client.post("/api/reminders", json=payload)).status_code == 401
                assert (
                    await client.post(
                        "/api/reminders", headers=headers, json={**payload, "user_id": "b"}
                    )
                ).status_code == 400
                assert (
                    await client.post(
                        "/api/reminders",
                        headers=headers,
                        json={key: value for key, value in payload.items() if key != "request_key"},
                    )
                ).status_code == 400
                simultaneous = await asyncio.gather(
                    *[
                        client.post("/api/reminders", headers=headers, json=payload)
                        for _ in range(4)
                    ]
                )
                assert all(response.status_code == 200 for response in simultaneous)
                assert len({response.json()["reminder_id"] for response in simultaneous}) == 1
                first = simultaneous[0]
                retry = await client.post("/api/reminders", headers=headers, json=payload)
                assert retry.json()["replayed"]
                duplicate = await client.post(
                    "/api/reminders", headers=headers, json={**payload, "request_key": "ui-two"}
                )
                assert duplicate.json()["duplicate"]
                assert duplicate.json()["reminder_id"] == first.json()["reminder_id"]
                conflict = await client.post(
                    "/api/reminders", headers=headers, json={**payload, "title": "Changed title"}
                )
                assert conflict.status_code == 409
        finally:
            heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)

    asyncio.run(asyncio.wait_for(exercise(), timeout=10))
    assert count(engine) == 1
    result = run_life_agent_request(
        engine=engine,
        checkpoints_path=tmp_path / "checkpoints.db",
        request=request("chat-one"),
        model=ReminderModel(),
        clock=lambda: NOW,
    )
    assert result.result.receipts[0].reason == "reminder_already_exists"
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(operations)) == 3
        assert conn.scalar(sa.select(sa.func.count()).select_from(receipts)) == 3


def legacy(tmp_path):
    path = tmp_path / "host.db"
    cfg = Config()
    cfg.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[2] / "host/storage/alembic")
    )
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{path}")
    command.upgrade(cfg, "0008_user_skills")
    return path


def legacy_copy(db, rid, *, message="Buy milk", state="scheduled", seconds=0):
    meta = sa.MetaData()
    rem = sa.Table("reminders", meta, autoload_with=db)
    occ = sa.Table("reminder_occurrences", meta, autoload_with=db)
    with db.begin() as conn:
        conn.execute(
            rem.insert().values(
                reminder_id=rid,
                tenant_id="local",
                user_id="a",
                account_id="local",
                agent_id="life-agent",
                title="Buy milk",
                message=message,
                timezone="UTC",
                scheduled_for=WHEN.isoformat(),
                local_time="11:00",
                recurrence="once",
                revision=1,
                state="active",
                kind="reminder",
                channel="apprise",
                trigger_sync_pending=1,
                created_at=(NOW + timedelta(seconds=seconds)).isoformat(),
                updated_at=NOW.isoformat(),
            )
        )
        conn.execute(
            occ.insert().values(
                occurrence_id="occ_" + rid,
                reminder_id=rid,
                tenant_id="local",
                user_id="a",
                schedule_revision=1,
                intended_for=WHEN.isoformat(),
                occurrence_key=rid + ":once",
                skipped=0,
                state=state,
                claim_generation=0,
                updated_at=NOW.isoformat(),
            )
        )


@pytest.mark.parametrize("attempted", [False, True])
def test_migration_archives_exact_copies_and_preserves_delivery_history(tmp_path, attempted):
    path = legacy(tmp_path)
    db = create_host_engine(path)
    legacy_copy(db, "old")
    legacy_copy(db, "copy", state="accepted" if attempted else "scheduled", seconds=17)
    req = request("legacy-copy")
    proposal = ReminderModel().plan(req, memory_notes=()).proposal
    assert proposal is not None
    registered = register_request_operation(db, req, proposal, now=NOW)
    with db.begin() as conn:
        conn.execute(
            sa.update(operations)
            .where(
                operations.c.operation_id == registered.operation.operation_id,
            )
            .values(state="verified")
        )
        record_receipt_conn(
            conn,
            tenant_id="local",
            user_id="a",
            now=NOW,
            receipt=ActionReceipt(
                operation_id=registered.operation.operation_id,
                state="verified",
                reason="reminder_created",
                next_step="none",
                evidence_type="read_back",
                target="copy",
                resource_version="1",
                message="Synthetic legacy receipt",
            ),
        )
    db.dispose()
    upgrade_schema(path)
    db = create_host_engine(path)
    try:
        with db.connect() as conn:
            rows = {
                row["reminder_id"]: row for row in conn.execute(sa.select(reminders)).mappings()
            }
            keeper, extra = ("copy", "old") if attempted else ("old", "copy")
            assert rows[keeper]["state"] == "active"
            assert rows[extra]["state"] == "cancelled"
            assert rows[extra]["duplicate_of"] == keeper
            assert rows["copy"]["source_operation_id"] == registered.operation.operation_id
            assert conn.scalar(sa.select(sa.func.count()).select_from(receipts)) == 1
            assert conn.scalar(sa.select(sa.func.count()).select_from(reminder_occurrences)) == 2
            if attempted:
                assert (
                    conn.execute(
                        sa.select(reminder_occurrences.c.state).where(
                            reminder_occurrences.c.reminder_id == "copy",
                        )
                    ).scalar_one()
                    == "accepted"
                )
        assert create(db).reminder_id == keeper
    finally:
        db.dispose()


def test_migration_conflicts_leave_original_schema_and_records_intact(tmp_path):
    path = legacy(tmp_path)
    db = create_host_engine(path)
    legacy_copy(db, "old")
    legacy_copy(db, "copy", message="Use another budget", seconds=17)
    db.dispose()
    with pytest.raises(RuntimeError, match="conflicting settings"):
        upgrade_schema(path)
    db = create_host_engine(path)
    try:
        assert "schedule_key" not in {c["name"] for c in sa.inspect(db).get_columns("reminders")}
        with db.connect() as conn:
            assert (
                conn.execute(
                    sa.text("SELECT COUNT(*) FROM reminders WHERE state='active'")
                ).scalar_one()
                == 2
            )
            assert (
                conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one()
                == "0008_user_skills"
            )
    finally:
        db.dispose()


def test_migration_refuses_a_running_notification_worker(tmp_path):
    fcntl = pytest.importorskip("fcntl")
    path = legacy(tmp_path)
    with (tmp_path / "scheduler.lock").open("w+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RuntimeError, match="Stop the notification server"):
            upgrade_schema(path)
    upgrade_schema(path)
