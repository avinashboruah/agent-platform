"""Integration tests for Step 3 reminders, worker leases, quiet hours, and APScheduler."""

from __future__ import annotations

import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from apscheduler.schedulers.base import STATE_PAUSED
from sqlalchemy import Engine, select

from agent_platform.adapters.notifications.fake import FakeNotificationProvider
from agent_platform.host.errors import NotFoundError
from agent_platform.host.permissions.policy import revoke_permission, set_permission
from agent_platform.host.scheduler.reminders import (
    cancel_reminder,
    create_reminder,
    schedule_next_daily_occurrence,
    set_coaching_paused,
    skip_occurrence,
    snooze_reminder,
)
from agent_platform.host.scheduler.triggers import (
    open_paused_scheduler,
    rebuild_triggers_from_host,
)
from agent_platform.host.scheduler.worker import (
    claim_due_occurrence,
    dispatch_occurrence,
    is_in_quiet_hours,
    reconcile_missed_occurrences,
)
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import (
    memory_records,
    memory_suggestions,
    reminder_occurrences,
    reminders,
)

IST = ZoneInfo("Asia/Kolkata")
BASE_TIME = datetime(2026, 12, 26, 17, 0, tzinfo=IST)
REMINDER_TIME = datetime(2026, 12, 26, 17, 50, tzinfo=IST)


def _setup_engine(tmp_path: Path, *, allow_notify: bool = True) -> Engine:
    db_path = tmp_path / "host.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    if allow_notify:
        with engine.begin() as conn:
            set_permission(
                conn,
                tenant_id="local",
                user_id="user-a",
                agent_id="life-agent",
                account_id="local",
                tool_name="notifications.send",
                effect="allow_auto",
                now=BASE_TIME,
            )
    return engine


def _first_occurrence_id(engine: Engine, reminder_id: str, *, revision: int = 1) -> str:
    with engine.connect() as conn:
        return conn.execute(
            select(reminder_occurrences.c.occurrence_id).where(
                reminder_occurrences.c.reminder_id == reminder_id,
                reminder_occurrences.c.schedule_revision == revision,
            )
        ).scalar_one()


def test_workout_reminder_survives_restart_and_never_duplicates(tmp_path: Path) -> None:
    """5:50 PM IST reminder delivers once after DB reopen; replay and cancel send zero."""
    db_path = tmp_path / "host.db"
    upgrade_schema(db_path)
    engine_1 = create_host_engine(db_path)
    try:
        with engine_1.begin() as conn:
            set_permission(
                conn,
                tenant_id="local",
                user_id="user-a",
                agent_id="life-agent",
                account_id="local",
                tool_name="notifications.send",
                effect="allow_auto",
                now=BASE_TIME,
            )
        rem = create_reminder(
            engine_1,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Workout in 10 minutes",
            message="6 PM workout starts soon.",
            timezone="Asia/Kolkata",
            scheduled_for=REMINDER_TIME,
            now=BASE_TIME,
        )
        occ_id = _first_occurrence_id(engine_1, rem.reminder_id)
    finally:
        engine_1.dispose()

    # Reopen simulating chat closed / worker running.
    engine_2 = create_host_engine(db_path)
    notifier = FakeNotificationProvider(mode="delivered")
    try:
        claim = claim_due_occurrence(
            engine_2, occurrence_id=occ_id, worker_id="w1", now=REMINDER_TIME
        )
        assert claim is not None
        res = dispatch_occurrence(engine_2, claim=claim, notifier=notifier, now=REMINDER_TIME)
        assert res.state == "delivered"
        assert len(notifier.sent) == 1

        # Replaying claim must return None and send nothing more.
        assert (
            claim_due_occurrence(engine_2, occurrence_id=occ_id, worker_id="w2", now=REMINDER_TIME)
            is None
        )
        assert len(notifier.sent) == 1

        # Cancelled reminder delivers zero.
        rem_2 = create_reminder(
            engine_2,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Cancelled reminder",
            message="Should not fire.",
            timezone="Asia/Kolkata",
            scheduled_for=REMINDER_TIME,
            now=BASE_TIME,
        )
        occ_2 = _first_occurrence_id(engine_2, rem_2.reminder_id)
        cancel_reminder(
            engine_2,
            tenant_id="local",
            user_id="user-a",
            reminder_id=rem_2.reminder_id,
            now=BASE_TIME + timedelta(minutes=10),
        )
        assert (
            claim_due_occurrence(engine_2, occurrence_id=occ_2, worker_id="w1", now=REMINDER_TIME)
            is None
        )
        assert len(notifier.sent) == 1
    finally:
        engine_2.dispose()


