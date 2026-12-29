"""Unit & runtime tests for Gemini Decision 2 choice gating, reminders, and honesty checks."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from agent_platform.adapters.models.gemini_decision import GeminiDecisionRouter
from agent_platform.adapters.models.langchain_model import (
    LangChainTaskModel,
    ReminderDraft,
    TaskDraft,
)
from agent_platform.agents.life_agent.agent import ensure_honest_reply
from agent_platform.host.permissions.policy import evaluate_policy, seed_local_task_policy
from agent_platform.host.runtime import run_life_agent_request
from agent_platform.host.scheduler.reminders import list_reminders
from agent_platform.host.skills.router import SkillSummary
from agent_platform.host.skills.store import SkillCatalogStore
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import approvals
from agent_platform.host.tools.tasks import list_tasks
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request

BASE_TIME = datetime(2026, 12, 28, 4, 0, tzinfo=UTC)  # 09:30 IST


def _req(text: str, key: str, *, privacy: str = "cloud_allowed", source: str = "web") -> Any:
    return bind_host_request(
        ClientInput(text=text, request_key=key, timezone="Asia/Kolkata", mode="execute"),
        HostContext(
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            agent_id="life-agent",
            account_id="local",
            session_id="sess-d",
            source=source,  # type: ignore[arg-type]
            privacy_policy="cloud_allowed" if privacy == "cloud_allowed" else "local_only",
        ),
        request_id=f"req_{key}",
    )


def test_decision_router_uses_choice_intent_and_blocks_local_only() -> None:
    calls = 0
    seen_payloads: list[dict[str, Any]] = []

    def fake_post(_url: str, payload: dict[str, Any], _headers: dict[str, str]) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        seen_payloads.append(payload)
        return {
            "answers": {
                "skill": {"choice": "not-in-menu", "probabilities": {"not-in-menu": 0.99}},
                "action_intent": {
                    "choice": "create_reminder",
                    "probabilities": {"create_reminder": 0.94},
                },
            }
        }

    router = GeminiDecisionRouter(api_key="fake-key-abc", post_json=fake_post)
    menu = [
        SkillSummary("daily-planning", "Daily Planning", "Build daily plans.", "1.0.0"),
    ]

    # Strictly blocked under local_only.
    out_local = router.decide(text="Add milk", enabled_skills=menu, privacy_policy="local_only")
    assert calls == 0
    assert out_local.action_intent is None
    assert out_local.allow_auto_tasks is None
    assert out_local.allow_auto_reminders is None

    # Blocks hallucinated skill ID; enables reminder auto-exec while holding stray tasks back.
    out_cloud = router.decide(
        text="Remind me to check my PR at 9:50 AM",
        enabled_skills=menu,
        privacy_policy="cloud_allowed",
    )
    assert calls == 1
    assert set(seen_payloads[0]["questions"]["action_intent"]["criteria"].keys()) == {
        "save_task",
        "create_reminder",
        "both",
        "none",
    }
    assert out_cloud.skill_id is None
    assert out_cloud.action_intent == "create_reminder"
    assert out_cloud.allow_auto_tasks is False
    assert out_cloud.allow_auto_reminders is True


def test_decision_router_fails_safe_on_network_error() -> None:
    def broken_post(
        _url: str, _payload: dict[str, Any], _headers: dict[str, str]
    ) -> dict[str, Any]:
        raise OSError("connection refused key=secret-xyz")

    router = GeminiDecisionRouter(api_key="secret-xyz", post_json=broken_post)
    outcome = router.decide(text="Add milk", enabled_skills=[], privacy_policy="cloud_allowed")
    assert outcome.skill_id is None
    assert outcome.allow_auto_tasks is None
    assert outcome.allow_auto_reminders is None


def test_host_reality_check_flags_false_confirmation_claims() -> None:
    hallucinated = "I have queued that reminder for 9:50 AM so you can check your PR on time."
    flagged = ensure_honest_reply(hallucinated, has_verified_receipt=False)
    assert "Note: Nothing was saved or scheduled yet." in flagged

    # Does not duplicate the note or trigger when verified receipt exists.
    assert ensure_honest_reply(flagged, has_verified_receipt=False) == flagged
    assert ensure_honest_reply(hallucinated, has_verified_receipt=True) == hallucinated

    honest_plan = "Here is a quick plan: work from 9 to 10:30, then apply."
    assert ensure_honest_reply(honest_plan, has_verified_receipt=False) == honest_plan


def test_decision_gate_tasks_reminders_and_honesty_end_to_end(tmp_path: Path) -> None:
    db_path = tmp_path / "host.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)

    draft_box: dict[str, TaskDraft] = {
        "draft": TaskDraft(
            tasks=["Work on project", "Start job application"],
            reply="You're 30 min short for 9-11 AM.",
        )
    }

    class FakeStructured:
        def invoke(self, _messages: Any) -> Any:
            return draft_box["draft"]

    class FakeRaw:
        def with_structured_output(self, _schema: Any) -> FakeStructured:
            return FakeStructured()

    model = LangChainTaskModel(
        provider_label="Gemini",
        model_name="gemini-3.5-flash-lite",
        api_key="fake-key",
        is_local=False,
        clock=lambda: BASE_TIME,
        client_factory=lambda **_kw: FakeRaw(),
    )

    decision_box: dict[str, Any] = {"skill": "daily-planning", "intent": "none", "prob": 0.96}

    def fake_decision(
        _url: str, _payload: dict[str, Any], _headers: dict[str, str]
    ) -> dict[str, Any]:
        return {
            "answers": {
                "skill": {
                    "choice": decision_box["skill"],
                    "probabilities": {str(decision_box["skill"]): 0.96},
                },
                "action_intent": {
                    "choice": decision_box["intent"],
                    "probabilities": {str(decision_box["intent"]): float(decision_box["prob"])},
                },
            }
        }

    decision_router = GeminiDecisionRouter(api_key="fake-key", post_json=fake_decision)
    try:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="allow_auto",
                now=BASE_TIME,
            )
            # Indirect/external sources must downgrade reminders.create to needs_approval.
            assert (
                evaluate_policy(
                    conn,
                    tenant_id="local",
                    user_id="user-a",
                    agent_id="life-agent",
                    account_id="local",
                    tool_name="reminders.create",
                    sources=("email",),
                    request_source="web",
                )
                == "needs_approval"
            )
        store = SkillCatalogStore(engine)
        store.set_enabled(
            tenant_id="local",
            user_id="user-a",
            agent_id="life-agent",
            skill_id="daily-planning",
            enabled=True,
            now=BASE_TIME,
        )

        # 1. Planning question (intent=none) -> 0 tasks saved, returned as suggested_tasks.
        q_out = run_life_agent_request(
            engine=engine,
            checkpoints_path=cp_path,
            request=_req("How do I fit my project and job app tomorrow?", "plan-q-1"),
            model=model,
            skill_store=store,
            decision_router=decision_router,
            clock=lambda: BASE_TIME,
        )
        assert q_out.used_skill == "Daily Planning"
        assert q_out.result.receipts == ()
        assert q_out.suggested_tasks == ("Work on project", "Start job application")
        assert list_tasks(engine, tenant_id="local", user_id="user-a") == []

        # 2. Real reminder creation + stray task held back as suggestion.
        decision_box["skill"] = "none"
        decision_box["intent"] = "create_reminder"
        decision_box["prob"] = 0.95
        draft_box["draft"] = TaskDraft(
            tasks=["Stray task"],
            reminders=[
                ReminderDraft(
                    title="Check my PR",
                    scheduled_for="2026-12-28T09:50:00+05:30",
                    recurrence="once",
                ),
                ReminderDraft(
                    title="Bad naive reminder",
                    scheduled_for="2026-12-28T09:50:00",  # missing tzinfo -> safely dropped
                    recurrence="once",
                ),
            ],
            reply="Reminder for 9:50 AM is ready.",
        )
        rem_out = run_life_agent_request(
            engine=engine,
            checkpoints_path=cp_path,
            request=_req("remind me to check my PR at 9:50 AM", "rem-1"),
            model=model,
            skill_store=store,
            decision_router=decision_router,
            clock=lambda: BASE_TIME,
        )
        assert len(rem_out.result.receipts) == 1
        assert rem_out.result.receipts[0].state == "verified"
        assert rem_out.result.receipts[0].reason == "reminder_created"
        assert rem_out.suggested_tasks == ("Stray task",)
        saved_rems = list_reminders(engine, tenant_id="local", user_id="user-a")
        assert len(saved_rems) == 1
        assert saved_rems[0].title == "Check my PR"
        assert saved_rems[0].local_time == "09:50"
        assert list_tasks(engine, tenant_id="local", user_id="user-a") == []

        # 3. Hallucinated confirmation with 0 proposals triggers host reality check.
        decision_box["intent"] = "none"
        draft_box["draft"] = TaskDraft(
            tasks=[],
            reminders=[],
            reply="I have queued that reminder for 9:50 AM so you can check your PR on time.",
        )
        lie_out = run_life_agent_request(
            engine=engine,
            checkpoints_path=cp_path,
            request=_req("maybe remind me later", "lie-1"),
            model=model,
            skill_store=store,
            decision_router=decision_router,
            clock=lambda: BASE_TIME,
        )
        assert lie_out.result.receipts == ()
        assert "Note: Nothing was saved or scheduled yet." in lie_out.result.reply

        # 4. Explicit task command (intent=save_task) -> both saved, replay returns BOTH receipts.
        decision_box["intent"] = "save_task"
        decision_box["prob"] = 0.98
        draft_box["draft"] = TaskDraft(
            tasks=["Work on project", "Start job application"],
            reminders=[],
            reply="Got it.",
        )
        save_out = run_life_agent_request(
            engine=engine,
            checkpoints_path=cp_path,
            request=_req("Add project and job application", "save-cmd-1"),
            model=model,
            skill_store=store,
            decision_router=decision_router,
            clock=lambda: BASE_TIME,
        )
        assert len(save_out.result.receipts) == 2
        assert len(list_tasks(engine, tenant_id="local", user_id="user-a")) == 2

        replay = run_life_agent_request(
            engine=engine,
            checkpoints_path=cp_path,
            request=_req("Add project and job application", "save-cmd-1"),
            model=model,
            skill_store=store,
            decision_router=decision_router,
            clock=lambda: BASE_TIME,
        )
        assert replay.replayed is True
        assert len(replay.result.receipts) == 2

        # 5. Under needs_approval, BOTH task 1 and task 2 get staged as pending.
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-b",
                tasks_create_effect="needs_approval",
                now=BASE_TIME,
            )
        req_b = bind_host_request(
            ClientInput(
                text="Add two tasks",
                request_key="pause-two-1",
                timezone="Asia/Kolkata",
                mode="execute",
            ),
            HostContext(
                tenant_id="local",
                user_id="user-b",
                actor_id="user-b",
                agent_id="life-agent",
                account_id="local",
                session_id="sess-b",
                source="web",
                privacy_policy="cloud_allowed",
            ),
            request_id="req_b_two",
        )
        paused = run_life_agent_request(
            engine=engine,
            checkpoints_path=cp_path,
            request=req_b,
            model=model,
            decision_router=decision_router,
            clock=lambda: BASE_TIME,
        )
        assert paused.result.status == "awaiting_approval"
        assert len(paused.result.proposals) == 2
        with engine.connect() as conn:
            pending_count = conn.execute(
                select(func.count())
                .select_from(approvals)
                .where(approvals.c.user_id == "user-b", approvals.c.decision == "pending")
            ).scalar_one()
        assert pending_count == 2
        assert list_tasks(engine, tenant_id="local", user_id="user-b") == []
    finally:
        engine.dispose()
