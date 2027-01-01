"""Phase D acceptance tests: bounded current-record context, calendar gates, and isolation."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from agent_platform.adapters.models.langchain_model import LangChainTaskModel, TaskDraft
from agent_platform.agents.life_agent.context import (
    MAX_MEMORY_NOTES,
    SUPPLEMENTAL_CONTEXT_MAX_CHARS,
    bound_supplemental_context,
)
from agent_platform.host.context.assembler import (
    MAX_ACTIVE_REMINDERS,
    MAX_CALENDAR_EVENTS,
    MAX_OPEN_TASKS,
    CalendarReadResult,
    HostContextAssembler,
)
from agent_platform.host.operations.service import register_request_operation
from agent_platform.host.permissions.policy import seed_local_task_policy
from agent_platform.host.runtime import run_life_agent_request
from agent_platform.host.scheduler.reminders import create_reminder
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.tools.executor import execute_operation
from agent_platform.shared.contracts import (
    ClientInput,
    HostContext,
    ProposedAction,
    bind_host_request,
)

BASE_TIME = datetime(2026, 12, 29, 8, 30, tzinfo=UTC)  # 14:00 IST


def _req(
    text: str,
    key: str,
    *,
    privacy: str = "cloud_allowed",
    timezone: str = "Asia/Kolkata",
) -> Any:
    return bind_host_request(
        ClientInput(text=text, request_key=key, timezone=timezone, mode="preview"),
        HostContext(
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            agent_id="life-agent",
            account_id="local",
            session_id="sess-d",
            source="web",
            privacy_policy="cloud_allowed" if privacy == "cloud_allowed" else "local_only",
        ),
        request_id=f"req_{key}",
    )


def _create_task(
    engine: Any, title: str, key: str, *, priority: int = 1, next_action: str | None = None
) -> None:
    req = bind_host_request(
        ClientInput(text=title, request_key=key, timezone="Asia/Kolkata", mode="execute"),
        HostContext(
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            agent_id="life-agent",
            account_id="local",
            session_id="sess-seed",
            source="web",
            privacy_policy="local_only",
        ),
        request_id=f"req_{key}",
    )
    args: dict[str, Any] = {"title": title, "timezone": "Asia/Kolkata", "priority": priority}
    if next_action is not None:
        args["next_action"] = next_action
    proposal = ProposedAction.from_args(
        operation_id="op_hint",
        revision=1,
        tool_name="tasks.create",
        provider="local",
        account_id="local",
        sources=("user",),
        args=args,
    )
    reg = register_request_operation(engine, req, proposal, now=BASE_TIME)
    execute_operation(
        engine,
        tenant_id="local",
        user_id="user-a",
        operation_id=reg.operation.operation_id,
        expected_revision=reg.operation.revision,
        now=BASE_TIME,
    )


def test_assembler_caps_records_handles_calendar_states_and_privacy(tmp_path: Path) -> None:
    db_path = tmp_path / "host.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    cal_calls = 0

    try:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="allow_auto",
                now=BASE_TIME,
            )

        # Seed >10 tasks and >5 reminders to verify hard caps and ordering.
        for i in range(12):
            _create_task(
                engine,
                f"Task {i}",
                f"seed-t-{i}",
                priority=5 if i == 11 else 1,
                next_action="Update experience section" if i == 11 else None,
            )
        for i in range(7):
            create_reminder(
                engine,
                tenant_id="local",
                user_id="user-a",
                account_id="local",
                title=f"Reminder {i}",
                message=f"Reminder {i}",
                timezone="Asia/Kolkata",
                scheduled_for=BASE_TIME + timedelta(hours=i + 1),
                now=BASE_TIME,
            )

        def fake_cal(_req: Any, target_date: str, tz_name: str) -> CalendarReadResult:
            nonlocal cal_calls
            assert (_req.tenant_id, _req.user_id, _req.account_id) == ("local", "user-a", "local")
            cal_calls += 1
            events = [
                {
                    "summary": "Cancelled standup",
                    "start": f"{target_date}T14:15:00+05:30",
                    "end": f"{target_date}T14:30:00+05:30",
                    "status": "cancelled",
                },
                {
                    "summary": "Company Holiday",
                    "start": target_date,
                    "end": target_date,
                },
                {
                    "summary": "Team sync",
                    "start": f"{target_date}T14:45:00+05:30",
                    "end": f"{target_date}T15:15:00+05:30",
                },
            ] + [
                {
                    "summary": f"Extra {i}",
                    "start": f"{target_date}T16:{i:02d}:00+05:30",
                    "end": f"{target_date}T16:{i + 1:02d}:00+05:30",
                }
                for i in range(13)
            ]
            return CalendarReadResult(
                status="ok",
                date=target_date,
                timezone=tz_name,
                events=tuple(events),
            )

        assembler = HostContextAssembler(
            engine=engine, calendar_fetcher=fake_cal, clock=lambda: BASE_TIME
        )

        # 1. Non-scheduling query skips calendar fetch entirely.
        plain_ctx = assembler.build_records_context(_req("Write a poem", "q-poem"))
        assert plain_ctx is not None
        assert cal_calls == 0
        plain_json = json.loads(plain_ctx.split("\n", 1)[1])
        assert len(plain_json["open_tasks"]["items"]) == MAX_OPEN_TASKS
        assert plain_json["open_tasks"]["truncated"] is True
        task_items = plain_json["open_tasks"]["items"]
        assert len({item["task_id"] for item in task_items}) == MAX_OPEN_TASKS
        assert all(item["task_id"].startswith("task_") for item in task_items)
        assert plain_json["open_tasks"]["duration_estimates"] == "unknown"
        # Highest priority task comes first with real next_action; others stay None.
        assert plain_json["open_tasks"]["items"][0]["title"] == "Task 11"
        assert plain_json["open_tasks"]["items"][0]["next_action"] == "Update experience section"
        assert plain_json["open_tasks"]["items"][1]["next_action"] is None
        assert len(plain_json["upcoming_reminders"]["items"]) == MAX_ACTIVE_REMINDERS
        assert plain_json["upcoming_reminders"]["truncated"] is True
        assert plain_json["calendar"]["status"] == "not_requested"

        invalid_ctx = assembler.build_records_context(
            _req("Continue planning", "q-invalid"), calendar_date="2027-02-30"
        )
        assert invalid_ctx is not None
        assert json.loads(invalid_ctx.split("\n", 1)[1])["calendar"]["status"] == "date_unclear"
        assert cal_calls == 0

        # 2. Private local_only query NEVER calls cloud calendar fetcher.
        priv_ctx = assembler.build_records_context(
            _req("What should I do now? I have 45 minutes.", "q-priv", privacy="local_only"),
            calendar_date="2026-12-30",
        )
        assert cal_calls == 0
        assert priv_ctx is not None
        priv_json = json.loads(priv_ctx.split("\n", 1)[1])
        assert priv_json["calendar"]["status"] == "blocked_by_privacy"

        # 3. Scheduling query with timezone alias (Asia/Calcutta) filters cancelled,
        # marks all-day, and flags partial when >12 events exist.
        cal_ctx = assembler.build_records_context(
            _req(
                "What should I do now? I have 45 minutes.",
                "q-cal",
                privacy="cloud_allowed",
                timezone="Asia/Calcutta",
            ),
            calendar_date="2026-12-30",
        )
        assert cal_calls == 1
        assert cal_ctx is not None
        cal_json = json.loads(cal_ctx.split("\n", 1)[1])
        assert cal_json["calendar"]["status"] == "partial"
        assert len(cal_json["calendar"]["events"]) == MAX_CALENDAR_EVENTS
        summaries = [e["summary"] for e in cal_json["calendar"]["events"]]
        assert "Cancelled standup" not in summaries
        assert "Company Holiday" in summaries
        holiday = next(
            e for e in cal_json["calendar"]["events"] if e["summary"] == "Company Holiday"
        )
        assert holiday["all_day"] is True

        # 4. Calendar error is isolated — tasks & reminders survive with honest status.
        def broken_cal(_req: Any, _d: str, _tz: str) -> CalendarReadResult:
            raise TimeoutError("calendar hung")

        err_assembler = HostContextAssembler(
            engine=engine, calendar_fetcher=broken_cal, clock=lambda: BASE_TIME
        )
        err_ctx = err_assembler.build_records_context(
            _req("Am I free tomorrow?", "q-err"), calendar_date="2026-12-31"
        )
        assert err_ctx is not None
        err_json = json.loads(err_ctx.split("\n", 1)[1])
        assert err_json["calendar"]["status"] == "timeout"
        assert len(err_json["open_tasks"]["items"]) == MAX_OPEN_TASKS
        assert len(err_json["upcoming_reminders"]["items"]) == MAX_ACTIVE_REMINDERS

        # 5. End-to-end runtime passes CURRENT RECORDS into LangChainTaskModel prompt.
        seen_prompts: list[str] = []

        class CapturingStructured:
            def invoke(self, messages: Any) -> Any:
                seen_prompts.append(messages[-1][1])
                if len(seen_prompts) == 1:
                    return TaskDraft(reply="Read first.", calendar_read_date="2026-12-30")
                return TaskDraft(tasks=[], reminders=[], reply="Work on Task 11 now.")

        class FakeRaw:
            def with_structured_output(self, _schema: Any) -> CapturingStructured:
                return CapturingStructured()

        model = LangChainTaskModel(
            provider_label="Gemini",
            model_name="gemini-3.5-flash-lite",
            api_key="fake-key",
            is_local=False,
            clock=lambda: BASE_TIME,
            client_factory=lambda **_kw: FakeRaw(),
        )
        run_life_agent_request(
            engine=engine,
            checkpoints_path=cp_path,
            request=_req("What should I do now?", "q-e2e"),
            model=model,
            context_assembler=assembler,
            clock=lambda: BASE_TIME,
        )
        assert len(seen_prompts) == 2
        assert "CURRENT RECORDS" in seen_prompts[0]
        assert "Task 11" in seen_prompts[0]
        assert "Team sync" in seen_prompts[-1]
    finally:
        engine.dispose()


def test_memory_notes_capped_and_combined_budget_respected() -> None:
    many_notes = [f"Memory note {i}" for i in range(10)]
    p, rec, notes, h, s = bound_supplemental_context(
        profile_context="Profile",
        current_records="Records",
        memory_notes=many_notes,
        history_block=None,
        skill_guidance=None,
        max_total_chars=SUPPLEMENTAL_CONTEXT_MAX_CHARS,
    )
    assert p == "Profile"
    assert rec == "Records"
    assert h is None
    assert s is None
    assert len(notes) == MAX_MEMORY_NOTES
