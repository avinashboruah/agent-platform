"""Unit and API tests for ADR-006 shared skills, per-user isolation, and routing."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from agent_platform.adapters.models.langchain_model import LangChainTaskModel, TaskDraft
from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.skills.router import SkillChoice, SkillSummary
from agent_platform.host.skills.store import SkillCatalogStore
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request

BASE_TIME = datetime(2026, 12, 27, 9, 0, tzinfo=UTC)


def _request(user_id: str, text: str, *, privacy: str = "cloud_allowed") -> Any:
    return bind_host_request(
        ClientInput(
            text=text,
            request_key=f"rk-{user_id}",
            timezone="Asia/Kolkata",
            mode="preview",
        ),
        HostContext(
            tenant_id="local",
            user_id=user_id,
            actor_id=user_id,
            agent_id="life-agent",
            account_id="local",
            session_id="sess-1",
            source="web",
            privacy_policy="cloud_allowed" if privacy == "cloud_allowed" else "local_only",
        ),
        request_id="req_skill",
    )


def test_catalog_persistence_per_user_isolation_and_step3_lock(tmp_path: Path) -> None:
    db_path = tmp_path / "host.db"
    upgrade_schema(db_path)

    # User A enables daily-planning; User B does not.
    engine_1 = create_host_engine(db_path)
    try:
        store_1 = SkillCatalogStore(engine_1)
        items_a = store_1.list_for_user(tenant_id="local", user_id="user-a")
        assert any(item["id"] == "daily-planning" for item in items_a)
        assert all(item["permissions_granted"] == 0 for item in items_a)
        assert all(item["helpers_enabled"] is False for item in items_a)
        store_1.set_enabled(
            tenant_id="local",
            user_id="user-a",
            agent_id="life-agent",
            skill_id="daily-planning",
            enabled=True,
            now=BASE_TIME,
        )
    finally:
        engine_1.dispose()

    # Restart simulation: fresh engine + fresh store reads saved enablement from host.db.
    engine_2 = create_host_engine(db_path)
    try:
        store_2 = SkillCatalogStore(engine_2)
        assert [
            s.skill_id for s in store_2.enabled_summaries(tenant_id="local", user_id="user-a")
        ] == ["daily-planning"]
        assert store_2.enabled_summaries(tenant_id="local", user_id="user-b") == []

        class StubRouter:
            def __init__(self, picked: str | None) -> None:
                self.picked = picked
                self.calls = 0

            def select_skill(self, text: str, enabled_skills: Any) -> str | None:
                del text, enabled_skills
                self.calls += 1
                return self.picked

        # Disabled user skips router completely.
        r_disabled = StubRouter("daily-planning")
        assert (
            store_2.resolve_guidance(
                _request("user-b", "Plan my day"), model=object(), router=r_disabled
            )
            is None
        )
        assert r_disabled.calls == 0

        # Router picking None skips loading SKILL.md.
        r_none = StubRouter(None)
        assert (
            store_2.resolve_guidance(_request("user-a", "Buy milk"), model=object(), router=r_none)
            is None
        )
        assert r_none.calls == 1

        # Step 3 host lock rejects hallucinated, traversal, or other-user skill IDs.
        for bad_id in ("../secret", "unknown-skill", "daily-planning"):
            target_user = "user-b" if bad_id == "daily-planning" else "user-a"
            assert (
                store_2.load_verified_guidance(
                    tenant_id="local",
                    user_id=target_user,
                    agent_id="life-agent",
                    skill_id=bad_id,
                )
                is None
            )

        # Enabled user gets fenced SKILL.md guidance.
        guidance = store_2.resolve_guidance(
            _request("user-a", "Fit my project and workout"),
            model=object(),
            router=StubRouter("daily-planning"),
        )
        assert guidance is not None
        assert '<skill id="daily-planning">' in guidance
        assert "shortfall" in guidance.lower()
    finally:
        engine_2.dispose()


def test_langchain_model_routes_and_injects_fenced_skill_guidance() -> None:
    seen_prompts: list[str] = []

    class FakeStructured:
        def __init__(self, schema: Any) -> None:
            self.schema = schema

        def invoke(self, messages: Any) -> Any:
            seen_prompts.append(str(messages[1][1]))
            if self.schema is SkillChoice:
                return SkillChoice(skill_id="daily-planning")
            return TaskDraft(tasks=["Plan tomorrow"], reply="Here is a realistic draft plan.")

    class FakeRawClient:
        def with_structured_output(self, schema: Any) -> FakeStructured:
            return FakeStructured(schema)

    model = LangChainTaskModel(
        provider_label="Gemini",
        model_name="gemini-3.5-flash-lite",
        api_key="fake-key",
        is_local=False,
        client_factory=lambda **_kw: FakeRawClient(),
    )
    menu = [
        SkillSummary(
            skill_id="daily-planning",
            name="Daily Planning",
            description="Build realistic daily plans.",
            version="1.0.0",
        )
    ]

    # local_only skips cloud skill routing cleanly.
    assert (
        model.select_skill(_request("user-a", "Plan tomorrow", privacy="local_only"), menu) is None
    )
    assert (
        model.select_skill(_request("user-a", "Plan tomorrow", privacy="cloud_allowed"), menu)
        == "daily-planning"
    )
    plan = model.plan(
        _request("user-a", "Plan tomorrow", privacy="cloud_allowed"),
        memory_notes=("Keep 6 PM workout",),
        skill_guidance='<skill id="daily-planning">\nCheck shortfall.\n</skill>',
    )
    assert plan.reply == "Here is a realistic draft plan."
    assert '<skill id="daily-planning">' in seen_prompts[-1]


def test_skills_api_enables_and_disables_per_user(tmp_path: Path) -> None:
    db_path = tmp_path / "host.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    sessions = SessionStore(
        access_tokens={
            "tok-a": AuthenticatedPrincipal("local", "user-a", "user-a", "local", "s-a"),
            "tok-b": AuthenticatedPrincipal("local", "user-b", "user-b", "local", "s-b"),
        }
    )
    app = create_app(
        engine=engine,
        checkpoints_path=tmp_path / "checkpoints.db",
        sessions=sessions,
        allowed_origins=frozenset({"http://testserver"}),
    )
    client = TestClient(app)
    try:
        headers_a = {"Authorization": "Bearer tok-a", "Origin": "http://testserver"}
        headers_b = {"Authorization": "Bearer tok-b", "Origin": "http://testserver"}

        en = client.post("/api/skills/daily-planning/enable", headers=headers_a)
        assert en.status_code == 200
        assert en.json()["enabled_for_agents"] == ["life-agent"]
        assert en.json()["permissions_granted"] == 0

        # User B remains isolated.
        skills_b = client.get("/api/skills", headers=headers_b).json()["skills"]
        dp_b = next(s for s in skills_b if s["id"] == "daily-planning")
        assert dp_b["enabled_for_agents"] == []

        # Non-admin user A can disable their own catalog skill.
        dis = client.post(
            "/api/skills/daily-planning/disable",
            json={"agent_id": "life-agent"},
            headers=headers_a,
        )
        assert dis.status_code == 200
        assert dis.json()["enabled_for_agents"] == []

        # Unknown skill returns 404.
        assert client.post("/api/skills/no-such-skill/enable", headers=headers_a).status_code == 404
    finally:
        engine.dispose()


def test_multi_task_zero_task_and_streaming_progress_events(tmp_path: Path) -> None:
    """Verify 0-task reply, 2-task execution, used_skill pill, and live SSE activity events."""
    import json

    from agent_platform.host.permissions.policy import seed_local_task_policy
    from agent_platform.host.tools.tasks import list_tasks

    db_path = tmp_path / "host.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    with engine.begin() as conn:
        seed_local_task_policy(
            conn,
            tenant_id="local",
            user_id="user-a",
            tasks_create_effect="allow_auto",
            now=BASE_TIME,
        )

    class MultiFakeStructured:
        def __init__(self, schema: Any, mode_box: dict[str, Any]) -> None:
            self.schema = schema
            self.mode_box = mode_box

        def invoke(self, _messages: Any) -> Any:
            if self.schema is SkillChoice:
                return SkillChoice(skill_id="daily-planning")
            return TaskDraft(
                tasks=list(self.mode_box["tasks"]),
                reply="- **Time check:** 30 min shortfall.",
            )

    mode_box: dict[str, Any] = {"tasks": []}

    class MultiFakeRaw:
        def with_structured_output(self, schema: Any) -> MultiFakeStructured:
            return MultiFakeStructured(schema, mode_box)

    model = LangChainTaskModel(
        provider_label="Gemini",
        model_name="gemini-3.5-flash-lite",
        api_key="fake-key",
        is_local=False,
        client_factory=lambda **_kw: MultiFakeRaw(),
    )
    sessions = SessionStore(
        access_tokens={
            "tok-a": AuthenticatedPrincipal("local", "user-a", "user-a", "local", "s-a"),
        }
    )
    app = create_app(
        engine=engine,
        checkpoints_path=cp_path,
        sessions=sessions,
        model=model,
        privacy_policy="cloud_allowed",
        allowed_origins=frozenset({"http://testserver"}),
    )
    client = TestClient(app)
    headers = {"Authorization": "Bearer tok-a", "Origin": "http://testserver"}
    try:
        assert client.post("/api/skills/daily-planning/enable", headers=headers).status_code == 200

        # 1. Pure planning request with 0 tasks -> no DB write, skill badge + SSE steps emitted.
        r_zero = client.post(
            "/api/requests/stream",
            json={
                "version": "1",
                "text": "How should I fit 2h project and 30m job app?",
                "request_key": "stream-zero-1",
                "timezone": "Asia/Kolkata",
                "mode": "execute",
            },
            headers=headers,
        )
        assert r_zero.status_code == 200
        assert "event: activity" in r_zero.text
        assert "Using Daily Planning" in r_zero.text
        assert "event: done" in r_zero.text
        done_line = [
            ln[6:]
            for ln in r_zero.text.splitlines()
            if ln.startswith("data: ") and '"type":"done"' in ln
        ][-1]
        done_payload = json.loads(json.loads(done_line)["payload_json"])
        assert done_payload["used_skill"] == "Daily Planning"
        assert done_payload["result"]["receipts"] == []
        assert list_tasks(engine, tenant_id="local", user_id="user-a") == []

        # 2. Request with 2 distinct tasks -> both saved through host executor.
        mode_box["tasks"] = ["Work on project", "Start job application"]
        r_two = client.post(
            "/api/requests/stream",
            json={
                "version": "1",
                "text": "Add project work and job application",
                "request_key": "stream-two-1",
                "timezone": "Asia/Kolkata",
                "mode": "execute",
            },
            headers=headers,
        )
        assert r_two.status_code == 200
        saved = list_tasks(engine, tenant_id="local", user_id="user-a")
        assert {t.title for t in saved} == {"Work on project", "Start job application"}
    finally:
        engine.dispose()
