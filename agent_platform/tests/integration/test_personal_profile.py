"""Profile drafts, atomic confirmation, isolation and real agent-context wiring."""

from __future__ import annotations

import asyncio
import json
import stat
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx2
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy import func, select, update

from agent_platform.adapters.models.scripted import ModelPlan
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.api.profile_routes import profile_router
from agent_platform.host.errors import NotFoundError, RecordConflictError
from agent_platform.host.profile.models import ProfileAnswers, ProfileWrite
from agent_platform.host.profile.store import ProfileStore
from agent_platform.host.runtime import run_life_agent_request
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import (
    goals,
    reminders,
    routines,
    tasks,
    user_profiles,
)
from agent_platform.host.tools.life_records import create_goal, create_routine, save_goal_conn
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request

NOW = datetime(2026, 12, 28, 12, tzinfo=UTC)
OWNER = dict(tenant_id="local", user_id="a", account_id="local")


@pytest.fixture
def engine(tmp_path):
    upgrade_schema(tmp_path / "host.db")
    db = create_host_engine(tmp_path / "host.db")
    yield db
    db.dispose()


def write(
    store,
    answers=None,
    *,
    revision=0,
    action: Literal["draft", "confirm", "skip"] = "confirm",
    **owner,
):
    return store.write(
        **{**OWNER, **owner},
        now=NOW,
        change=ProfileWrite(
            expected_revision=revision,
            action=action,
            answers=ProfileAnswers.model_validate(answers or {}) if action != "skip" else None,
        ),
    )


def counts(engine):
    with engine.connect() as conn:
        return tuple(
            conn.scalar(select(func.count()).select_from(table))
            for table in (goals, routines, reminders, tasks)
        )


def host_request(key="profile-one", **owner):
    return bind_host_request(
        ClientInput(text="What should I do now?", request_key=key, timezone="UTC", mode="execute"),
        HostContext(
            **{**OWNER, **owner}, actor_id="a", agent_id="life-agent", session_id="s", source="web"
        ),
        request_id="req_" + key,
    )


def test_drafts_survive_restart_and_do_not_create_records(engine, tmp_path):
    store = ProfileStore(engine)
    draft = dict(
        preferred_name="Casey",
        goals=[dict(title="", target_date="2027-01-10")],
        day_pattern="regular",
        work_windows=[dict(days=[0], start="09:00", end="")],
        support=["check_ins"],
        check_in="custom",
    )
    saved = write(store, draft, action="draft")
    assert saved["state"] == "draft" and saved["confirmed"] is None
    assert counts(engine) == (0, 0, 0, 0)
    assert store.agent_context(host_request()) is None
    reopened = create_host_engine(tmp_path / "host.db")
    try:
        restored = ProfileStore(reopened).read(**OWNER)
        assert restored["draft"]["goals"][0]["target_date"] == "2027-01-10"
        assert restored["draft"]["work_windows"][0]["start"] == "09:00"
    finally:
        reopened.dispose()
    with pytest.raises(ValidationError):
        write(store, draft, revision=1)


def test_browser_timezone_alias_can_be_saved_and_read(engine):
    store = ProfileStore(engine)
    confirmed = write(store, dict(timezone="Asia/Calcutta"))
    assert confirmed["confirmed"]["timezone"] == "Asia/Calcutta"
    context = store.agent_context(host_request())
    assert context is not None and '"timezone": "Asia/Calcutta"' in context


def test_confirmation_links_native_records_and_creates_no_notifications(engine):
    store = ProfileStore(engine)
    goal = create_goal(engine, **OWNER, title="Find a job", now=NOW)
    routine = create_routine(engine, **OWNER, title="Exercise", cadence="Evenings", now=NOW)
    confirmed = write(
        store,
        dict(
            preferred_name="Casey",
            situations=["job_search"],
            goals=[dict(title=goal.title, main=True)],
            routines=[
                dict(
                    routine_id=routine.routine_id,
                    version=routine.version,
                    title=routine.title,
                    cadence=routine.cadence,
                    protection="fixed",
                )
            ],
            support=["next_action", "check_ins"],
            check_in="custom",
            check_in_time="09:00",
        ),
    )
    assert counts(engine) == (1, 1, 0, 0)
    assert confirmed["confirmed"]["goals"][0]["goal_id"] == goal.goal_id
    with engine.connect() as conn:
        raw = json.loads(conn.scalar(select(user_profiles.c.confirmed_json)))
        assert raw["goals"] == [{"goal_id": goal.goal_id, "main": True}]
        assert "title" not in raw["routines"][0]
    assert "Find a job" in confirmed["summary"]
    with pytest.raises(RecordConflictError):
        write(store, confirmed["confirmed"], revision=0)
    assert counts(engine) == (1, 1, 0, 0)


