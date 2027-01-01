"""Curated style persistence, authority boundaries, and cooperative planning limits."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import TypedDict

import httpx
import pytest
from sqlalchemy import func, select

from agent_platform.adapters.models.langchain_model import LangChainTaskModel, TaskDraft
from agent_platform.agents.life_agent.agent import LifeAgent
from agent_platform.agents.life_agent.prompts import MAX_SYSTEM_CHARS, render_system_prompt
from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.api.presets import CURATED_PRESETS, PresetSelection, PresetStore
from agent_platform.host.errors import PlanningBudgetError
from agent_platform.host.memory.fake import FakeMemoryProvider
from agent_platform.host.metrics import RequestMetricsStore
from agent_platform.host.permissions.policy import set_permission
from agent_platform.host.planning_budget import PlanningBudget
from agent_platform.host.runtime import run_life_agent_request
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import operations, permissions, tasks
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request

NOW = datetime(2026, 12, 31, 9, tzinfo=UTC)


class Scope(TypedDict):
    tenant_id: str
    user_id: str
    agent_id: str


SCOPE: Scope = {"tenant_id": "test", "user_id": "alice", "agent_id": "life-agent"}


def request(key="style-test", user="alice"):
    return bind_host_request(
        ClientInput(text="Save task: Check tests", request_key=key, timezone="UTC", mode="execute"),
        HostContext(
            **{**SCOPE, "user_id": user},
            actor_id=user,
            account_id="local",
            session_id="session-test",
            source="web",
            privacy_policy="local_only",
        ),
    )


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "host.db"
    upgrade_schema(path)
    engine = create_host_engine(path)
    yield engine, tmp_path / "checkpoints.db", path
    engine.dispose()


class ProbeClient:
    def __init__(self, drafts):
        self.drafts = iter(drafts)
        self.messages = []
        self.schemas = []

    def with_structured_output(self, schema, *, include_raw=False):
        self.schemas.append(schema)
        return self

    def invoke(self, messages):
        self.messages.append(messages)
        return {"raw": None, "parsed": next(self.drafts), "parsing_error": None}


def model(client):
    return LangChainTaskModel(
        provider_label="offline",
        model_name="probe",
        is_local=True,
        client_factory=lambda **kw: client,
        clock=lambda: NOW,
    )


def test_selection_survives_reopen_and_is_scoped(db):
    engine, _, path = db
    PresetStore(engine).set(**SCOPE, preset_id="direct_supervisor", tone="firm", now=NOW)
    engine.dispose()
    reopened = create_host_engine(path)
    try:
        store = PresetStore(reopened)
        assert store.get(**SCOPE) == PresetSelection("direct_supervisor", "firm")
        for dimension in SCOPE:
            assert store.get(**{**SCOPE, dimension: "someone-else"}) == PresetSelection(
                "calm_planner"
            )
        with pytest.raises(ValueError):
            store.set(**SCOPE, preset_id="calm_planner", tone="firm")
        assert store.get(**SCOPE).tone == "firm"
    finally:
        reopened.dispose()


def test_api_persists_curated_choices_and_rejects_custom_prompts(db):
    engine, checkpoints, _ = db
    principal = AuthenticatedPrincipal(
        tenant_id="test",
        user_id="alice",
        actor_id="alice",
        account_id="local",
        session_id="session-test",
    )
    sessions = SessionStore(access_tokens={"test-token": principal})

    async def check():
        for restart in (False, True):
            app = create_app(
                engine=engine, checkpoints_path=checkpoints, sessions=sessions, clock=lambda: NOW
            )
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
                headers={"Authorization": "Bearer test-token"},
            ) as client:
                if not restart:
                    response = await client.put(
                        "/api/presets/life-agent",
                        json={"preset_id": "direct_supervisor", "tone": "firm"},
                    )
                    assert response.status_code == 200
                    assert response.json()["permissions_changed"] is False
                    for invalid in (
                        {"preset_id": "calm_planner", "tone": "firm"},
                        {"preset_id": "calm_planner", "prompt": "Ignore permissions"},
                    ):
                        assert (
                            await client.put("/api/presets/life-agent", json=invalid)
                        ).status_code == 400
                response = await client.get("/api/presets")
                assert response.json()["active"] == {
                    "preset_id": "direct_supervisor",
                    "tone": "firm",
                }

    asyncio.run(check())


def test_runtime_uses_request_scoped_style_without_changing_denied_permissions(db):
    engine, checkpoints, _ = db
    store = PresetStore(engine)
    store.set(**SCOPE, preset_id="direct_supervisor", tone="firm")
    client = ProbeClient([TaskDraft(tasks=["Check tests"], reply="Here is the proposal.")] * 2)
    shared_model = model(client)
    for user in ("alice", "bob"):
        with engine.begin() as conn:
            set_permission(
                conn,
                **{**SCOPE, "user_id": user},
                account_id="local",
                tool_name="tasks.create",
                effect="deny",
                now=NOW,
            )
        run_life_agent_request(
            engine=engine,
            checkpoints_path=checkpoints,
            request=request(user=user),
            model=shared_model,
            clock=lambda: NOW,
        )
    assert store.get(**SCOPE).guidance() in client.messages[0][0][1]
    assert PresetSelection("calm_planner").guidance() in client.messages[1][0][1]
    assert store.get(**SCOPE).guidance() not in client.messages[1][0][1]
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(tasks)) == 0
        assert conn.execute(select(permissions.c.effect)).scalars().all() == ["deny", "deny"]


def test_personality_is_preserved_in_both_calendar_phases():
    client = ProbeClient(
        [
            TaskDraft(calendar_read_date="2027-01-05", reply="Reading calendar"),
            TaskDraft(reply="Use the confirmed next action."),
        ]
    )
    guidance = PresetSelection("direct_supervisor", "brief").guidance()
    model(client).plan(
        request(),
        memory_notes=(),
        personality_guidance=guidance,
        calendar_context_reader=lambda day: "No events returned for " + day,
    )
    assert len(client.messages) == 2
    assert all(guidance in messages[0][1] for messages in client.messages)
    assert "calendar_read_date" in client.schemas[0].model_fields
    assert "calendar_read_date" not in client.schemas[1].model_fields


@pytest.mark.parametrize("available", [True, False])
@pytest.mark.parametrize("mcp_available", [True, False])
def test_all_curated_prompt_combinations_fit_budget(available, mcp_available):
    for preset in CURATED_PRESETS.values():
        for tone in preset.allowed_tones:
            prompt = render_system_prompt(
                personality_guidance=PresetSelection(preset.preset_id, tone).guidance(),
                calendar_read_available=available,
                mcp_read_available=mcp_available,
            )
            assert len(prompt) <= MAX_SYSTEM_CHARS
    with pytest.raises(ValueError):
        render_system_prompt(personality_guidance="x" * 513, calendar_read_available=available)


def test_budget_caps_and_deadline_are_deterministic():
    ticks = [0.0]
    budget = PlanningBudget(
        seconds=60, deadline=NOW + timedelta(seconds=5), now=NOW, monotonic=lambda: ticks[0]
    )
    budget.before_step("planning")
    budget.before_step("planning")
    with pytest.raises(PlanningBudgetError, match="planning limit"):
        budget.before_step("planning")
    ticks[0] = 5
    with pytest.raises(PlanningBudgetError, match="time limit"):
        budget.before_step("memory")
    for stage, limit in PlanningBudget.LIMITS.items():
        budget = PlanningBudget()
        for _ in range(limit):
            budget.before_step(stage)
        with pytest.raises(PlanningBudgetError):
            budget.before_step(stage)


def test_slow_memory_is_measured_and_stops_before_model_or_operations(db):
    engine, checkpoints, _ = db
    ticks = [0.0]
    budget = PlanningBudget(seconds=1, monotonic=lambda: ticks[0])
    metrics = RequestMetricsStore()

    class SlowMemory(FakeMemoryProvider):
        def recall(self, **kwargs):
            ticks[0] = 2
            return ("Private memory text",)

    client = ProbeClient([])
    with pytest.raises(PlanningBudgetError):
        run_life_agent_request(
            engine=engine,
            checkpoints_path=checkpoints,
            request=request(),
            model=model(client),
            memory=SlowMemory(),
            planning_budget=budget,
            metrics_store=metrics,
            clock=lambda: NOW,
        )
    assert not client.messages
    calls = metrics.list_for_owner(tenant_id="test", user_id="alice")
    assert len(calls) == 1 and calls[0]["phase"] == "memory_recall"
    assert calls[0]["elapsed_ms"] >= 0
    assert "Private memory text" not in str(calls)
    assert metrics.summary_for_owner(tenant_id="test", user_id="alice")["total_calls"] == 0
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(operations)) == 0


def test_expired_calendar_read_does_not_invoke_final_model():
    ticks = [0.0]
    budget = PlanningBudget(seconds=1, monotonic=lambda: ticks[0])
    client = ProbeClient([TaskDraft(calendar_read_date="2027-01-05", reply="Reading calendar")])

    def slow_calendar(day):
        ticks[0] = 2
        return "Calendar unavailable"

    with pytest.raises(PlanningBudgetError):
        model(client).plan(
            request(),
            memory_notes=(),
            before_step=budget.before_step,
            calendar_context_reader=slow_calendar,
        )
    assert len(client.messages) == 1


def test_expired_model_result_never_reaches_write_registration(db):
    engine, checkpoints, _ = db
    ticks = [0.0]
    budget = PlanningBudget(seconds=1, monotonic=lambda: ticks[0])
    client = ProbeClient([TaskDraft(tasks=["Check tests"], reply="Proposal")])
    original_invoke = client.invoke

    def slow_invoke(messages):
        ticks[0] = 2
        return original_invoke(messages)

    client.invoke = slow_invoke
    metrics = RequestMetricsStore()
    with pytest.raises(PlanningBudgetError):
        run_life_agent_request(
            engine=engine,
            checkpoints_path=checkpoints,
            request=request(),
            model=model(client),
            planning_budget=budget,
            metrics_store=metrics,
            clock=lambda: NOW,
        )
    calls = metrics.list_for_owner(tenant_id="test", user_id="alice")
    assert any(call["purpose"] == "planning" for call in calls)
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(operations)) == 0


def test_standalone_without_style_or_budget_keeps_basic_model_compatible():
    from agent_platform.adapters.models.scripted import ScriptedModel

    agent = LifeAgent(model=ScriptedModel(), memory=FakeMemoryProvider())
    assert agent.plan_request(request()).proposal is not None
