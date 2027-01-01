"""Phase I acceptance tests: extracted tasks router parity and sanitized honest-reply counter."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

from agent_platform.adapters.models.scripted import ModelPlan
from agent_platform.agents.life_agent.agent import ensure_honest_reply
from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.metrics import RequestMetricsStore
from agent_platform.host.permissions.policy import set_permission
from agent_platform.host.runtime import run_life_agent_request
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.shared.contracts import ClientInput, HostContext, HostRequest, bind_host_request

BASE_TIME = datetime(2026, 12, 29, 10, 0, tzinfo=UTC)
ORIGIN = "http://localhost:5173"
TOKEN_A = "tok_i_user_a"


def _principal(user_id: str) -> AuthenticatedPrincipal:
    return AuthenticatedPrincipal(
        tenant_id="local",
        user_id=user_id,
        actor_id=user_id,
        account_id="local",
        session_id=f"sess_{user_id}",
    )


def test_honest_reply_correction_counter_is_sanitized_owner_scoped_and_single_counted(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "host.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    metrics = RequestMetricsStore()

    private_reply = "I've added 'PRIVATE_SECRET_TITLE_XYZ' to your list for tomorrow."

    class HallucinatingModel:
        def plan(self, request: HostRequest, *, memory_notes: tuple[str, ...]) -> ModelPlan:
            del request, memory_notes
            return ModelPlan(reply=private_reply, proposal=None)

    try:
        req = bind_host_request(
            ClientInput(
                text="Remind me about my plan",
                request_key="phase-i-hallucinate-1",
                timezone="Asia/Kolkata",
                mode="execute",
            ),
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
            request_id="req_phase_i_1",
        )
        outcome = run_life_agent_request(
            engine=engine,
            checkpoints_path=cp_path,
            request=req,
            model=HallucinatingModel(),
            metrics_store=metrics,
            clock=lambda: BASE_TIME,
        )
        assert "Note: Nothing was saved or scheduled yet." in outcome.result.reply

        summary_a = metrics.summary_for_owner(tenant_id="local", user_id="user-a")
        summary_b = metrics.summary_for_owner(tenant_id="local", user_id="user-b")
        assert summary_a["honest_reply_corrections"] == {"unverified_write_claim": 1}
        assert summary_b["honest_reply_corrections"] == {}
        assert "PRIVATE_SECRET_TITLE_XYZ" not in json.dumps(summary_a)

        # Unknown categories collapse to "other" and standalone call without sink still works.
        metrics.record_reply_correction("unexpected_label", tenant_id="local", user_id="user-a")
        assert metrics.reply_correction_counts(tenant_id="local", user_id="user-a") == {
            "unverified_write_claim": 1,
            "other": 1,
        }
        standalone_checked = ensure_honest_reply(private_reply, has_verified_receipt=False)
        assert "Note: Nothing was saved or scheduled yet." in standalone_checked
    finally:
        engine.dispose()


def test_extracted_tasks_router_preserves_crud_parity_and_body_limits(tmp_path: Path) -> None:
    db_path = tmp_path / "host.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    with engine.begin() as conn:
        set_permission(
            conn,
            tenant_id="local",
            user_id="user-a",
            agent_id="life-agent",
            account_id="local",
            tool_name="tasks.create",
            effect="allow_auto",
            now=BASE_TIME,
        )
    with engine.begin() as conn:
        for tool in ("tasks.update", "tasks.complete", "tasks.delete"):
            set_permission(
                conn,
                tenant_id="local",
                user_id="user-a",
                agent_id="life-agent",
                account_id="local",
                tool_name=tool,
                effect="allow_auto",
                now=BASE_TIME,
            )
    sessions = SessionStore(access_tokens={TOKEN_A: _principal("user-a")})
    app = create_app(
        engine=engine,
        checkpoints_path=cp_path,
        sessions=sessions,
        allowed_origins=frozenset({ORIGIN}),
        clock=lambda: BASE_TIME,
    )
    headers = {"Authorization": f"Bearer {TOKEN_A}", "Origin": ORIGIN}

    async def _exercise() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as ac:
            created = await ac.post(
                "/api/tasks",
                headers=headers,
                json={"title": "Draft notes", "request_key": "task-i-1", "priority": 2},
            )
            assert created.status_code == 200
            task_id = created.json()["task_id"]

            listed = await ac.get("/api/tasks", headers={"Authorization": f"Bearer {TOKEN_A}"})
            assert listed.status_code == 200
            assert len(listed.json()["tasks"]) == 1
            version = listed.json()["tasks"][0]["version"]

            # Bounded JSON enforced on PUT and complete routes.
            huge_put = await ac.put(
                f"/api/tasks/{task_id}",
                headers={**headers, "Content-Type": "application/json"},
                content=json.dumps({"expected_version": version, "notes": "x" * 20_000}),
            )
            assert huge_put.status_code == 413

            updated = await ac.put(
                f"/api/tasks/{task_id}",
                headers=headers,
                json={"expected_version": version, "title": "Draft final notes"},
            )
            assert updated.status_code == 200
            assert updated.json()["title"] == "Draft final notes"
            version = updated.json()["version"]

            huge_complete = await ac.post(
                f"/api/tasks/{task_id}/complete",
                headers={**headers, "Content-Type": "application/json"},
                content=json.dumps({"expected_version": version, "pad": "y" * 5_000}),
            )
            assert huge_complete.status_code == 413

            done = await ac.post(
                f"/api/tasks/{task_id}/complete",
                headers=headers,
                json={"expected_version": version},
            )
            assert done.status_code == 200
            assert done.json()["status"] == "completed"
            version = done.json()["version"]

            unconfirmed = await ac.delete(
                f"/api/tasks/{task_id}?expected_version={version}",
                headers=headers,
            )
            assert unconfirmed.status_code == 400

            deleted = await ac.delete(
                f"/api/tasks/{task_id}?expected_version={version}&confirmed=true",
                headers=headers,
            )
            assert deleted.status_code == 200
            assert deleted.json()["deleted"] is True

    try:
        asyncio.run(_exercise())
    finally:
        engine.dispose()
