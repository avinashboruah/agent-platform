"""Server lifecycle and durable reminder delivery; no real destinations or services."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
from sqlalchemy import select, update

from agent_platform.adapters.models.scripted import ModelPlan
from agent_platform.adapters.notifications.fake import FakeNotificationProvider
from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.permissions.policy import (
    revoke_permission,
    seed_local_task_policy,
    seed_notification_policy,
)
from agent_platform.host.scheduler.reminders import cancel_reminder, create_reminder
from agent_platform.host.scheduler.service import NotificationOwner, ReminderDeliveryService
from agent_platform.host.scheduler.worker import claim_due_occurrence
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import permissions, reminder_occurrences, reminders
from agent_platform.shared.contracts import ProposedAction

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
OWNER = NotificationOwner("local", "user-a")


def run_async(work):
    """Keep sandbox selectors moving when thread-to-loop wakeups are restricted."""

    async def bounded():
        async def heartbeat():
            while True:
                await asyncio.sleep(0.01)

        pulse = asyncio.create_task(heartbeat())
        try:
            return await asyncio.wait_for(work, timeout=10)
        finally:
            pulse.cancel()
            await asyncio.gather(pulse, return_exceptions=True)

    return asyncio.run(bounded())


@pytest.fixture
def engine(tmp_path):
    path = tmp_path / "host.db"
    upgrade_schema(path)
    db = create_host_engine(path)
    with db.begin() as conn:
        seed_local_task_policy(conn, tenant_id="local", user_id="user-a", now=NOW)
        seed_notification_policy(
            conn,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            now=NOW,
        )
    yield db
    db.dispose()


def make_reminder(engine, *, when=NOW, **kwargs):
    args: dict[str, Any] = dict(
        tenant_id="local",
        user_id="user-a",
        account_id="local",
        title="Exercise",
        message="Time to exercise",
        timezone="UTC",
        scheduled_for=when,
        now=NOW,
        channel="apprise",
    )
    args.update(kwargs)
    return create_reminder(engine, **args)


def occurrence(engine, reminder_id):
    with engine.connect() as conn:
        return (
            conn.execute(
                select(reminder_occurrences)
                .where(
                    reminder_occurrences.c.reminder_id == reminder_id,
                )
                .order_by(reminder_occurrences.c.intended_for.desc())
            )
            .first()
            ._mapping
        )


def service(engine, tmp_path, notifier, *, clock=lambda: NOW, **kwargs):
    return ReminderDeliveryService(
        engine=engine,
        scheduler_path=tmp_path / "scheduler.db",
        owner=OWNER,
        notifier=notifier,
        clock=clock,
        **kwargs,
    )


def test_real_scheduler_wakes_and_restart_does_not_resend(engine, tmp_path):
    """A persisted wake invokes the injected sender, not just a no-op callback."""
    import threading

    done = threading.Event()

    class Sender(FakeNotificationProvider):
        def send(self, request):
            result = super().send(request)
            done.set()
            return result

    sender = Sender(mode="accepted", deduplicate=False)
    worker = service(
        engine, tmp_path, sender, clock=lambda: datetime.now(UTC), interval_seconds=0.1
    )
    worker.start()
    try:
        rem = make_reminder(engine, when=datetime.now(UTC) + timedelta(milliseconds=150))
        assert done.wait(4), "Running scheduler did not invoke delivery"
    finally:
        worker.stop()
    assert occurrence(engine, rem.reminder_id)["state"] == "accepted"
    assert len(sender.sent) == 1
    restarted = service(engine, tmp_path, sender, clock=lambda: datetime.now(UTC))
    restarted.start()
    try:
        restarted.tick()
        assert len(sender.sent) == 1
        assert restarted.scheduler is not None
        assert all("Exercise" not in repr(job.args) for job in restarted.scheduler.get_jobs())
    finally:
        restarted.stop()


def test_recovery_claims_missed_unknown_and_owner_isolation(engine, tmp_path):
    sender = FakeNotificationProvider(mode="accepted", deduplicate=False)
    reclaimed = make_reminder(engine, title="Recovered exercise")
    old = claim_due_occurrence(
        engine,
        occurrence_id=occurrence(engine, reclaimed.reminder_id)["occurrence_id"],
        worker_id="dead",
        now=NOW,
        lease_duration=timedelta(seconds=1),
    )
    assert old is not None
    interrupted = make_reminder(engine, title="Interrupted exercise")
    with engine.begin() as conn:
        conn.execute(
            update(reminder_occurrences)
            .where(
                reminder_occurrences.c.reminder_id == interrupted.reminder_id,
            )
            .values(state="dispatching", lease_expires_at=NOW.isoformat())
        )
    missed = make_reminder(engine, when=NOW - timedelta(hours=1))
    other = make_reminder(engine, user_id="user-b")
    test_only = make_reminder(engine, channel="fake")
    worker = service(engine, tmp_path, sender, clock=lambda: NOW + timedelta(seconds=2))
    worker.tick()
    worker.tick()
    assert len(sender.sent) == 1
    assert occurrence(engine, reclaimed.reminder_id)["state"] == "accepted"
    assert occurrence(engine, interrupted.reminder_id)["state"] == "unknown"
    assert occurrence(engine, missed.reminder_id)["state"] == "missed_summarized"
    assert occurrence(engine, other.reminder_id)["state"] == "scheduled"
    assert occurrence(engine, test_only.reminder_id)["state"] == "scheduled"


def test_cancellation_denial_and_ambiguous_failure(engine, tmp_path):
    sender = FakeNotificationProvider(mode="unknown", deduplicate=False)
    cancelled = make_reminder(engine)
    cancel_reminder(
        engine, tenant_id="local", user_id="user-a", reminder_id=cancelled.reminder_id, now=NOW
    )
    ambiguous = make_reminder(engine)
    worker = service(engine, tmp_path, sender)
    worker.tick()
    worker.tick()
    assert occurrence(engine, cancelled.reminder_id)["state"] == "blocked"
    assert occurrence(engine, ambiguous.reminder_id)["state"] == "unknown"
    with engine.begin() as conn:
        revoke_permission(
            conn,
            tenant_id="local",
            user_id="user-a",
            agent_id="life-agent",
            account_id="local",
            tool_name="notifications.send",
            now=NOW,
        )
        seed_notification_policy(
            conn, tenant_id="local", user_id="user-a", account_id="local", now=NOW
        )
        assert (
            conn.execute(
                select(permissions.c.effect).where(
                    permissions.c.tool_name == "notifications.send",
                )
            ).scalar_one()
            == "deny"
        )
    denied = make_reminder(engine, title="Denied exercise")
    worker.tick()
    assert occurrence(engine, denied.reminder_id)["reason"] == "permission_denied"


def test_daily_rollover_after_skip_and_long_downtime(engine, tmp_path):
    rem = make_reminder(engine, recurrence="daily", when=NOW - timedelta(days=3))
    worker = service(engine, tmp_path, FakeNotificationProvider(), clock=lambda: NOW)
    worker.tick()
    next_occ = occurrence(engine, rem.reminder_id)
    assert next_occ["state"] == "scheduled"
    assert datetime.fromisoformat(next_occ["intended_for"]) > NOW
    with engine.begin() as conn:
        conn.execute(
            update(reminder_occurrences)
            .where(
                reminder_occurrences.c.occurrence_id == next_occ["occurrence_id"],
            )
            .values(state="skipped", skipped=1)
        )
    worker.tick()
    assert occurrence(engine, rem.reminder_id)["state"] == "scheduled"
    assert occurrence(engine, rem.reminder_id)["occurrence_id"] != next_occ["occurrence_id"]


def test_only_one_scheduler_can_own_the_store(engine, tmp_path):
    first = service(engine, tmp_path, FakeNotificationProvider())
    second = service(engine, tmp_path, FakeNotificationProvider())
    first.start()
    try:
        with pytest.raises(RuntimeError, match="already running"):
            second.start()
        assert first.running
    finally:
        first.stop()
    second.start()
    second.stop()


def test_server_lifespan_chat_ui_creation_and_honest_status(engine, tmp_path):
    class ReminderModel:
        def plan(self, request, *, memory_notes):
            return ModelPlan(
                reply="I can save that reminder.",
                proposal=ProposedAction.from_args(
                    operation_id="op_hint",
                    revision=1,
                    tool_name="reminders.create",
                    provider="local",
                    account_id=request.account_id,
                    sources=("user",),
                    args={
                        "title": "Chat exercise",
                        "scheduled_for": NOW.isoformat(),
                        "timezone": "UTC",
                        "recurrence": "once",
                    },
                ),
            )

    sessions = SessionStore(
        access_tokens={
            "synthetic-access": AuthenticatedPrincipal("local", "user-a", "user-a", "local", "s"),
        }
    )
    sender = FakeNotificationProvider(mode="accepted", deduplicate=False)
    worker = service(engine, tmp_path, sender)
    app = create_app(
        engine=engine,
        checkpoints_path=tmp_path / "checkpoints.db",
        sessions=sessions,
        clock=lambda: NOW,
        notification_service=worker,
        model=ReminderModel(),
        allowed_origins=frozenset({"http://testserver"}),
    )

    async def exercise():
        async with app.router.lifespan_context(app):
            assert worker.running
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app), base_url="http://testserver"
            ) as client:
                headers = {
                    "Authorization": "Bearer synthetic-access",
                    "Origin": "http://testserver",
                }
                meta = (await client.get("/api/meta", headers=headers)).json()
                assert meta["notifications_configured"]
                result = await client.post(
                    "/api/reminders",
                    headers=headers,
                    json={
                        "title": "UI exercise",
                        "request_key": "ui-exercise-1",
                        "scheduled_for": NOW.isoformat(),
                        "timezone": "UTC",
                    },
                )
                assert result.status_code == 200
                chat = await client.post(
                    "/api/requests",
                    headers=headers,
                    json={
                        "version": "1",
                        "text": "Remind me to exercise",
                        "request_key": "notify-chat-1",
                        "timezone": "UTC",
                        "mode": "execute",
                    },
                )
                assert chat.status_code == 200, chat.text
                with engine.connect() as conn:
                    channels = conn.execute(select(reminders.c.channel)).scalars().all()
                    assert channels == ["apprise", "apprise"]
                worker.tick()
                assert len(sender.sent) == 2
                listing = (await client.get("/api/reminders", headers=headers)).json()["reminders"]
                assert {item["notification_status"] for item in listing} == {"accepted"}
                # Retrying the chat operation must not create another schedule.
                assert (
                    await client.post(
                        "/api/requests",
                        headers=headers,
                        json={
                            "version": "1",
                            "text": "Remind me to exercise",
                            "request_key": "notify-chat-1",
                            "timezone": "UTC",
                            "mode": "execute",
                        },
                    )
                ).status_code == 200
                worker.tick()
                assert len(sender.sent) == 2
                with engine.begin() as conn:
                    revoke_permission(
                        conn,
                        tenant_id="local",
                        user_id="user-a",
                        agent_id="life-agent",
                        account_id="local",
                        tool_name="reminders.create",
                        now=NOW,
                    )
                denied = await client.post(
                    "/api/reminders",
                    headers=headers,
                    json={
                        "title": "Denied reminder",
                        "request_key": "denied-reminder-1",
                        "scheduled_for": NOW.isoformat(),
                        "timezone": "UTC",
                    },
                )
                assert denied.status_code == 403
                with engine.connect() as conn:
                    assert len(conn.execute(select(reminders.c.reminder_id)).all()) == 2
        assert not worker.running

    run_async(exercise())


def test_unconfigured_server_keeps_reminder_pending(engine, tmp_path):
    rem = make_reminder(engine)
    sessions = SessionStore(
        access_tokens={
            "synthetic-access": AuthenticatedPrincipal("local", "user-a", "user-a", "local", "s"),
        }
    )
    app = create_app(engine=engine, checkpoints_path=tmp_path / "checkpoints.db", sessions=sessions)

    async def exercise():
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            headers = {"Authorization": "Bearer synthetic-access"}
            rows = (await client.get("/api/reminders", headers=headers)).json()["reminders"]
            assert rows[0]["notification_status"] == "not_configured"
            assert not (await client.get("/api/meta", headers=headers)).json()[
                "notifications_configured"
            ]

    run_async(exercise())
    assert occurrence(engine, rem.reminder_id)["state"] == "scheduled"


def test_shutdown_waits_for_inflight_send_and_saves_its_outcome(engine, tmp_path):
    import threading

    entered = threading.Event()
    release = threading.Event()
    stopped = threading.Event()

    class Sender(FakeNotificationProvider):
        def send(self, request):
            entered.set()
            assert release.wait(4)
            return super().send(request)

    worker = service(
        engine,
        tmp_path,
        Sender(mode="accepted"),
        clock=lambda: datetime.now(UTC),
        interval_seconds=0.1,
    )
    worker.start()
    rem = make_reminder(engine, when=datetime.now(UTC))

    def stop():
        worker.stop()
        stopped.set()

    closer = threading.Thread(target=stop, daemon=True)
    try:
        assert entered.wait(3)
        closer.start()
        assert not stopped.wait(0.1)
    finally:
        release.set()
        if closer.ident is not None:
            closer.join(3)
        else:
            worker.stop()
    assert stopped.is_set()
    assert occurrence(engine, rem.reminder_id)["state"] == "accepted"


@pytest.mark.parametrize("configured", [True, False])
@pytest.mark.parametrize("existing_deny", [True, False])
def test_serve_wires_notifications_and_preserves_existing_denial(
    tmp_path,
    monkeypatch,
    capsys,
    configured,
    existing_deny,
):
    import uvicorn

    from agent_platform.__main__ import main
    from agent_platform.adapters.notifications import apprise_adapter
    from agent_platform.host.api import app as api_module
    from agent_platform.host.connections import google_oauth
    from agent_platform.host.permissions.policy import set_permission

    # No access to real credentials, destinations, network services or model providers.
    monkeypatch.setattr("agent_platform.host.config.load_dotenv_file", lambda _: 0)
    monkeypatch.setattr(google_oauth, "build_google_connection_service", lambda _: None)
    monkeypatch.setenv("AGENT_PLATFORM_ACCESS_TOKEN", "synthetic-login-token")
    monkeypatch.setenv("APPRISE_URL", "ntfy://synthetic-test-destination")
    captured = {}

    class Sender(FakeNotificationProvider):
        def configuration_status(self):
            return "configured" if configured else "destination_not_configured"

    sender = Sender()
    monkeypatch.setattr(apprise_adapter, "AppriseNotificationProvider", lambda **_: sender)
    monkeypatch.setattr(
        api_module, "create_app", lambda **kwargs: captured.update(kwargs) or object()
    )
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: None)
    path = tmp_path / "host.db"
    upgrade_schema(path)
    db = create_host_engine(path)
    with db.begin() as conn:
        if existing_deny:
            set_permission(
                conn,
                tenant_id="local",
                user_id="local-user",
                agent_id="life-agent",
                account_id="local",
                tool_name="notifications.send",
                effect="deny",
                now=NOW,
            )
    db.dispose()
    assert (
        main(["serve", "--data-dir", str(tmp_path), "--provider", "scripted", "--memory", "fake"])
        == 0
    )
    assert bool(captured["notification_service"]) == configured
    db = create_host_engine(path)
    try:
        with db.connect() as conn:
            effect = conn.execute(
                select(permissions.c.effect).where(
                    permissions.c.tool_name == "notifications.send",
                )
            ).scalar_one_or_none()
            assert effect == ("deny" if existing_deny else "allow_auto" if configured else None)
    finally:
        db.dispose()
    assert "synthetic-test-destination" not in capsys.readouterr().out