def test_quiet_hours_expiry_revoke_and_timeout_unknown(tmp_path: Path) -> None:
    """Overnight quiet hours, expiry, revoked policy, and ambiguous timeouts fail safely."""
    assert is_in_quiet_hours(datetime(2026, 12, 26, 23, 30, tzinfo=IST), "22:00", "07:00") is True
    assert is_in_quiet_hours(datetime(2026, 12, 26, 12, 0, tzinfo=IST), "22:00", "07:00") is False

    engine = _setup_engine(tmp_path)
    notifier = FakeNotificationProvider(mode="delivered")
    try:
        # Quiet hours block.
        r_quiet = create_reminder(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Quiet test",
            message="Shh",
            timezone="Asia/Kolkata",
            scheduled_for=REMINDER_TIME,
            quiet_start="17:00",
            quiet_end="19:00",
            now=BASE_TIME,
        )
        c_quiet = claim_due_occurrence(
            engine,
            occurrence_id=_first_occurrence_id(engine, r_quiet.reminder_id),
            worker_id="w1",
            now=REMINDER_TIME,
        )
        assert c_quiet is not None
        assert dispatch_occurrence(
            engine, claim=c_quiet, notifier=notifier, now=REMINDER_TIME
        ).reason == ("quiet_hours")

        # Timeout leaves `unknown` and cannot be reclaimed blindly.
        r_timeout = create_reminder(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Timeout test",
            message="Hello",
            timezone="Asia/Kolkata",
            scheduled_for=REMINDER_TIME,
            now=BASE_TIME,
        )
        occ_timeout = _first_occurrence_id(engine, r_timeout.reminder_id)
        c_timeout = claim_due_occurrence(
            engine, occurrence_id=occ_timeout, worker_id="w1", now=REMINDER_TIME
        )
        assert c_timeout is not None
        timeout_notifier = FakeNotificationProvider(mode="unknown")
        res = dispatch_occurrence(
            engine, claim=c_timeout, notifier=timeout_notifier, now=REMINDER_TIME
        )
        assert res.state == "unknown"
        assert (
            claim_due_occurrence(
                engine,
                occurrence_id=occ_timeout,
                worker_id="w2",
                now=REMINDER_TIME + timedelta(hours=1),
            )
            is None
        )

        # Revoked permission blocks immediately before dispatch.
        r_rev = create_reminder(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Revoked test",
            message="Nope",
            timezone="Asia/Kolkata",
            scheduled_for=REMINDER_TIME,
            now=BASE_TIME,
        )
        c_rev = claim_due_occurrence(
            engine,
            occurrence_id=_first_occurrence_id(engine, r_rev.reminder_id),
            worker_id="w1",
            now=REMINDER_TIME,
        )
        assert c_rev is not None
        with engine.begin() as conn:
            revoke_permission(
                conn,
                tenant_id="local",
                user_id="user-a",
                agent_id="life-agent",
                account_id="local",
                tool_name="notifications.send",
                now=REMINDER_TIME,
            )
        assert (
            dispatch_occurrence(engine, claim=c_rev, notifier=notifier, now=REMINDER_TIME).reason
            == "permission_denied"
        )
        assert len(notifier.sent) == 0
    finally:
        engine.dispose()


