"""Phase E acceptance tests: zero-LLM structured task saves, policies, and retry safety."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import httpx

from agent_platform.adapters.models.scripted import ModelPlan
from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.permissions.policy import evaluate_policy, set_permission
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.tools.tasks import list_tasks
from agent_platform.shared.contracts import HostRequest

BASE_TIME = datetime(2026, 12, 29, 9, 0, tzinfo=UTC)
TOK_AUTO = "tok_e_auto"
TOK_APPROVAL = "tok_e_approval"
TOK_DENY = "tok_e_deny"


def _principal(user_id: str) -> AuthenticatedPrincipal:
    return AuthenticatedPrincipal(
        tenant_id="local",
        user_id=user_id,
        actor_id=user_id,
        account_id="local",
        session_id=f"sess_{user_id}",
        is_admin=True,
    )


def test_structured_task_save_uses_zero_model_calls_and_enforces_policies(tmp_path: Path) -> None:
    db_path = tmp_path / "host.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    model_calls = 0

    class CountingModel:
        def plan(self, request: HostRequest, *, memory_notes: tuple[str, ...]) -> ModelPlan:
            nonlocal model_calls
            del request, memory_notes
            model_calls += 1
            return ModelPlan(reply="Should never be called.", proposal=None)

    try:
        with engine.begin() as conn:
            set_permission(
                conn,
                tenant_id="local",
                user_id="user-auto",
                agent_id="life-agent",
                account_id="local",
                tool_name="tasks.create",
                effect="allow_auto",
                now=BASE_TIME,
            )
            set_permission(
                conn,
                tenant_id="local",
                user_id="user-approval",
                agent_id="life-agent",
                account_id="local",
                tool_name="tasks.create",
                effect="needs_approval",
                now=BASE_TIME,
            )
            set_permission(
                conn,
                tenant_id="local",
                user_id="user-deny",
                agent_id="life-agent",
                account_id="local",
                tool_name="tasks.create",
                effect="deny",
                now=BASE_TIME,
            )
            # Indirect-source safety check remains enforced.
            assert (
                evaluate_policy(
                    conn,
                    tenant_id="local",
                    user_id="user-auto",
                    agent_id="life-agent",
                    account_id="local",
                    tool_name="tasks.create",
                    sources=("email",),
                    request_source="web",
                )
                == "needs_approval"
            )

        sessions = SessionStore(
            access_tokens={
                TOK_AUTO: _principal("user-auto"),
                TOK_APPROVAL: _principal("user-approval"),
                TOK_DENY: _principal("user-deny"),
            }
        )
        app = create_app(
            engine=engine,
            checkpoints_path=cp_path,
            sessions=sessions,
            model=CountingModel(),
            clock=lambda: BASE_TIME,
        )

        async def _scenario() -> None:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://testserver"
            ) as ac:
                h_auto = {"Authorization": f"Bearer {TOK_AUTO}"}
                h_app = {"Authorization": f"Bearer {TOK_APPROVAL}"}
                h_deny = {"Authorization": f"Bearer {TOK_DENY}"}

                # 1. allow_auto creates verified task with zero model calls.
                r1 = await ac.post(
                    "/api/tasks",
                    json={
                        "title": "Update CV",
                        "request_key": "task-e-1",
                        "timezone": "Asia/Kolkata",
                    },
                    headers=h_auto,
                )
                assert r1.status_code == 200
                assert r1.json()["status"] == "verified"
                assert r1.json()["task_id"]

                # 2. Retry with identical request_key returns replayed receipt (no duplicate).
                r1_retry = await ac.post(
                    "/api/tasks",
                    json={
                        "title": "Update CV",
                        "request_key": "task-e-1",
                        "timezone": "Asia/Kolkata",
                    },
                    headers=h_auto,
                )
                assert r1_retry.status_code == 200
                assert r1_retry.json()["replayed"] is True
                assert r1_retry.json()["task_id"] == r1.json()["task_id"]

                # 3. Same request_key with changed title conflicts (409).
                r1_conflict = await ac.post(
                    "/api/tasks",
                    json={
                        "title": "Different",
                        "request_key": "task-e-1",
                        "timezone": "Asia/Kolkata",
                    },
                    headers=h_auto,
                )
                assert r1_conflict.status_code == 409

                # 4. Different request_key with same title IS allowed for legitimate tasks.
                r2 = await ac.post(
                    "/api/tasks",
                    json={
                        "title": "Update CV",
                        "request_key": "task-e-2",
                        "timezone": "Asia/Kolkata",
                    },
                    headers=h_auto,
                )
                assert r2.status_code == 200
                assert r2.json()["task_id"] != r1.json()["task_id"]

                # 5. needs_approval stages pending approval (202), saves zero tasks.
                r_app = await ac.post(
                    "/api/tasks",
                    json={
                        "title": "Draft notes",
                        "request_key": "task-e-app",
                        "timezone": "Asia/Kolkata",
                    },
                    headers=h_app,
                )
                assert r_app.status_code == 202
                assert r_app.json()["status"] == "awaiting_approval"
                assert r_app.json()["approval_id"]

                # 6. deny returns 403, saves zero tasks.
                r_deny = await ac.post(
                    "/api/tasks",
                    json={
                        "title": "Blocked",
                        "request_key": "task-e-deny",
                        "timezone": "Asia/Kolkata",
                    },
                    headers=h_deny,
                )
                assert r_deny.status_code == 403
                assert r_deny.json()["status"] == "denied"

        asyncio.run(_scenario())

        assert model_calls == 0
        assert len(list_tasks(engine, tenant_id="local", user_id="user-auto")) == 2
        assert list_tasks(engine, tenant_id="local", user_id="user-approval") == []
        assert list_tasks(engine, tenant_id="local", user_id="user-deny") == []
    finally:
        engine.dispose()