def test_editing_draft_keeps_confirmed_context_until_review(engine):
    store = ProfileStore(engine)
    first = write(store, dict(goals=[dict(title="Find a job", main=True)]))
    draft = {
        **first["confirmed"],
        "preferred_name": "Draft only",
        "goals": [dict(title="Study for exams", main=True)],
    }
    saved = write(store, draft, revision=1, action="draft")
    assert saved["state"] == "completed"
    before = store.agent_context(host_request())
    assert before is not None
    assert "Find a job" in before
    assert "Draft only" not in before
    assert counts(engine)[0] == 1
    current = write(store, saved["draft"], revision=2)
    assert current["draft"] is None
    after = store.agent_context(host_request())
    assert after is not None
    assert "Study for exams" in after
    assert "Find a job" not in after


def test_concurrent_confirmation_has_one_winner_and_one_goal(engine):
    store = ProfileStore(engine)

    def attempt():
        try:
            write(store, dict(goals=[dict(title="Find a job")]))
            return "saved"
        except RecordConflictError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: attempt(), range(2)))
    assert sorted(results) == ["conflict", "saved"]
    assert counts(engine) == (1, 0, 0, 0)
    assert store.read(**OWNER)["revision"] == 1


def test_new_setup_reuses_routine_with_unspecified_cadence(engine):
    store = ProfileStore(engine)
    first = write(store, dict(routines=[dict(title="Exercise")]))
    store.clear(**OWNER, expected_revision=1, now=NOW)
    second = write(store, dict(routines=[dict(title="exercise")]), revision=2)
    assert counts(engine) == (0, 1, 0, 0)
    assert (
        first["confirmed"]["routines"][0]["routine_id"]
        == second["confirmed"]["routines"][0]["routine_id"]
    )


def test_native_changes_are_read_live_and_stale_edits_roll_back(engine):
    store = ProfileStore(engine)
    current = write(store, dict(goals=[dict(title="Find a job", main=True)]))
    old = current["confirmed"]["goals"][0]
    with engine.begin() as conn:
        save_goal_conn(
            conn,
            **OWNER,
            goal_id=old["goal_id"],
            expected_version=1,
            title="Prepare for interviews",
            target_date=None,
            now=NOW,
        )
        conn.execute(
            update(goals).where(goals.c.goal_id == old["goal_id"]).values(status="completed")
        )
    assert "Prepare for interviews" in store.read(**OWNER)["summary"]
    context = store.agent_context(host_request())
    assert context is not None
    assert '"current_status": "completed"' in context
    assert "Find a job" not in context
    with pytest.raises(RecordConflictError):
        write(store, dict(goals=[dict(title="Should roll back"), old]), revision=1)
    assert counts(engine)[0] == 1
    assert store.read(**OWNER)["revision"] == 1


def test_profile_isolation_foreign_links_and_clear(engine):
    store = ProfileStore(engine)
    current = write(store, dict(preferred_name="Private Casey", goals=[dict(title="Private goal")]))
    gid = current["confirmed"]["goals"][0]["goal_id"]
    outsiders: list[dict[str, Any]] = [
        dict(user_id="b"),
        dict(account_id="other"),
        dict(tenant_id="other"),
    ]
    for outsider in outsiders:
        scope = {**OWNER, **outsider}
        assert store.read(**scope)["confirmed"] is None
        assert store.agent_context(host_request(**outsider)) is None
        assert store.read(**scope)["available_goals"] == []
        with pytest.raises(NotFoundError):
            write(store, dict(goals=[dict(goal_id=gid, version=1, title="Forged")]), **outsider)
    sibling = host_request().model_copy(update={"agent_id": "other-agent"})
    assert store.agent_context(sibling) is None
    cleared = store.clear(**OWNER, expected_revision=1, now=NOW)
    assert cleared["state"] == "skipped" and cleared["confirmed"] is None
    assert counts(engine)[0] == 1  # Clearing a profile never deletes a goal or its tasks.
    cleared_context = store.agent_context(host_request())
    assert cleared_context is not None
    assert "cleared their profile" in cleared_context
    assert "Private Casey" not in cleared_context
    with pytest.raises(RecordConflictError):
        store.clear(**OWNER, expected_revision=1, now=NOW)


def test_ordinary_agent_request_uses_fresh_confirmed_profile(engine, tmp_path):
    store = ProfileStore(engine)
    write(store, dict(goals=[dict(title="Finish the CV", main=True)], support=["next_action"]))
    seen = []

    class Model:
        def plan(self, request, *, memory_notes):
            seen.append(memory_notes)
            profile = json.loads(memory_notes[0].split("\n", 1)[1])
            goal = next(g for g in profile["goals"] if g["main"])
            return ModelPlan(reply="Start one small step toward " + goal["title"], proposal=None)

    first = run_life_agent_request(
        engine=engine,
        checkpoints_path=tmp_path / "checkpoints.db",
        request=host_request(),
        model=Model(),
        clock=lambda: NOW,
    )
    assert "Finish the CV" in first.result.reply
    current = store.read(**OWNER)
    changed = {**current["confirmed"], "goals": [dict(title="Prepare the interview", main=True)]}
    write(store, changed, revision=1)
    second = run_life_agent_request(
        engine=engine,
        checkpoints_path=tmp_path / "checkpoints.db",
        request=host_request("profile-two"),
        model=Model(),
        clock=lambda: NOW,
    )
    assert "Prepare the interview" in second.result.reply
    assert "Finish the CV" not in seen[-1][0]
    assert counts(engine)[2:] == (0, 0)