def test_snooze_skip_coaching_pause_and_isolation(tmp_path: Path) -> None:
    """Coaching pause blocks check-ins only; snooze bumps rev; skip blocks one occurrence."""
    engine = _setup_engine(tmp_path)
    notifier = FakeNotificationProvider(mode="accepted")
    try:
        set_coaching_paused(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            paused=True,
            now=BASE_TIME,
        )
        checkin = create_reminder(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Switching check-in",
            message="Still working on project?",
            kind="checkin",
            timezone="Asia/Kolkata",
            scheduled_for=REMINDER_TIME,
            now=BASE_TIME,
        )
        workout = create_reminder(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Workout",
            message="6 PM workout.",
            kind="reminder",
            timezone="Asia/Kolkata",
            scheduled_for=REMINDER_TIME,
            now=BASE_TIME,
        )
        c1 = claim_due_occurrence(
            engine,
            occurrence_id=_first_occurrence_id(engine, checkin.reminder_id),
            worker_id="w1",
            now=REMINDER_TIME,
        )
        c2 = claim_due_occurrence(
            engine,
            occurrence_id=_first_occurrence_id(engine, workout.reminder_id),
            worker_id="w1",
            now=REMINDER_TIME,
        )
        assert c1 is not None and c2 is not None
        assert (
            dispatch_occurrence(engine, claim=c1, notifier=notifier, now=REMINDER_TIME).reason
            == "coaching_paused"
        )
        assert (
            dispatch_occurrence(engine, claim=c2, notifier=notifier, now=REMINDER_TIME).state
            == "accepted"
        )

        # Snooze bumps revision and leaves old occurrence blocked as stale_revision.
        r_snooze = create_reminder(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Snooze me",
            message="Ping",
            timezone="Asia/Kolkata",
            scheduled_for=REMINDER_TIME,
            now=BASE_TIME,
        )
        old_occ = _first_occurrence_id(engine, r_snooze.reminder_id, revision=1)
        snoozed = snooze_reminder(
            engine,
            tenant_id="local",
            user_id="user-a",
            reminder_id=r_snooze.reminder_id,
            new_time=REMINDER_TIME + timedelta(minutes=10),
            now=BASE_TIME,
        )
        assert snoozed.revision == 2
        # Old scheduled occurrence is blocked on snooze (never reported as missed).
        assert (
            claim_due_occurrence(engine, occurrence_id=old_occ, worker_id="w1", now=REMINDER_TIME)
            is None
        )
        # Cancelled reminder cannot be snoozed back to active.
        cancel_reminder(
            engine,
            tenant_id="local",
            user_id="user-a",
            reminder_id=workout.reminder_id,
            now=BASE_TIME,
        )
        with pytest.raises(ValueError, match="cancelled"):
            snooze_reminder(
                engine,
                tenant_id="local",
                user_id="user-a",
                reminder_id=workout.reminder_id,
                new_time=REMINDER_TIME + timedelta(minutes=20),
                now=BASE_TIME,
            )

        # Skip single occurrence prevents claim.
        new_occ = _first_occurrence_id(engine, r_snooze.reminder_id, revision=2)
        skip_occurrence(
            engine,
            tenant_id="local",
            user_id="user-a",
            occurrence_id=new_occ,
            now=BASE_TIME,
        )
        assert (
            claim_due_occurrence(
                engine,
                occurrence_id=new_occ,
                worker_id="w1",
                now=REMINDER_TIME + timedelta(minutes=10),
            )
            is None
        )

        # Cross-user isolation.
        with pytest.raises(NotFoundError):
            cancel_reminder(
                engine,
                tenant_id="local",
                user_id="user-b",
                reminder_id=workout.reminder_id,
                now=BASE_TIME,
            )
    finally:
        engine.dispose()


