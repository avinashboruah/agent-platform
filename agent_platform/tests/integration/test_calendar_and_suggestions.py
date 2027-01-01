"""Regression tests for Calendar empty-day/binding/status handling and direct suggestions."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from agent_platform.adapters.calendar.workspace_calendar import CalendarPage, read_calendar_day
from agent_platform.adapters.models.scripted import ModelPlan
from agent_platform.agents.life_agent.agent import LifeAgent
from agent_platform.host.connections.workspace import WorkspaceConnections
from agent_platform.host.context.assembler import (
    CALENDAR_TIMEOUT_SECONDS,
    CalendarReadResult,
    HostContextAssembler,
)
from agent_platform.host.mcp.workspace import WorkspaceBindingChangedError, WorkspaceMcpError
from agent_platform.host.memory.fake import FakeMemoryProvider
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import workspace_services
from agent_platform.shared.contracts import (
    ClientInput,
    HostContext,
    HostRequest,
    ProposedAction,
    bind_host_request,
)

BASE_TIME = datetime(2026, 12, 29, 10, 0, tzinfo=UTC)


def _req(text: str, *, privacy: str = "cloud_allowed", key: str = "cal-reg-1") -> HostRequest:
    return bind_host_request(
        ClientInput(text=text, request_key=key, timezone="Asia/Kolkata", mode="execute"),
        HostContext(
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            agent_id="life-agent",
            account_id="local",
            session_id="sess-a",
            source="web",
            privacy_policy=privacy,  # type: ignore[arg-type]
        ),
        request_id=f"req_{key}",
    )


def test_calendar_page_allows_omitted_events_only_on_valid_metadata_envelope() -> None:
    # Matches live Google Workspace Calendar MCP payload on an empty day (2027-01-05).
    empty_day = {
        "accessRole": "owner",
        "defaultReminders": [],
        "summary": "Primary",
        "timeZone": "Asia/Kolkata",
        "updated": "2026-12-29T00:00:00Z",
    }
    parsed = CalendarPage.model_validate(empty_day)
    assert parsed.events == []

    # Malformed or error dicts must never silently look like a free day.
    for bad in (
        {},
        {"error": "backend_failure"},
        {"timeZone": "Asia/Kolkata", "accessRole": "owner", "error": "partial_error"},
        {"unrelated": "value"},
        {"timeZone": "Asia/Kolkata"},
    ):
        with pytest.raises(ValidationError):
            CalendarPage.model_validate(bad)


def test_read_calendar_day_accepts_omitted_empty_events_payload() -> None:
    class FakeReader:
        async def read(
            self,
            tenant_id: str,
            user_id: str,
            connector_id: str,
            tool: str,
            arguments: dict[str, Any],
            /,
        ) -> dict[str, Any]:
            assert (tenant_id, user_id, connector_id, tool) == (
                "local",
                "user-a",
                "google-calendar",
                "list_events",
            )
            assert arguments["startTime"] == "2027-01-05T00:00:00"
            return {
                "structuredContent": {
                    "accessRole": "owner",
                    "defaultReminders": [],
                    "summary": "Primary",
                    "timeZone": "Asia/Kolkata",
                    "updated": "2026-12-29T00:00:00Z",
                }
            }

    payload = asyncio.run(
        read_calendar_day(FakeReader(), "local", "user-a", "2027-01-05", "Asia/Kolkata")
    )
    assert payload == {"date": "2027-01-05", "timezone": "Asia/Kolkata", "events": []}


def test_workspace_read_keeps_bindings_on_transient_error_and_clears_on_hash_change(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "host.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)

    class _FakeCreds:
        token = "fake-access-token"

    class _FakeOAuth:
        def status(self, *, tenant_id: str, user_id: str) -> dict[str, Any]:
            del tenant_id, user_id
            return {
                "granted_scopes": ["https://www.googleapis.com/auth/calendar.readonly"],
                "connected_account": "user@example.test",
            }

        def credentials(self, *, tenant_id: str, user_id: str) -> _FakeCreds:
            del tenant_id, user_id
            return _FakeCreds()

    class _FakeMcp:
        def __init__(self, exc: Exception) -> None:
            self.exc = exc

        async def request(self, *_args: Any, **_kwargs: Any) -> Any:
            raise self.exc

    try:
        with engine.begin() as conn:
            conn.execute(
                workspace_services.insert().values(
                    tenant_id="local",
                    user_id="user-a",
                    connector_id="google-calendar",
                    enabled=True,
                    bindings_json=json.dumps({"list_events": {"hash": "abc", "schema": {}}}),
                    last_error=None,
                )
            )

        # Transient error must NOT erase verified bindings or invalidate status.
        ws_transient = WorkspaceConnections(
            engine,
            _FakeOAuth(),  # type: ignore[arg-type]
            _FakeMcp(WorkspaceMcpError("temporary timeout")),  # type: ignore[arg-type]
        )
        with pytest.raises(WorkspaceMcpError):
            asyncio.run(ws_transient.read("local", "user-a", "google-calendar", "list_events", {}))
        status_after_transient = ws_transient.status("local", "user-a", "google-calendar")
        assert status_after_transient["status"] == "connected"
        assert status_after_transient["tools"] == ["list_events"]
        assert status_after_transient["last_error"] is None

        # Changed tool hash MUST clear verified bindings.
        ws_changed = WorkspaceConnections(
            engine,
            _FakeOAuth(),  # type: ignore[arg-type]
            _FakeMcp(WorkspaceBindingChangedError("schema changed")),  # type: ignore[arg-type]
        )
        with pytest.raises(WorkspaceBindingChangedError):
            asyncio.run(ws_changed.read("local", "user-a", "google-calendar", "list_events", {}))
        status_after_changed = ws_changed.status("local", "user-a", "google-calendar")
        assert status_after_changed["status"] == "invalidated"
        assert status_after_changed["tools"] == []
        assert status_after_changed["last_error"] == "read_failed"
    finally:
        engine.dispose()


def test_context_assembler_calendar_statuses_and_timeout_budget(tmp_path: Path) -> None:
    assert CALENDAR_TIMEOUT_SECONDS >= 8.0
    db_path = tmp_path / "host.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    try:
        # Missing connection.
        missing = HostContextAssembler(
            engine=engine, calendar_fetcher=None, clock=lambda: BASE_TIME
        )
        ctx_missing = missing.build_records_context(
            _req("Help me plan January 5, 2027."), calendar_date="2027-01-05"
        )
        assert ctx_missing is not None
        assert '"status":"not_connected"' in ctx_missing
        assert '"date":"2027-01-05"' in ctx_missing

        # Privacy denial makes no fetcher call.
        called = False

        def _should_not_call(_req: HostRequest, _date: str, _tz: str) -> CalendarReadResult:
            nonlocal called
            called = True
            return CalendarReadResult(status="ok", date=_date, timezone=_tz)

        priv = HostContextAssembler(
            engine=engine, calendar_fetcher=_should_not_call, clock=lambda: BASE_TIME
        )
        ctx_priv = priv.build_records_context(
            _req("Help me plan January 5, 2027.", privacy="local_only"),
            calendar_date="2027-01-05",
        )
        assert not called
        assert ctx_priv is not None
        assert '"status":"blocked_by_privacy"' in ctx_priv

        # Slow read raising TimeoutError stays honest.
        def _timeout(_req: HostRequest, _date: str, _tz: str) -> CalendarReadResult:
            raise TimeoutError("slow")

        slow = HostContextAssembler(
            engine=engine, calendar_fetcher=_timeout, clock=lambda: BASE_TIME
        )
        ctx_timeout = slow.build_records_context(
            _req("Help me plan January 5, 2027."), calendar_date="2027-01-05"
        )
        assert ctx_timeout is not None
        assert '"status":"timeout"' in ctx_timeout

        # Successful calendar data reaches the model context cleanly.
        def _ok(_req: HostRequest, date_str: str, tz_name: str) -> CalendarReadResult:
            return CalendarReadResult(
                status="ok",
                date=date_str,
                timezone=tz_name,
                events=(
                    {
                        "summary": "Design sync",
                        "start": "2027-01-05T10:00:00+05:30",
                        "end": "2027-01-05T11:00:00+05:30",
                        "status": "confirmed",
                    },
                ),
            )

        ok_asm = HostContextAssembler(engine=engine, calendar_fetcher=_ok, clock=lambda: BASE_TIME)
        ctx_ok = ok_asm.build_records_context(
            _req("Help me plan January 5, 2027."), calendar_date="2027-01-05"
        )
        assert ctx_ok is not None
        assert '"status":"ok"' in ctx_ok
        assert "Design sync" in ctx_ok
    finally:
        engine.dispose()


def test_life_agent_preserves_validates_and_dedupes_direct_and_downgraded_suggestions() -> None:
    req = _req("Plan my day")

    class DirectSuggestionModel:
        def plan(self, request: HostRequest, *, memory_notes: tuple[str, ...]) -> ModelPlan:
            del memory_notes
            return ModelPlan(
                reply="Here are suggestions.",
                proposal=ProposedAction.from_args(
                    operation_id="op_p1",
                    revision=1,
                    tool_name="tasks.create",
                    provider="local",
                    account_id=request.account_id,
                    sources=("user",),
                    args={"title": "Tailor resume", "timezone": request.timezone},
                ),
                suggested_tasks=("  Tailor resume ", "", "tailor RESUME", "Pick target role"),
                suggested_reminders=(
                    {
                        "title": "Follow up",
                        "scheduled_for": "2027-01-05T09:00:00+05:30",
                        "recurrence": "once",
                    },
                    {
                        "title": "follow up",
                        "scheduled_for": "2027-01-05T09:00:00+05:30",
                        "recurrence": "once",
                    },
                    {"title": " ", "scheduled_for": "2027-01-05T10:00:00+05:30"},
                ),
            )

    # Branch 1: allow_auto_tasks=None still preserves direct suggestions.
    agent_direct = LifeAgent(
        model=DirectSuggestionModel(),
        memory=FakeMemoryProvider(),
        allow_auto_tasks=None,
    )
    plan_direct = agent_direct.plan_request(req)
    assert plan_direct.suggested_tasks == ("Tailor resume", "Pick target role")
    assert plan_direct.suggested_reminders == (
        {
            "title": "Follow up",
            "scheduled_for": "2027-01-05T09:00:00+05:30",
            "recurrence": "once",
        },
    )
    assert plan_direct.proposal is not None  # Untouched when auto-tasks is not False.

    # Branch 2: allow_auto_tasks=False merges & dedupes direct + downgraded proposals.
    agent_downgrade = LifeAgent(
        model=DirectSuggestionModel(),
        memory=FakeMemoryProvider(),
        allow_auto_tasks=False,
    )
    plan_downgraded = agent_downgrade.plan_request(req)
    assert plan_downgraded.proposal is None
    assert plan_downgraded.suggested_tasks == ("Tailor resume", "Pick target role")
    assert len(plan_downgraded.suggested_reminders) == 1
