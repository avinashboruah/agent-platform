"""Phase B acceptance tests: conversation persistence, 10-day expiry, isolation, and tombstones."""

from __future__ import annotations

import asyncio
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from alembic import command
from alembic.config import Config
from sqlalchemy import select

from agent_platform.adapters.models.scripted import ModelPlan
from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.conversations.store import ConversationStore
from agent_platform.host.permissions.policy import seed_local_task_policy
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import conversation_turns, conversations
from agent_platform.host.tools.tasks import list_tasks
from agent_platform.shared.contracts import HostRequest, ProposedAction

BASE_TIME = datetime(2026, 12, 29, 7, 0, tzinfo=UTC)
TOKEN_A = "tok_conv_user_a"
TOKEN_B = "tok_conv_user_b"


def _principal(user_id: str) -> AuthenticatedPrincipal:
    return AuthenticatedPrincipal(
        tenant_id="local",
        user_id=user_id,
        actor_id=user_id,
        account_id="local",
        session_id=f"sess_{user_id}",
        is_admin=(user_id == "user-a"),
    )


def _alembic_cfg(db_path: Path) -> Config:
    cfg = Config()
    alembic_dir = Path(__file__).resolve().parents[2] / "host" / "storage" / "alembic"
    cfg.set_main_option("script_location", str(alembic_dir))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.resolve()}")
    return cfg


def test_migration_from_0010_to_0011_preserves_existing_records(tmp_path: Path) -> None:
    db_path = tmp_path / "upgrade.db"
    command.upgrade(_alembic_cfg(db_path), "0010_personal_profiles")
    engine = create_host_engine(db_path)
    try:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="allow_auto",
                now=BASE_TIME,
            )
    finally:
        engine.dispose()

    upgrade_schema(db_path)
    engine2 = create_host_engine(db_path)
    try:
        store = ConversationStore(engine2)
        settings = store.get_settings(tenant_id="local", user_id="user-a", account_id="local")
        assert settings["persistence_enabled"] is True
        assert settings["retention_days"] == 10
        assert "tasks" in settings["retained_separately"]
        assert "checkpoints" in settings["retained_separately"]
        assert "backups" in settings["retained_separately"]
        assert "external_providers" in settings["retained_separately"]
    finally:
        engine2.dispose()