@pytest.mark.parametrize(
    "bad",
    [
        dict(obstacles=["starting", "switching", "choosing"]),
        dict(timezone="Not/AZone"),
        dict(goals=[dict(title="a", main=True), dict(title="b", main=True)]),
        dict(goals=[dict(title=" Same  goal "), dict(title="same goal")]),
        dict(day_pattern="regular", work_windows=[dict(days=[0], start="10:00", end="09:00")]),
        dict(
            day_pattern="regular",
            work_windows=[
                dict(days=[0], start="09:00", end="12:00"),
                dict(days=[0], start="11:00", end="13:00"),
            ],
        ),
        dict(goals=[dict(title="Job", target_date="2026-02-30")]),
    ],
)
def test_bad_or_conflicting_answers_are_rejected(bad):
    with pytest.raises(ValidationError):
        ProfileAnswers.model_validate(bad)


def test_skipping_and_check_in_preferences_do_not_grant_permissions(engine):
    store = ProfileStore(engine)
    skipped = write(store, action="skip")
    assert skipped["state"] == "skipped" and skipped["confirmed"] is None
    answers = ProfileAnswers(support=["next_action"], check_in="custom", check_in_time="08:00")
    assert answers.check_in == "off" and answers.check_in_time is None
    empty = write(store, {}, revision=1)
    assert empty["state"] == "completed"
    assert counts(engine) == (0, 0, 0, 0)


def test_profile_api_auth_limits_and_owner_binding(engine):
    store = ProfileStore(engine)
    sessions = SessionStore(
        access_tokens={
            "a-token": AuthenticatedPrincipal("local", "a", "a", "local", "s-a"),
            "b-token": AuthenticatedPrincipal("local", "b", "b", "local", "s-b"),
        }
    )
    app = FastAPI()
    app.include_router(
        profile_router(store, sessions, frozenset({"http://testserver"}), lambda: NOW)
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
                payload = dict(
                    expected_revision=0, action="confirm", answers=dict(preferred_name="Casey")
                )
                headers = {"Authorization": "Bearer a-token", "Origin": "http://testserver"}
                assert (await client.get("/api/profile")).status_code == 401
                assert (await client.put("/api/profile", json=payload)).status_code == 401
                assert (
                    await client.put(
                        "/api/profile",
                        json=payload,
                        headers={**headers, "Origin": "https://outside.invalid"},
                    )
                ).status_code == 403
                assert (
                    await client.put(
                        "/api/profile", headers=headers, json={**payload, "user_id": "b"}
                    )
                ).status_code == 400
                huge = await client.put(
                    "/api/profile",
                    headers={**headers, "Content-Type": "application/json"},
                    content=b"x" * 32769,
                )
                assert huge.status_code == 413
                saved = await client.put("/api/profile", json=payload, headers=headers)
                assert saved.status_code == 200, saved.text
                assert saved.headers["cache-control"] == "no-store"
                assert saved.json()["confirmed"]["preferred_name"] == "Casey"
                assert (
                    await client.put("/api/profile", json=payload, headers=headers)
                ).status_code == 409
                other = await client.get(
                    "/api/profile", headers={"Authorization": "Bearer b-token"}
                )
                assert other.json()["confirmed"] is None and "Casey" not in other.text
                deleted = await client.request(
                    "DELETE", "/api/profile", headers=headers, json=dict(expected_revision=1)
                )
                assert deleted.status_code == 200 and deleted.json()["confirmed"] is None
        finally:
            heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)

    asyncio.run(asyncio.wait_for(exercise(), 10))


def test_upgrade_from_reminder_schema_preserves_native_records_and_creates_backup(tmp_path):
    path = tmp_path / "host.db"
    cfg = Config()
    cfg.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[2] / "host/storage/alembic")
    )
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{path}")
    command.upgrade(cfg, "0009_reminder_identity")
    db = create_host_engine(path)
    create_goal(db, **OWNER, title="Keep this goal", now=NOW)
    db.dispose()
    upgrade_schema(path)
    db = create_host_engine(path)
    try:
        assert ProfileStore(db).read(**OWNER)["state"] == "not_started"
        assert counts(db)[0] == 1
        backups = list((tmp_path / "backups").glob("*.db"))
        assert backups and stat.S_IMODE(backups[0].stat().st_mode) == 0o600
    finally:
        db.dispose()
