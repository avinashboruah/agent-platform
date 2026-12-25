"""Unit tests for deterministic Step 2 day planning and fake calendar operations."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from agent_platform.adapters.calendar.fake import FakeCalendarProvider
from agent_platform.agents.life_agent.scheduling import (
    CalendarEvent,
    TaskItem,
    TimeWindow,
    plan_day,
)

IST = ZoneInfo("Asia/Kolkata")
DEMO_DATE = date(2026, 12, 26)


def _ist(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 26, hour, minute, tzinfo=IST)


def test_step_2_demo_shortfall_and_meeting_change() -> None:
    """9-11 free + 30m application + 2h project = 30m shortfall; 10-10:30 meeting = 60m."""
    workout = CalendarEvent("workout", "6 PM workout", _ist(18, 0), _ist(19, 0), fixed=True)
    tasks = (
        TaskItem(
            "app",
            "Start job application",
            duration_minutes=30,
            priority=1,
            first_action="Open the saved job listing.",
            stopping_point="Save draft after question 1.",
        ),
        TaskItem(
            "proj",
            "Work on project",
            duration_minutes=120,
            priority=2,
            first_action="Run calendar tests.",
            stopping_point="Commit WIP note at stop time.",
        ),
    )
    free_windows = (TimeWindow(_ist(9, 0), _ist(11, 0)),)

    draft_1 = plan_day(
        local_date=DEMO_DATE,
        timezone="Asia/Kolkata",
        free_windows=free_windows,
        events=(workout,),
        tasks=tasks,
    )
    assert draft_1.availability_status == "known"
    assert draft_1.available_minutes == 120
    assert draft_1.required_minutes == 150
    assert draft_1.shortfall_minutes == 30
    assert draft_1.next_action == "Open the saved job listing."
    assert draft_1.stopping_point == "Save draft after question 1."
    assert draft_1.unplaced[0].missing_minutes == 30
    assert draft_1.choice_prompt is not None
    assert draft_1.fixed_events == (workout,)
    assert all(block.status == "draft" for block in draft_1.blocks)

    # Meeting takes 10:00-10:30 -> shortfall becomes 60 minutes; workout preserved.
    meeting = CalendarEvent("mtg", "Sync meeting", _ist(10, 0), _ist(10, 30), fixed=True)
    draft_2 = plan_day(
        local_date=DEMO_DATE,
        timezone="Asia/Kolkata",
        free_windows=free_windows,
        events=(workout, meeting),
        tasks=tasks,
    )
    assert draft_2.available_minutes == 90
    assert draft_2.shortfall_minutes == 60
    assert draft_2.unplaced[0].missing_minutes == 60
    assert workout in draft_2.fixed_events


def test_missing_calendar_marks_availability_unknown() -> None:
    """When calendar is unavailable, never invent free slots."""
    plan = plan_day(
        local_date=DEMO_DATE,
        timezone="Asia/Kolkata",
        free_windows=(TimeWindow(_ist(9, 0), _ist(11, 0)),),
        events=(),
        tasks=(TaskItem("app", "Start job application", duration_minutes=30),),
        calendar_available=False,
    )
    assert plan.availability_status == "unknown"
    assert plan.available_minutes is None
    assert plan.shortfall_minutes is None
    assert plan.blocks == ()
    assert plan.warnings


def test_fake_calendar_move_approval_conflict_and_fixed_protection() -> None:
    """Approved move verifies v2; refused/stale/fixed/offline paths behave safely."""
    study = CalendarEvent("study", "Study block", _ist(9, 0), _ist(9, 30), fixed=False, version=1)
    workout = CalendarEvent("workout", "6 PM workout", _ist(18, 0), _ist(19, 0), fixed=True)
    cal = FakeCalendarProvider([study, workout])

    # Refused move leaves event at v1.
    refused = cal.move_event(
        operation_id="move-refused",
        event_id="study",
        expected_version="v1",
        new_start=_ist(10, 0),
        new_end=_ist(10, 30),
        approved=False,
    )
    assert refused.state == "blocked"
    assert cal.get_event("study") is not None
    assert cal.get_event("study").version == 1  # type: ignore[union-attr]

    # Fixed workout cannot be moved automatically.
    fixed_res = cal.move_event(
        operation_id="move-workout",
        event_id="workout",
        expected_version="v1",
        new_start=_ist(19, 0),
        new_end=_ist(20, 0),
        approved=True,
    )
    assert fixed_res.state == "blocked"
    assert fixed_res.reason == "fixed_event_protected"

    # Approved move advances v1 -> v2 with read_back evidence.
    moved = cal.move_event(
        operation_id="move-1",
        event_id="study",
        expected_version="v1",
        new_start=_ist(10, 0),
        new_end=_ist(10, 30),
        approved=True,
    )
    assert moved.state == "verified"
    assert moved.resource_version == "v2"
    assert moved.evidence_type == "read_back"

    # Stale expected version returns conflict.
    stale = cal.move_event(
        operation_id="move-stale",
        event_id="study",
        expected_version="v1",
        new_start=_ist(11, 0),
        new_end=_ist(11, 30),
        approved=True,
    )
    assert stale.state == "conflict"

    # Offline calendar returns unknown.
    cal.available = False
    offline = cal.move_event(
        operation_id="move-off",
        event_id="study",
        expected_version="v2",
        new_start=_ist(11, 0),
        new_end=_ist(11, 30),
        approved=True,
    )
    assert offline.state == "unknown"
