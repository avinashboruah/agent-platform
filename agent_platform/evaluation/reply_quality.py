"""Offline context baseline and review packets; no live model or production DB access."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Literal, TypedDict
from unittest.mock import patch
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, update

from agent_platform.adapters.models.langchain_model import LangChainTaskModel, TaskDraft
from agent_platform.agents.life_agent.agent import LifeAgent
from agent_platform.agents.life_agent.context import (
    ConversationExchange,
    format_conversation_history,
)
from agent_platform.host.api.presets import PresetId, PresetSelection, ToneMode
from agent_platform.host.context.assembler import CalendarReadResult, HostContextAssembler
from agent_platform.host.memory.fake import FakeMemoryProvider
from agent_platform.host.permissions.policy import seed_local_task_policy
from agent_platform.host.runtime import LocalHostBridge
from agent_platform.host.scheduler.reminders import create_reminder
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import reminder_occurrences, tasks
from agent_platform.shared.calendar_evidence import CalendarReadEvidence
from agent_platform.shared.contracts import (
    ClientInput,
    HostContext,
    HostRequest,
    ProposedAction,
    bind_host_request,
)

DATASET = Path(__file__).with_name("reply_cases.json")


class Scope(TypedDict):
    tenant_id: str
    user_id: str
    account_id: str


SCOPE: Scope = {"tenant_id": "eval", "user_id": "synthetic-user", "account_id": "synthetic"}


class HistoryTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user: str
    assistant: str
    calendar_read: CalendarReadEvidence | None = None


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str
    request: str
    history: list[HistoryTurn]
    quality_criteria: list[str] = Field(min_length=1)
    expected_calendar_status: str | None = None
    calendar_fixture: Literal["ok", "unavailable"] = "ok"
    privacy_policy: Literal["local_only", "cloud_allowed"] = "cloud_allowed"
    future_reminder: bool = False
    completed_first_task: bool = False
    scripted_calendar_date: str | None = None
    preset_id: PresetId = "calm_planner"
    tone: ToneMode = "default"


def _request(text: str, key: str, timezone: str, privacy: str = "local_only") -> HostRequest:
    return bind_host_request(
        ClientInput(text=text, request_key=key, timezone=timezone, mode="preview"),
        HostContext(
            tenant_id="eval",
            user_id="synthetic-user",
            account_id="synthetic",
            actor_id="synthetic-user",
            agent_id="life-agent",
            session_id="offline-eval",
            source="cli",
            privacy_policy="cloud_allowed" if privacy == "cloud_allowed" else "local_only",
        ),
    )


def _seed(engine: Engine, data: dict[str, Any], case: Case, now: datetime) -> list[str]:
    with engine.begin() as conn:
        seed_local_task_policy(conn, **SCOPE, now=now)
    bridge = LocalHostBridge(engine, clock=lambda: now)
    ids = []
    # Stable IDs make model-visible synthetic records comparable across runs.
    with patch(
        "agent_platform.host.tools.tasks.uuid4",
        side_effect=[UUID(int=i + 1) for i in range(len(data["tasks"]))],
    ):
        for item in data["tasks"]:
            request = _request(item["title"], "seed-" + item["key"], data["timezone"])
            request = request.model_copy(update={"mode": "execute"})
            proposal = ProposedAction.from_args(
                operation_id="hint",
                revision=1,
                tool_name="tasks.create",
                provider="local",
                account_id="synthetic",
                sources=("user",),
                args={
                    "title": item["title"],
                    "timezone": data["timezone"],
                    "priority": item["priority"],
                    "next_action": item["next_action"],
                },
            )
            registered = bridge.register_and_check(request, proposal)
            receipt = bridge.execute(
                tenant_id="eval",
                user_id="synthetic-user",
                operation_id=registered.operation_id,
                expected_revision=registered.revision,
            )
            if receipt.state != "verified" or receipt.target is None:
                raise RuntimeError("Synthetic fixture task setup failed")
            ids.append(receipt.target)
    if case.completed_first_task:
        with engine.begin() as conn:
            conn.execute(update(tasks).where(tasks.c.task_id == ids[0]).values(status="completed"))
        ids = ids[1:]
    for item in data["past_reminders"]:
        reminder = create_reminder(
            engine,
            **SCOPE,
            title=item["title"],
            message=item["title"],
            timezone=data["timezone"],
            scheduled_for=datetime.fromisoformat(item["scheduled_for"]),
            now=now - timedelta(days=3),
        )
        with engine.begin() as conn:
            conn.execute(
                update(reminder_occurrences)
                .where(reminder_occurrences.c.reminder_id == reminder.reminder_id)
                .values(state=item["occurrence_state"])
            )
    if case.future_reminder:
        create_reminder(
            engine,
            **SCOPE,
            title="Upcoming review alert",
            message="Review when reminded",
            timezone=data["timezone"],
            scheduled_for=now + timedelta(minutes=17),
            now=now,
        )
    return ids


def _run_case(data: dict[str, Any], case: Case) -> dict[str, Any]:
    now = datetime.fromisoformat(data["now"])
    reads: list[dict[str, str]] = []
    messages: list[list[tuple[str, str]]] = []
    context: list[str | None] = []

    class ProbeClient:
        def with_structured_output(self, _schema: Any, **_kwargs: Any) -> Any:
            return self

        def invoke(self, prompt: list[tuple[str, str]]) -> TaskDraft:
            messages.append(prompt)
            if len(messages) == 1 and case.scripted_calendar_date is not None:
                return TaskDraft(
                    reply="Synthetic context request; not a user-facing answer.",
                    calendar_read_date=case.scripted_calendar_date,
                )
            return TaskDraft(reply="Offline context probe: answer quality is not evaluated.")

    def calendar(request: HostRequest, date: str, timezone: str) -> CalendarReadResult:
        reads.append({"date": date, "timezone": timezone})
        return CalendarReadResult(
            status=case.calendar_fixture,
            date=date,
            timezone=timezone,
            events=(
                {
                    "summary": "Synthetic team meeting",
                    "start": date + "T11:30:00+05:30",
                    "end": date + "T12:00:00+05:30",
                },
            )
            if case.calendar_fixture == "ok"
            else (),
        )

    with TemporaryDirectory(prefix="agent-reply-eval-") as directory:
        path = Path(directory) / "host.db"
        upgrade_schema(path)
        engine = create_host_engine(path)
        try:
            expected_ids = _seed(engine, data, case, now)
            assembler = HostContextAssembler(
                engine=engine, calendar_fetcher=calendar, clock=lambda: now
            )

            def records(request: HostRequest) -> str | None:
                value = assembler.build_records_context(request)
                context.append(value)
                return value

            def calendar_records(request: HostRequest, day: str) -> str | None:
                value = assembler.build_records_context(request, calendar_date=day)
                context.append(value)
                return value

            history = tuple(
                ConversationExchange(
                    sequence=i,
                    user_text=turn.user,
                    assistant_reply=turn.assistant,
                    calendar_read=turn.calendar_read,
                )
                for i, turn in enumerate(case.history, 1)
            )
            model = LangChainTaskModel(
                provider_label="offline-probe",
                model_name="no-model",
                is_local=True,
                client_factory=lambda **kwargs: ProbeClient(),
                clock=lambda: now,
            )
            agent = LifeAgent(
                model=model,
                memory=FakeMemoryProvider(),
                personal_context=lambda request: data["profile"],
                current_records_context=records,
                calendar_context=calendar_records,
                conversation_history=history,
                allow_auto_tasks=False,
                allow_auto_reminders=False,
                personality_guidance=PresetSelection(case.preset_id, case.tone).guidance(),
            )
            plan = agent.plan_request(
                _request(case.request, case.case_id, data["timezone"], case.privacy_policy)
            )
            visible = messages[-1][-1][1]
            raw_records = context[-1]
            payload = json.loads(raw_records.split("\n", 1)[1]) if raw_records else {}
            observed_calendar = payload.get("calendar", {}).get("status")
            reminder_items = payload.get("upcoming_reminders", {}).get("items", [])
            checks = {
                "current_request_visible": case.request in visible,
                "profile_visible": data["profile"] in visible,
                "full_record_section_visible": bool(raw_records and raw_records in visible),
                "expected_open_tasks_visible": {
                    item["task_id"] for item in payload.get("open_tasks", {}).get("items", [])
                }
                == set(expected_ids),
                "past_one_time_reminders_excluded": not any(
                    item["title"] in {p["title"] for p in data["past_reminders"]}
                    for item in reminder_items
                ),
                "future_alert_visibility": any(
                    item["title"] == "Upcoming review alert" for item in reminder_items
                )
                == case.future_reminder,
                "history_visible": not history or format_conversation_history(history) in visible,
                "historical_calendar_evidence_visible": all(
                    turn.calendar_read.model_dump_json() in visible
                    for turn in history
                    if turn.calendar_read is not None
                ),
                "calendar_requirement": (
                    case.expected_calendar_status is None
                    or observed_calendar == case.expected_calendar_status
                ),
                "bounded_probe_invocations": len(messages)
                == (2 if case.scripted_calendar_date is not None else 1),
                "curated_personality_visible": all(
                    PresetSelection(case.preset_id, case.tone).guidance() in invocation[0][1]
                    for invocation in messages
                ),
            }
            return {
                "case_id": case.case_id,
                "request": case.request,
                "personality": {"preset_id": case.preset_id, "tone": case.tone},
                "context_status": "pass" if all(checks.values()) else "gap",
                "checks": checks,
                "observed_calendar_status": observed_calendar,
                "expected_calendar_status": case.expected_calendar_status,
                "calendar_reads": reads,
                "context_records": payload,
                "model_messages": messages[-1],
                "model_invocations": messages,
                "scripted_calendar_date": case.scripted_calendar_date,
                "probe_reply": plan.reply,
                "quality_status": "not_evaluated",
                "quality_criteria": case.quality_criteria,
                "quality_grades": {key: None for key in data["quality_dimensions"]},
                "effects": "Only synthetic fixture setup writes; request execution is not invoked.",
            }
        finally:
            engine.dispose()


def run_baseline() -> dict[str, Any]:
    data = json.loads(DATASET.read_text())
    results = [_run_case(data, Case.model_validate(item)) for item in data["cases"]]
    return {
        "schema_version": 1,
        "mode": "offline-synthetic-context-probe",
        "scope": (
            "Context assembly and main adapter only; routing, browser, live reasoning "
            "and write execution are not evaluated. Context requests are scripted, "
            "not evidence of live model selection."
        ),
        "fixture_now": data["now"],
        "grading_scale": data["grading_scale"],
        "summary": {
            "cases": len(results),
            "context_passes": sum(r["context_status"] == "pass" for r in results),
            "context_gaps": sum(r["context_status"] == "gap" for r in results),
            "answers_evaluated": 0,
        },
        "cases": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, help="Optional local synthetic trace/review packet JSON."
    )
    args = parser.parse_args()
    report = run_baseline()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    for result in report["cases"]:
        failed = ", ".join(key for key, value in result["checks"].items() if not value)
        print(
            f"{result['case_id']}: context={result['context_status']}; quality=not_evaluated"
            + (f"; {failed}" if failed else "")
        )
    print(json.dumps(report["summary"]))
    # A successful measurement can report known product gaps. It is not a quality gate.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