def test_lease_reclaim_before_dispatch_and_missed_summary(tmp_path: Path) -> None:
    """Expired pre-dispatch lease is reclaimed; overdue reminders collapse into one summary."""
    engine = _setup_engine(tmp_path)
    notifier = FakeNotificationProvider(mode="delivered")
    try:
        r1 = create_reminder(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Reclaim test",
            message="Ping",
            timezone="Asia/Kolkata",
            scheduled_for=REMINDER_TIME,
            now=BASE_TIME,
        )
        occ_1 = _first_occurrence_id(engine, r1.reminder_id)
        stale_worker = claim_due_occurrence(
            engine,
            occurrence_id=occ_1,
            worker_id="dead-worker",
            now=REMINDER_TIME,
            lease_duration=timedelta(seconds=30),
        )
        assert stale_worker is not None and stale_worker.claim_generation == 1

        # Reclaim after lease expires (still before dispatch).
        live_worker = claim_due_occurrence(
            engine,
            occurrence_id=occ_1,
            worker_id="live-worker",
            now=REMINDER_TIME + timedelta(seconds=31),
        )
        assert live_worker is not None and live_worker.claim_generation == 2
        assert (
            dispatch_occurrence(
                engine,
                claim=stale_worker,
                notifier=notifier,
                now=REMINDER_TIME + timedelta(seconds=31),
            ).reason
            == "stale_lease"
        )
        assert (
            dispatch_occurrence(
                engine,
                claim=live_worker,
                notifier=notifier,
                now=REMINDER_TIME + timedelta(seconds=31),
            ).state
            == "delivered"
        )

        # Downtime summary.
        create_reminder(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Missed A",
            message="A",
            timezone="Asia/Kolkata",
            scheduled_for=REMINDER_TIME,
            now=BASE_TIME,
        )
        create_reminder(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Missed B",
            message="B",
            timezone="Asia/Kolkata",
            scheduled_for=REMINDER_TIME + timedelta(minutes=5),
            now=BASE_TIME,
        )
        summary = reconcile_missed_occurrences(
            engine,
            tenant_id="local",
            user_id="user-a",
            now=REMINDER_TIME + timedelta(hours=2),
        )
        assert summary.count == 2
        assert summary.titles == ("Missed A", "Missed B")
    finally:
        engine.dispose()


def test_apscheduler_starts_paused_with_0600_separate_db_and_rebuilds(tmp_path: Path) -> None:
    """APScheduler uses separate 0600 scheduler.db, starts paused, and drops cancelled jobs."""
    engine = _setup_engine(tmp_path)
    scheduler_db = tmp_path / "scheduler.db"

    with pytest.raises(ValueError, match="dedicated scheduler.db"):
        open_paused_scheduler(tmp_path / "host.db")

    future = datetime.now(UTC) + timedelta(hours=2)
    active = create_reminder(
        engine,
        tenant_id="local",
        user_id="user-a",
        account_id="local",
        title="Active reminder",
        message="Soon",
        timezone="Asia/Kolkata",
        scheduled_for=future,
        now=datetime.now(UTC),
    )
    cancelled = create_reminder(
        engine,
        tenant_id="local",
        user_id="user-a",
        account_id="local",
        title="Cancelled reminder",
        message="Gone",
        timezone="Asia/Kolkata",
        scheduled_for=future,
        now=datetime.now(UTC),
    )
    cancel_reminder(
        engine,
        tenant_id="local",
        user_id="user-a",
        reminder_id=cancelled.reminder_id,
        now=datetime.now(UTC),
    )

    scheduler = open_paused_scheduler(scheduler_db)
    try:
        assert scheduler.state == STATE_PAUSED
        assert stat.S_IMODE(scheduler_db.stat().st_mode) == 0o600
        synced = rebuild_triggers_from_host(engine, scheduler, tenant_id="local", user_id="user-a")
        assert synced == 2
        job_ids = {j.id for j in scheduler.get_jobs()}
        assert job_ids == {f"rem:{active.reminder_id}"}
        scheduler.resume()
    finally:
        scheduler.shutdown(wait=False)
        engine.dispose()


def test_alembic_upgrade_from_0002_to_0003(tmp_path: Path) -> None:
    """Upgrading from 0002 to head creates reminder and hardening tables cleanly."""
    db_path = tmp_path / "host.db"
    alembic_dir = Path(__file__).resolve().parents[2] / "host" / "storage" / "alembic"
    cfg = Config()
    cfg.set_main_option("script_location", str(alembic_dir))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(cfg, "0002_step2_records")
    command.upgrade(cfg, "head")

    engine = create_host_engine(db_path)
    try:
        with engine.connect() as conn:
            assert (
                conn.execute(
                    select(reminder_occurrences).where(
                        reminder_occurrences.c.occurrence_id == "none"
                    )
                ).all()
                == []
            )
            assert conn.execute(select(reminders.c.agent_id)).all() == []
            assert conn.execute(select(memory_records.c.record_id)).all() == []
            assert conn.execute(select(memory_suggestions.c.suggestion_id)).all() == []
    finally:
        engine.dispose()