def test_persistence_restart_isolation_pagination_and_10_day_expiry(tmp_path: Path) -> None:
    db_path = tmp_path / "host.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    now_box = {"now": BASE_TIME}
    calls = 0

    class CountingModel:
        def plan(self, request: HostRequest, *, memory_notes: tuple[str, ...]) -> ModelPlan:
            nonlocal calls
            del memory_notes
            calls += 1
            return ModelPlan(
                reply=f"Noted: {request.text}",
                proposal=ProposedAction.from_args(
                    operation_id="op_hint",
                    revision=1,
                    tool_name="tasks.create",
                    provider="local",
                    account_id=request.account_id,
                    sources=("user",),
                    args={"title": request.text, "timezone": request.timezone},
                ),
            )

    model = CountingModel()
    try:
        with engine.begin() as conn:
            for uid in ("user-a", "user-b"):
                seed_local_task_policy(
                    conn,
                    tenant_id="local",
                    user_id=uid,
                    tasks_create_effect="allow_auto",
                    now=BASE_TIME,
                )

        sessions = SessionStore(
            access_tokens={TOKEN_A: _principal("user-a"), TOKEN_B: _principal("user-b")}
        )
        headers_a = {"Authorization": f"Bearer {TOKEN_A}"}
        headers_b = {"Authorization": f"Bearer {TOKEN_B}"}

        app1 = create_app(
            engine=engine,
            checkpoints_path=cp_path,
            sessions=sessions,
            model=model,
            clock=lambda: now_box["now"],
        )

        async def _phase1() -> str:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app1), base_url="http://testserver"
            ) as ac:
                c1 = await ac.post("/api/conversations", json={}, headers=headers_a)
                assert c1.status_code == 201
                conv_id = c1.json()["conversation_id"]

                # Send turn 1.
                r1 = await ac.post(
                    "/api/requests",
                    json={
                        "version": "1",
                        "text": "Review resume",
                        "request_key": "conv-key-1",
                        "timezone": "Asia/Kolkata",
                        "mode": "execute",
                        "conversation_id": conv_id,
                    },
                    headers=headers_a,
                )
                assert r1.status_code == 200
                assert r1.json()["conversation_id"] == conv_id
                assert calls == 1

                # Replaying exact same request_key returns stored turn with ZERO extra model calls.
                replay = await ac.post(
                    "/api/requests",
                    json={
                        "version": "1",
                        "text": "Review resume",
                        "request_key": "conv-key-1",
                        "timezone": "Asia/Kolkata",
                        "mode": "execute",
                        "conversation_id": conv_id,
                    },
                    headers=headers_a,
                )
                assert replay.status_code == 200
                assert replay.json()["replayed"] is True
                assert calls == 1

                # Same key with different input conflicts (409).
                conflict = await ac.post(
                    "/api/requests",
                    json={
                        "version": "1",
                        "text": "Different message",
                        "request_key": "conv-key-1",
                        "timezone": "Asia/Kolkata",
                        "mode": "execute",
                        "conversation_id": conv_id,
                    },
                    headers=headers_a,
                )
                assert conflict.status_code == 409

                # Cross-user isolation: user-b cannot read, append to, or delete user-a's chat.
                assert (await ac.get("/api/conversations", headers=headers_b)).json()[
                    "conversations"
                ] == []
                assert (
                    await ac.get(f"/api/conversations/{conv_id}", headers=headers_b)
                ).status_code == 404
                assert (
                    await ac.delete(f"/api/conversations/{conv_id}", headers=headers_b)
                ).status_code == 404
                b_send = await ac.post(
                    "/api/requests",
                    json={
                        "version": "1",
                        "text": "Spoof",
                        "request_key": "conv-key-b",
                        "timezone": "Asia/Kolkata",
                        "mode": "execute",
                        "conversation_id": conv_id,
                    },
                    headers=headers_b,
                )
                assert b_send.status_code == 404

                # Turn 2 and pagination check.
                now_box["now"] = BASE_TIME + timedelta(minutes=1)
                r2 = await ac.post(
                    "/api/requests",
                    json={
                        "version": "1",
                        "text": "Apply to job",
                        "request_key": "conv-key-2",
                        "timezone": "Asia/Kolkata",
                        "mode": "execute",
                        "conversation_id": conv_id,
                    },
                    headers=headers_a,
                )
                assert r2.status_code == 200
                page1 = (
                    await ac.get(f"/api/conversations/{conv_id}?limit=1", headers=headers_a)
                ).json()
                assert len(page1["turns"]) == 1
                assert page1["turns"][0]["sequence"] == 2
                assert page1["next_before_sequence"] == 2
                page2 = (
                    await ac.get(
                        f"/api/conversations/{conv_id}?limit=1&before_sequence=2",
                        headers=headers_a,
                    )
                ).json()
                assert page2["turns"][0]["sequence"] == 1
                assert page2["next_before_sequence"] is None
                return conv_id

        conv_id = asyncio.run(_phase1())

        # Simulated server restart: fresh app instance reads same saved conversation.
        app2 = create_app(
            engine=engine,
            checkpoints_path=cp_path,
            sessions=sessions,
            model=model,
            clock=lambda: now_box["now"],
        )

        async def _phase2() -> None:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app2), base_url="http://testserver"
            ) as ac:
                detail = await ac.get(f"/api/conversations/{conv_id}", headers=headers_a)
                assert detail.status_code == 200
                assert len(detail.json()["turns"]) == 2

                # Turning persistence OFF blocks saving to a conversation_id, allows temp chat.
                off = await ac.put(
                    "/api/conversations/settings",
                    json={"persistence_enabled": False},
                    headers=headers_a,
                )
                assert off.status_code == 200
                assert off.json()["persistence_enabled"] is False
                blocked_save = await ac.post(
                    "/api/requests",
                    json={
                        "version": "1",
                        "text": "Should not save",
                        "request_key": "conv-off-1",
                        "timezone": "Asia/Kolkata",
                        "mode": "preview",
                        "conversation_id": conv_id,
                    },
                    headers=headers_a,
                )
                assert blocked_save.status_code == 409
                temp = await ac.post(
                    "/api/requests",
                    json={
                        "version": "1",
                        "text": "Temp preview",
                        "request_key": "conv-temp-1",
                        "timezone": "Asia/Kolkata",
                        "mode": "preview",
                    },
                    headers=headers_a,
                )
                assert temp.status_code == 200
                assert temp.json()["conversation_id"] is None

                # Turn saving back ON and advance clock 9 days: chat still exists.
                on = await ac.put(
                    "/api/conversations/settings",
                    json={"persistence_enabled": True},
                    headers=headers_a,
                )
                assert on.status_code == 200
                now_box["now"] = BASE_TIME + timedelta(days=9)
                assert (
                    await ac.get(f"/api/conversations/{conv_id}", headers=headers_a)
                ).status_code == 200

                # Advance clock past 10 days idle: auto-deleted and turns wiped!
                now_box["now"] = BASE_TIME + timedelta(days=10, minutes=5)
                listed = await ac.get("/api/conversations", headers=headers_a)
                assert listed.json()["conversations"] == []
                assert (
                    await ac.get(f"/api/conversations/{conv_id}", headers=headers_a)
                ).status_code == 404

        asyncio.run(_phase2())

        with engine.connect() as conn:
            remaining_turns = conn.execute(select(conversation_turns)).all()
            assert remaining_turns == []
        # Separately retained operational tasks survive expiry!
        assert len(list_tasks(engine, tenant_id="local", user_id="user-a")) == 2
    finally:
        engine.dispose()


