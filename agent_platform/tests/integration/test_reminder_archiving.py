"""Regression tests for 24h non-destructive reminder archiving and manual dismissal."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy import func, select

from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.context.assembler import HostContextAssembler
from agent_platform.host.scheduler.reminders import (
    archive_finished_reminders,
    create_reminder_conn,
)
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import reminder_occurrences, reminders
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request

NOW = datetime(2026, 12, 31, 6, 0, tzinfo=UTC)
OLD = NOW - timedelta(hours=30)
RECENT = NOW - timedelta(hours=6)
ORIGIN = "http://localhost:5173"
TOK_A = "tok_rem_arch_a"
TOK_B = "tok_rem_arch_b"


def _principal(user_id: str) -> AuthenticatedPrincipal:
    return AuthenticatedPrincipal(
        tenant_id="local",
        user_id=user_id,
        actor_id=user_id,
        account_id="local",
        session_id=f"sess_{user_id}",
    )


def _seed_reminder(
    engine,
    *,
    title: str,
    scheduled_for: datetime,
    recurrence: str = "once",
    state: str = "active",
    occ_state: str | None = None,
    occ_updated: datetime | None = None,
    user_id: str = "user-a",
) -> str:
    with engine.begin() as conn:
        created = create_reminder_conn(
            conn,
            tenant_id="local",
            user_id=user_id,
            account_id="local",
            title=title,
            message=title,
            timezone="Asia/Kolkata",
            scheduled_for=scheduled_for,
            recurrence=recurrence,  # type: ignore[arg-type]
            channel="apprise",
            now=occ_updated or scheduled_for,
        )
        rid = created.record.reminder_id
        if state != "active":
            conn.execute(
                reminders.update()
                .where(reminders.c.reminder_id == rid)
                .values(state=state, updated_at=(occ_updated or scheduled_for).isoformat())
            )
        if occ_state is not None:
            upd = (occ_updated or scheduled_for).isoformat()
            conn.execute(
                reminder_occurrences.update()
                .where(reminder_occurrences.c.reminder_id == rid)
                .values(state=occ_state, updated_at=upd)
            )
        return rid


def test_auto_archive_preserves_evidence_and_keeps_alerts_and_daily(tmp_path: Path) -> None:
    db_path = tmp_path / "host.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    try:
        old_accepted = _seed_reminder(
            engine, title="Old sent", scheduled_for=OLD, occ_state="accepted", occ_updated=OLD
        )
        old_cancelled = _seed_reminder(
            engine, title="Old cancelled", scheduled_for=OLD, state="cancelled", occ_updated=OLD
        )
        recent_accepted = _seed_reminder(
            engine,
            title="Recent sent",
            scheduled_for=RECENT,
            occ_state="accepted",
            occ_updated=RECENT,
        )
        old_failed = _seed_reminder(
            engine, title="Old failed", scheduled_for=OLD, occ_state="failed", occ_updated=OLD
        )
        old_unknown = _seed_reminder(
            engine, title="Old unknown", scheduled_for=OLD, occ_state="unknown", occ_updated=OLD
        )
        old_missed = _seed_reminder(
            engine,
            title="Old missed",
            scheduled_for=OLD,
            occ_state="missed_summarized",
            occ_updated=OLD,
        )
        daily = _seed_reminder(
            engine,
            title="Daily walk",
            scheduled_for=NOW + timedelta(hours=2),
            recurrence="daily",
            occ_state="scheduled",
            occ_updated=OLD,
        )

        archived_count = archive_finished_reminders(engine, now=NOW)
        assert archived_count == 2

        # Rows remain in DB for duplicate protection.
        with engine.connect() as conn:
            assert conn.scalar(select(func.count()).select_from(reminders)) == 7
            assert conn.scalar(select(func.count()).select_from(reminder_occurrences)) == 7

        sessions = SessionStore(
            access_tokens={TOK_A: _principal("user-a"), TOK_B: _principal("user-b")}
        )
        app = create_app(
            engine=engine,
            checkpoints_path=cp_path,
            sessions=sessions,
            allowed_origins=frozenset({ORIGIN}),
            clock=lambda: NOW,
        )

        async def _check() -> None:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://testserver"
            ) as ac:
                res = await ac.get("/api/reminders", headers={"Authorization": f"Bearer {TOK_A}"})
                assert res.status_code == 200
                visible = {r["reminder_id"] for r in res.json()["reminders"]}
                assert old_accepted not in visible
                assert old_cancelled not in visible
                assert {recent_accepted, old_failed, old_unknown, old_missed, daily}.issubset(
                    visible
                )

                # include_archived=true still exposes delivery history.
                all_res = await ac.get(
                    "/api/reminders?include_archived=true",
                    headers={"Authorization": f"Bearer {TOK_A}"},
                )
                assert len(all_res.json()["reminders"]) == 7

                # Manual dismiss works for failed/unknown/missed alerts.
                for rid in (old_failed, old_unknown, old_missed):
                    d_res = await ac.post(
                        f"/api/reminders/{rid}/dismiss",
                        headers={"Authorization": f"Bearer {TOK_A}", "Origin": ORIGIN},
                    )
                    assert d_res.status_code == 200

                # Cannot dismiss another user's reminder.
                foreign = await ac.post(
                    f"/api/reminders/{recent_accepted}/dismiss",
                    headers={"Authorization": f"Bearer {TOK_B}", "Origin": ORIGIN},
                )
                assert foreign.status_code == 404

                # Cannot dismiss an active daily reminder (must cancel instead).
                active_res = await ac.post(
                    f"/api/reminders/{daily}/dismiss",
                    headers={"Authorization": f"Bearer {TOK_A}", "Origin": ORIGIN},
                )
                assert active_res.status_code == 409

                after = await ac.get("/api/reminders", headers={"Authorization": f"Bearer {TOK_A}"})
                after_ids = {r["reminder_id"] for r in after.json()["reminders"]}
                assert after_ids == {recent_accepted, daily}

        asyncio.run(_check())

        # Host context assembler excludes archived reminders.
        req = bind_host_request(
            ClientInput(text="What next?", request_key="rem-ctx-1", timezone="Asia/Kolkata"),
            HostContext(
                tenant_id="local",
                user_id="user-a",
                actor_id="user-a",
                agent_id="life-agent",
                account_id="local",
                session_id="sess-a",
                source="web",
                privacy_policy="local_only",
            ),
        )
        ctx = HostContextAssembler(engine=engine, clock=lambda: NOW).build_records_context(req)
        assert ctx is not None
        assert "Daily walk" in ctx
        assert "Old sent" not in ctx
        assert "Old failed" not in ctx
    finally:
        engine.dispose()
