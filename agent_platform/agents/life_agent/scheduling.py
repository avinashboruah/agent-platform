"""Deterministic day-planning and overlap arithmetic (no LLM calls, no DB imports)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from agent_platform.shared.contracts import validate_timezone

AvailabilityStatus = Literal["known", "unknown"]


def _require_aware(dt: datetime, name: str) -> datetime:
    if dt.tzinfo is None:
        raise ValueError(f"{name} must be timezone-aware")
    return dt


@dataclass(frozen=True, slots=True)
class TimeWindow:
    """A half-open time interval `[start, end)`."""

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        _require_aware(self.start, "start")
        _require_aware(self.end, "end")
        if self.end <= self.start:
            raise ValueError("TimeWindow end must be after start")

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)


@dataclass(frozen=True, slots=True)
class CalendarEvent:
    """A fixed or movable calendar event."""

    event_id: str
    title: str
    start: datetime
    end: datetime
    fixed: bool = True
    version: int = 1

    def __post_init__(self) -> None:
        _require_aware(self.start, "start")
        _require_aware(self.end, "end")
        if self.end <= self.start:
            raise ValueError("CalendarEvent end must be after start")


@dataclass(frozen=True, slots=True)
class TaskItem:
    """A task to fit into free intervals (a planned block never marks a task done)."""

    task_id: str
    title: str
    duration_minutes: int
    priority: int = 1
    first_action: str = ""
    stopping_point: str = ""

    def __post_init__(self) -> None:
        if self.duration_minutes <= 0:
            raise ValueError("duration_minutes must be positive")


@dataclass(frozen=True, slots=True)
class PlannedBlock:
    """A draft work block placed inside a verified free slot."""

    task_id: str
    title: str
    start: datetime
    end: datetime
    first_action: str
    stopping_point: str
    status: Literal["draft"] = "draft"


@dataclass(frozen=True, slots=True)
class UnplacedTask:
    """Work that could not fit inside available capacity."""

    task_id: str
    title: str
    missing_minutes: int


@dataclass(frozen=True, slots=True)
class DayPlan:
    """Deterministic draft plan with explicit capacity, shortfall, and conflicts."""

    local_date: date
    timezone: str
    availability_status: AvailabilityStatus
    available_minutes: int | None
    required_minutes: int
    shortfall_minutes: int | None
    blocks: tuple[PlannedBlock, ...]
    unplaced: tuple[UnplacedTask, ...]
    fixed_events: tuple[CalendarEvent, ...]
    next_action: str | None
    stopping_point: str | None
    choice_prompt: str | None
    warnings: tuple[str, ...] = ()


def _merge_intervals(intervals: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    if not intervals:
        return []
    ordered = sorted(intervals, key=lambda pair: (pair[0], pair[1]))
    merged: list[tuple[datetime, datetime]] = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def subtract_busy_intervals(
    free_windows: tuple[TimeWindow, ...],
    busy_events: tuple[CalendarEvent, ...],
    *,
    tz: ZoneInfo,
) -> list[TimeWindow]:
    """Return free intervals after subtracting all overlapping busy events."""
    normalized_free = _merge_intervals(
        [(w.start.astimezone(tz), w.end.astimezone(tz)) for w in free_windows]
    )
    normalized_busy = _merge_intervals(
        [(e.start.astimezone(tz), e.end.astimezone(tz)) for e in busy_events]
    )
    result: list[TimeWindow] = []
    for free_start, free_end in normalized_free:
        cursor = free_start
        for busy_start, busy_end in normalized_busy:
            if busy_end <= cursor:
                continue
            if busy_start >= free_end:
                break
            if busy_start > cursor:
                result.append(TimeWindow(cursor, busy_start))
            cursor = max(cursor, busy_end)
            if cursor >= free_end:
                break
        if cursor < free_end:
            result.append(TimeWindow(cursor, free_end))
    return result


def plan_day(
    *,
    local_date: date,
    timezone: str,
    free_windows: tuple[TimeWindow, ...],
    events: tuple[CalendarEvent, ...],
    tasks: tuple[TaskItem, ...],
    calendar_available: bool = True,
) -> DayPlan:
    """Compute a realistic draft day plan without inventing free time."""
    tz_name = validate_timezone(timezone)
    tz = ZoneInfo(tz_name)
    fixed_events = tuple(sorted((e for e in events if e.fixed), key=lambda e: e.start))
    ordered_tasks = tuple(sorted(tasks, key=lambda t: (t.priority, t.task_id)))
    required = sum(t.duration_minutes for t in ordered_tasks)

    if not calendar_available:
        first = ordered_tasks[0] if ordered_tasks else None
        return DayPlan(
            local_date=local_date,
            timezone=tz_name,
            availability_status="unknown",
            available_minutes=None,
            required_minutes=required,
            shortfall_minutes=None,
            blocks=(),
            unplaced=tuple(
                UnplacedTask(t.task_id, t.title, t.duration_minutes) for t in ordered_tasks
            ),
            fixed_events=fixed_events,
            next_action=first.first_action or f"Confirm free time before starting '{first.title}'."
            if first
            else None,
            stopping_point=None,
            choice_prompt="Calendar availability is unknown. Share free windows to draft blocks.",
            warnings=("Calendar unavailable; availability marked unknown.",),
        )

    gaps = subtract_busy_intervals(free_windows, events, tz=tz)
    available = sum(g.minutes for g in gaps)
    shortfall = max(0, required - available)

    blocks: list[PlannedBlock] = []
    unplaced: list[UnplacedTask] = []
    remaining_gaps = list(gaps)

    for task in ordered_tasks:
        needed = task.duration_minutes
        idx = 0
        while needed > 0 and idx < len(remaining_gaps):
            gap = remaining_gaps[idx]
            if gap.minutes <= 0:
                idx += 1
                continue
            alloc = min(needed, gap.minutes)
            block_end = gap.start + timedelta(minutes=alloc)
            blocks.append(
                PlannedBlock(
                    task_id=task.task_id,
                    title=task.title,
                    start=gap.start,
                    end=block_end,
                    first_action=task.first_action or f"Start '{task.title}'.",
                    stopping_point=task.stopping_point
                    or f"Stop at {block_end.strftime('%H:%M')} and save next step.",
                )
            )
            needed -= alloc
            if block_end < gap.end:
                remaining_gaps[idx] = TimeWindow(block_end, gap.end)
            else:
                remaining_gaps.pop(idx)
        if needed > 0:
            unplaced.append(UnplacedTask(task.task_id, task.title, needed))

    next_action = blocks[0].first_action if blocks else None
    stopping_point = blocks[0].stopping_point if blocks else None
    choice_prompt: str | None = None
    if shortfall > 0 and unplaced:
        names = ", ".join(u.title for u in unplaced)
        choice_prompt = (
            f"Short by {shortfall} minutes before breaks. Choose what to defer or shrink ({names})."
        )

    return DayPlan(
        local_date=local_date,
        timezone=tz_name,
        availability_status="known",
        available_minutes=available,
        required_minutes=required,
        shortfall_minutes=shortfall,
        blocks=tuple(blocks),
        unplaced=tuple(unplaced),
        fixed_events=fixed_events,
        next_action=next_action,
        stopping_point=stopping_point,
        choice_prompt=choice_prompt,
    )