def test_delete_in_flight_does_not_resurrect_and_concurrent_send_rejected(tmp_path: Path) -> None:
    db_path = tmp_path / "host.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    entered = threading.Event()
    release = threading.Event()

    class BlockingModel:
        def plan(self, request: HostRequest, *, memory_notes: tuple[str, ...]) -> ModelPlan:
            del memory_notes
            entered.set()
            release.wait(timeout=5.0)
            return ModelPlan(
                reply=f"Finished: {request.text}",
                proposal=ProposedAction.from_args(
                    operation_id="op_hint",
                    revision=1,
                    tool_name="tasks.create",
                    provider="local",
                    account_id=request.account_id,
                    sources=("user",),
                    args={"title": request.text, "timezone": request.timezone},
                ),
            )

    try:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="allow_auto",
                now=BASE_TIME,
            )
        sessions = SessionStore(access_tokens={TOKEN_A: _principal("user-a")})
        headers_a = {"Authorization": f"Bearer {TOKEN_A}"}
        app = create_app(
            engine=engine,
            checkpoints_path=cp_path,
            sessions=sessions,
            model=BlockingModel(),
            clock=lambda: BASE_TIME,
        )

        async def _scenario() -> None:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://testserver"
            ) as ac:
                conv_id = (await ac.post("/api/conversations", json={}, headers=headers_a)).json()[
                    "conversation_id"
                ]
                in_flight = asyncio.create_task(
                    ac.post(
                        "/api/requests",
                        json={
                            "version": "1",
                            "text": "Slow message",
                            "request_key": "inflight-1",
                            "timezone": "Asia/Kolkata",
                            "mode": "execute",
                            "conversation_id": conv_id,
                        },
                        headers=headers_a,
                    )
                )
                assert await asyncio.to_thread(entered.wait, 3.0)

                # Concurrent send in same conversation gets 409 conflict.
                concurrent = await ac.post(
                    "/api/requests",
                    json={
                        "version": "1",
                        "text": "Second message",
                        "request_key": "inflight-2",
                        "timezone": "Asia/Kolkata",
                        "mode": "execute",
                        "conversation_id": conv_id,
                    },
                    headers=headers_a,
                )
                assert concurrent.status_code == 409

                # Delete conversation while turn is still executing!
                deleted = await ac.delete(f"/api/conversations/{conv_id}", headers=headers_a)
                assert deleted.status_code == 200
                assert deleted.json()["deleted"] is True

                release.set()
                done = await in_flight
                assert done.status_code == 200
                assert done.json()["turn_deleted"] is True

                # Tombstone prevented resurrection!
                assert (
                    await ac.get(f"/api/conversations/{conv_id}", headers=headers_a)
                ).status_code == 404

        asyncio.run(_scenario())

        with engine.connect() as conn:
            assert conn.execute(select(conversation_turns)).all() == []
            row = conn.execute(select(conversations.c.deleted_at, conversations.c.title)).one()
            assert row[0] is not None
            assert row[1] == ""
        # Operational task created by the approved execute turn remains separately retained.
        assert len(list_tasks(engine, tenant_id="local", user_id="user-a")) == 1
    finally:
        release.set()
        engine.dispose()


