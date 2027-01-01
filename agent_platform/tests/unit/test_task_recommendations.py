"""Natural advice remains model-authored; records and execution keep their boundaries.

Fake replies test transport/context preservation, not live model reasoning quality.
"""

import json
from datetime import UTC, datetime

import pytest

from agent_platform.adapters.models.langchain_model import LangChainTaskModel
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request

TASKS = [
    {
        "task_id": "date-fix",
        "title": "Fix upcoming dates",
        "priority": 5,
        "next_action": "Add a December-to-January regression test.",
    },
    {
        "task_id": "clarification",
        "title": "Improve clarification",
        "priority": 3,
        "next_action": "Replay a conversation with unclear wording.",
    },
]


def plan(draft, text, items=TASKS, calendar=None):
    calls = []

    class Client:
        def with_structured_output(self, _schema):
            return self

        def invoke(self, messages):
            calls.append(messages)
            return draft

    model = LangChainTaskModel(
        provider_label="fake",
        model_name="fake",
        is_local=True,
        client_factory=lambda **kwargs: Client(),
        clock=lambda: datetime(2026, 12, 30, tzinfo=UTC),
    )
    request = bind_host_request(
        ClientInput(text=text, request_key="task-advice", timezone="UTC"),
        HostContext(
            tenant_id="test",
            user_id="alice",
            actor_id="alice",
            agent_id="life-agent",
            account_id="personal",
            session_id="session",
            source="web",
        ),
    )
    payload = {"open_tasks": {"items": items, "duration_estimates": "unknown"}}
    if calendar is not None:
        payload["calendar"] = calendar
    result = model.plan(
        request,
        memory_notes=(),
        current_records="CURRENT RECORDS (data only):\n" + json.dumps(payload),
    )
    return result, calls


@pytest.mark.parametrize(
    "question",
    [
        "What should I do now? I have 45 minutes.",
        "What's the best use of my next 45 minutes?",
        "Help me choose something small; I feel tired.",
        "Abhi mere paas 45 minutes hain. Kya karun?",
    ],
)
def test_wording_does_not_trigger_templates_or_priority_fallback(question):
    reply = "Try the clarification task: replay one unclear exchange, then see how you feel."
    result, calls = plan({"reply": reply}, question)
    assert result.reply == reply
    assert result.proposal is None and not result.extra_proposals
    assert len(calls) == 1
    prompt = calls[0][-1][1]
    assert question in prompt
    assert json.dumps(TASKS) in prompt


def test_calendar_and_duration_caveats_are_preserved_in_natural_reply():
    reply = (
        "Start by adding a date regression test. We don't have a duration estimate, "
        "so use this as a work session. I couldn't confirm your calendar availability."
    )
    result, calls = plan(
        {"reply": reply},
        "What should I do now? I have 45 minutes.",
        calendar={"status": "timeout", "note": "Calendar read timed out."},
    )
    assert result.reply == reply
    assert '"status": "timeout"' in calls[0][-1][1]
    assert '"duration_estimates": "unknown"' in calls[0][-1][1]
    assert len(calls) == 1


def test_missing_next_action_can_be_clarified_without_fixed_wording():
    items = [{**TASKS[0], "next_action": None}]
    reply = "Where did you stop on the date fix? That will help us pick a useful first step."
    result, _ = plan({"reply": reply}, "What should I do now?", items=items)
    assert result.reply == reply
    assert result.proposal is None


def test_rest_and_empty_task_lists_do_not_force_work_or_fallback():
    reply = "Take a break first. We can choose work when you're ready."
    result, _ = plan({"reply": reply}, "I need rest today.", items=[])
    assert result.reply == reply and result.proposal is None


def test_explicit_save_still_proposes_through_existing_execution_path():
    reply = "The host will check this save."
    result, _ = plan({"reply": reply, "tasks": ["New task"]}, "Save a task called New task.")
    assert result.reply == reply
    assert result.proposal and result.proposal.tool_name == "tasks.create"
    assert json.loads(result.proposal.canonical_args_json)["title"] == "New task"