def test_alembic_upgrade_from_0003_to_0004(tmp_path: Path) -> None:
    """Upgrading from 0003 to head backfills reminders.agent_id and adds memory tables."""
    db_path = tmp_path / "host.db"
    alembic_dir = Path(__file__).resolve().parents[2] / "host" / "storage" / "alembic"
    cfg = Config()
    cfg.set_main_option("script_location", str(alembic_dir))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(cfg, "0003_step3_reminders")
    command.upgrade(cfg, "head")

    engine = create_host_engine(db_path)
    try:
        with engine.connect() as conn:
            assert conn.execute(select(reminders.c.agent_id)).all() == []
            assert conn.execute(select(memory_records.c.record_id)).all() == []
            assert conn.execute(select(memory_suggestions.c.suggestion_id)).all() == []
    finally:
        engine.dispose()


def test_daily_recurrence_rollover_and_agent_id_policy(tmp_path: Path) -> None:
    """Daily reminder rolls over to next day at local_time; policy checks reminder.agent_id."""
    engine = _setup_engine(tmp_path, allow_notify=True)
    notifier = FakeNotificationProvider(mode="delivered")
    try:
        rem = create_reminder(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Daily workout",
            message="Time to move.",
            timezone="Asia/Kolkata",
            scheduled_for=REMINDER_TIME,
            recurrence="daily",
            now=BASE_TIME,
        )
        occ_1 = _first_occurrence_id(engine, rem.reminder_id)
        claim = claim_due_occurrence(engine, occurrence_id=occ_1, worker_id="w1", now=REMINDER_TIME)
        assert claim is not None
        res = dispatch_occurrence(engine, claim=claim, notifier=notifier, now=REMINDER_TIME)
        assert res.state == "delivered"

        with engine.connect() as conn:
            rows = conn.execute(
                select(
                    reminder_occurrences.c.occurrence_id,
                    reminder_occurrences.c.intended_for,
                    reminder_occurrences.c.state,
                )
                .where(reminder_occurrences.c.reminder_id == rem.reminder_id)
                .order_by(reminder_occurrences.c.intended_for.asc())
            ).all()
        assert len(rows) == 2
        next_occ_id, next_intended_iso, next_state = rows[1]
        assert next_state == "scheduled"
        next_local = datetime.fromisoformat(next_intended_iso).astimezone(IST)
        assert next_local.date() == (REMINDER_TIME + timedelta(days=1)).date()
        assert next_local.strftime("%H:%M") == "17:50"

        # Idempotent: calling rollover again returns the same occurrence without duplicating.
        assert (
            schedule_next_daily_occurrence(
                engine,
                reminder_id=rem.reminder_id,
                after_utc=REMINDER_TIME.astimezone(UTC),
                now=REMINDER_TIME,
            )
            == next_occ_id
        )

        # Reminder owned by a different agent checks that agent's own policy (default deny).
        other_rem = create_reminder(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            agent_id="other-agent",
            title="Other agent ping",
            message="Should be denied.",
            timezone="Asia/Kolkata",
            scheduled_for=REMINDER_TIME,
            now=BASE_TIME,
        )
        other_occ = _first_occurrence_id(engine, other_rem.reminder_id)
        other_claim = claim_due_occurrence(
            engine, occurrence_id=other_occ, worker_id="w1", now=REMINDER_TIME
        )
        assert other_claim is not None
        denied = dispatch_occurrence(
            engine, claim=other_claim, notifier=notifier, now=REMINDER_TIME
        )
        assert denied.state == "blocked"
        assert denied.reason == "permission_denied"
    finally:
        engine.dispose()