def test_expired_claim_recovers_turn_as_unknown_without_stranding(tmp_path: Path) -> None:
    db_path = tmp_path / "host.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    try:
        store = ConversationStore(engine, claim_ttl=timedelta(minutes=5))
        conv = store.create_conversation(
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            agent_id="life-agent",
            now=BASE_TIME,
        )
        first = store.claim_turn(
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            agent_id="life-agent",
            conversation_id=conv.conversation_id,
            request_key="crash-1",
            request_id="req_1",
            text="Crashed turn",
            mode="execute",
            source="web",
            privacy_policy="local_only",
            now=BASE_TIME,
        )
        assert first.status == "claimed"

        # After claim TTL expires, a new turn is allowed and crashed turn becomes `unknown`.
        second = store.claim_turn(
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            agent_id="life-agent",
            conversation_id=conv.conversation_id,
            request_key="crash-2",
            request_id="req_2",
            text="Next turn",
            mode="execute",
            source="web",
            privacy_policy="local_only",
            now=BASE_TIME + timedelta(minutes=6),
        )
        assert second.status == "claimed"
        _, turns, _ = store.get_conversation(
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            agent_id="life-agent",
            conversation_id=conv.conversation_id,
            now=BASE_TIME + timedelta(minutes=6),
        )
        assert turns[0].status == "unknown"
        assert "Interrupted" in (turns[0].assistant_reply or "")
        assert turns[1].status == "processing"
    finally:
        engine.dispose()


def test_single_active_conversation_and_clear_all(tmp_path: Path) -> None:
    db_path = tmp_path / "single_chat.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)

    class SimpleModel:
        def plan(self, request: HostRequest, *, memory_notes: tuple[str, ...]) -> ModelPlan:
            del memory_notes
            return ModelPlan(
                reply=f"Saved: {request.text}",
                proposal=ProposedAction.from_args(
                    operation_id="op_hint",
                    revision=1,
                    tool_name="tasks.create",
                    provider="local",
                    account_id=request.account_id,
                    sources=("user",),
                    args={"title": request.text, "timezone": request.timezone},
                ),
            )

    try:
        with engine.begin() as conn:
            for uid in ("user-a", "user-b"):
                seed_local_task_policy(
                    conn,
                    tenant_id="local",
                    user_id=uid,
                    tasks_create_effect="allow_auto",
                    now=BASE_TIME,
                )

        store = ConversationStore(engine)

        # Concurrent get_or_create_active_conversation calls produce exactly one active chat.
        results: list[tuple[str, bool]] = []
        barrier = threading.Barrier(4)
        lock = threading.Lock()

        def _worker() -> None:
            barrier.wait()
            summary, created = store.get_or_create_active_conversation(
                tenant_id="local",
                user_id="user-a",
                account_id="local",
                agent_id="life-agent",
                now=BASE_TIME,
            )
            with lock:
                results.append((summary.conversation_id, created))

        threads = [threading.Thread(target=_worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len({cid for cid, _ in results}) == 1
        assert sum(1 for _, created in results if created) == 1
        first_id = results[0][0]

        # Seed a second legacy active chat for user-a and one chat for user-b.
        legacy_second = store.create_conversation(
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            agent_id="life-agent",
            now=BASE_TIME + timedelta(minutes=1),
        )
        other_user = store.create_conversation(
            tenant_id="local",
            user_id="user-b",
            account_id="local",
            agent_id="life-agent",
            now=BASE_TIME,
        )
        store.claim_turn(
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            agent_id="life-agent",
            conversation_id=first_id,
            request_key="single-clear-1",
            request_id="req_sc1",
            text="Old chat line",
            mode="preview",
            source="web",
            privacy_policy="local_only",
            now=BASE_TIME,
        )

        # Create a real task via API before clearing chats, then verify POST returns existing ID.
        sessions = SessionStore(
            access_tokens={TOKEN_A: _principal("user-a"), TOKEN_B: _principal("user-b")}
        )
        headers_a = {"Authorization": f"Bearer {TOKEN_A}"}
        app = create_app(
            engine=engine,
            checkpoints_path=cp_path,
            sessions=sessions,
            model=SimpleModel(),
            clock=lambda: BASE_TIME,
        )

        async def _verify_api() -> None:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://testserver"
            ) as ac:
                existing = await ac.post("/api/conversations", json={}, headers=headers_a)
                assert existing.status_code == 200
                active_id = existing.json()["conversation_id"]
                assert active_id == legacy_second.conversation_id

                # Repeated POST returns same active chat (no second chat created).
                again = await ac.post("/api/conversations", json={}, headers=headers_a)
                assert again.status_code == 200
                assert again.json()["conversation_id"] == active_id

                req = await ac.post(
                    "/api/requests",
                    json={
                        "version": "1",
                        "text": "Keep this task",
                        "request_key": "single-task-1",
                        "timezone": "Asia/Kolkata",
                        "mode": "execute",
                        "conversation_id": active_id,
                    },
                    headers=headers_a,
                )
                assert req.status_code == 200

        asyncio.run(_verify_api())

        # clear_all_conversations wipes user-a's chats and turns, preserves user-b and user-a tasks.
        cleared = store.clear_all_conversations(
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            agent_id="life-agent",
            now=BASE_TIME + timedelta(minutes=2),
        )
        assert cleared == 2
        a_list, _ = store.list_conversations(
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            agent_id="life-agent",
            now=BASE_TIME + timedelta(minutes=2),
        )
        b_list, _ = store.list_conversations(
            tenant_id="local",
            user_id="user-b",
            account_id="local",
            agent_id="life-agent",
            now=BASE_TIME + timedelta(minutes=2),
        )
        assert a_list == []
        assert [c.conversation_id for c in b_list] == [other_user.conversation_id]
        assert len(list_tasks(engine, tenant_id="local", user_id="user-a")) == 1

        with engine.connect() as conn:
            assert conn.execute(select(conversation_turns)).all() == []

        # After clearing, POST /api/conversations creates a brand new active conversation (201).
        async def _verify_recreate() -> None:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://testserver"
            ) as ac:
                fresh = await ac.post("/api/conversations", json={}, headers=headers_a)
                assert fresh.status_code == 201
                assert fresh.json()["conversation_id"] not in {
                    first_id,
                    legacy_second.conversation_id,
                }

        asyncio.run(_verify_recreate())
    finally:
        engine.dispose()
