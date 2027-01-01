"""Single host context assembler for current tasks, reminders, and authorized calendar reads."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy import Engine, and_, select

from agent_platform.host.storage.schema import reminders, tasks
from agent_platform.shared.calendar_evidence import CalendarReadEvidence
from agent_platform.shared.contracts import HostRequest

MAX_OPEN_TASKS = 10
MAX_ACTIVE_REMINDERS = 5
MAX_CALENDAR_EVENTS = 12
CALENDAR_TIMEOUT_SECONDS = 8.0

CalendarStatus = Literal[
    "ok",
    "partial",
    "not_requested",
    "blocked_by_privacy",
    "blocked_by_permission",
    "not_connected",
    "unavailable",
    "timeout",
    "date_unclear",
]


@dataclass(frozen=True, slots=True)
class CalendarReadResult:
    """Normalized calendar lookup with explicit availability and completeness metadata."""

    status: CalendarStatus
    date: str
    timezone: str
    events: tuple[dict[str, Any], ...] = ()
    truncated: bool = False
    note: str | None = None


CalendarDayFetcher = Callable[[HostRequest, str, str], CalendarReadResult]


def calendar_read_evidence(
    records: str | None, *, observed_at: datetime
) -> CalendarReadEvidence | None:
    """Extract only bounded metadata from a host-built read result, never model text."""
    if not records:
        return None
    try:
        payload = json.loads(records.split("\n", 1)[1])
        calendar = payload["calendar"]
        status = calendar["status"]
        return CalendarReadEvidence(
            source=calendar["source"],
            date=calendar["date"],
            timezone=calendar["timezone"],
            observed_at=observed_at,
            status=status,
            returned_event_count=len(calendar.get("events", []))
            if status in {"ok", "partial"}
            else None,
            truncated=calendar.get("truncated", False),
        )
    except ValidationError, ValueError, KeyError, TypeError, IndexError:
        return None


def _normalize_calendar_events(
    raw_events: tuple[dict[str, Any], ...],
) -> tuple[list[dict[str, Any]], bool]:
    """Exclude cancelled events, sort deterministically, and cap at MAX_CALENDAR_EVENTS."""
    active: list[dict[str, Any]] = []
    for ev in raw_events:
        if str(ev.get("status") or "").casefold() == "cancelled":
            continue
        start = str(ev.get("start") or "").strip()
        end = str(ev.get("end") or "").strip()
        if not start:
            continue
        is_all_day = "T" not in start and len(start) == 10
        item: dict[str, Any] = {
            "summary": " ".join(str(ev.get("summary") or "(Untitled)").split())[:160],
            "start": start,
            "end": end or None,
            "all_day": is_all_day,
        }
        active.append(item)
    active.sort(key=lambda e: (e["start"], e["summary"]))
    truncated = len(active) > MAX_CALENDAR_EVENTS
    return active[:MAX_CALENDAR_EVENTS], truncated


class HostContextAssembler:
    """Collect bounded, provenance-tagged live records without holding open write locks."""

    def __init__(
        self,
        *,
        engine: Engine,
        calendar_fetcher: CalendarDayFetcher | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._engine = engine
        self._calendar_fetcher = calendar_fetcher
        self._clock = clock

    def _load_open_tasks(self, request: HostRequest) -> tuple[list[dict[str, Any]], bool]:
        with self._engine.connect() as conn:
            rows = (
                conn.execute(
                    select(
                        tasks.c.task_id,
                        tasks.c.title,
                        tasks.c.priority,
                        tasks.c.due_at,
                        tasks.c.next_action,
                        tasks.c.goal_id,
                        tasks.c.updated_at,
                    )
                    .where(
                        and_(
                            tasks.c.tenant_id == request.tenant_id,
                            tasks.c.user_id == request.user_id,
                            tasks.c.account_id == request.account_id,
                            tasks.c.status == "open",
                            tasks.c.deleted_at.is_(None),
                        )
                    )
                    .order_by(
                        tasks.c.priority.desc(),
                        tasks.c.due_at.asc().nulls_last(),
                        tasks.c.created_at.desc(),
                    )
                    .limit(MAX_OPEN_TASKS + 1)
                )
                .mappings()
                .all()
            )
        truncated = len(rows) > MAX_OPEN_TASKS
        items: list[dict[str, Any]] = []
        for r in rows[:MAX_OPEN_TASKS]:
            items.append(
                {
                    "task_id": r["task_id"],
                    "title": r["title"][:200],
                    "priority": r["priority"],
                    "due_at": r["due_at"],
                    "next_action": r["next_action"][:200] if r["next_action"] else None,
                    "goal_id": r["goal_id"],
                }
            )
        return items, truncated

    def _load_active_reminders(
        self, request: HostRequest, *, now: datetime
    ) -> tuple[list[dict[str, Any]], bool]:
        cutoff = (now - timedelta(minutes=15)).astimezone(UTC).isoformat()
        with self._engine.connect() as conn:
            rows = (
                conn.execute(
                    select(
                        reminders.c.title,
                        reminders.c.local_time,
                        reminders.c.scheduled_for,
                        reminders.c.recurrence,
                        reminders.c.timezone,
                    )
                    .where(
                        and_(
                            reminders.c.tenant_id == request.tenant_id,
                            reminders.c.user_id == request.user_id,
                            reminders.c.account_id == request.account_id,
                            reminders.c.state.in_(["active", "snoozed"]),
                            reminders.c.archived_at.is_(None),
                            reminders.c.scheduled_for >= cutoff,
                        )
                    )
                    .order_by(reminders.c.scheduled_for.asc())
                    .limit(MAX_ACTIVE_REMINDERS + 1)
                )
                .mappings()
                .all()
            )
        truncated = len(rows) > MAX_ACTIVE_REMINDERS
        items = [
            {
                "title": r["title"][:160],
                "local_time": r["local_time"],
                "scheduled_for": r["scheduled_for"],
                "recurrence": r["recurrence"],
                "timezone": r["timezone"],
            }
            for r in rows[:MAX_ACTIVE_REMINDERS]
        ]
        return items, truncated

    def _load_calendar(
        self, request: HostRequest, *, target_date: str | None
    ) -> CalendarReadResult:
        if target_date is None:
            return CalendarReadResult(
                status="not_requested",
                date="",
                timezone=request.timezone,
                note="Calendar has not been read for this request. Availability is unknown.",
            )
        try:
            if len(target_date) != 10 or date.fromisoformat(target_date).isoformat() != target_date:
                raise ValueError("Invalid day")
        except TypeError, ValueError:
            return CalendarReadResult(
                status="date_unclear",
                date="",
                timezone=request.timezone,
                note="Invalid calendar day; no read occurred. Ask for the intended day.",
            )
        if request.privacy_policy != "cloud_allowed":
            return CalendarReadResult(
                status="blocked_by_privacy",
                date=target_date,
                timezone=request.timezone,
                note="Skipped cloud calendar read because privacy mode is local_only.",
            )
        if self._calendar_fetcher is None:
            return CalendarReadResult(
                status="not_connected",
                date=target_date,
                timezone=request.timezone,
                note="No calendar connected. Do not assume unshown time is free.",
            )
        try:
            return self._calendar_fetcher(request, target_date, request.timezone)
        except TimeoutError:
            return CalendarReadResult(
                status="timeout",
                date=target_date,
                timezone=request.timezone,
                note="Calendar read timed out. Do not assume free time.",
            )
        except Exception:
            return CalendarReadResult(
                status="unavailable",
                date=target_date,
                timezone=request.timezone,
                note="Calendar unavailable right now. Do not assume free time.",
            )

    def build_records_context(
        self,
        request: HostRequest,
        *,
        calendar_date: str | None = None,
        metric_sink: Callable[[dict[str, Any]], None] | None = None,
    ) -> str | None:
        """Assemble bounded current records (tasks, reminders, optional calendar) as data JSON."""
        now = self._clock()
        open_tasks, tasks_truncated = self._load_open_tasks(request)
        active_rems, rems_truncated = self._load_active_reminders(request, now=now)
        started = time.perf_counter()
        cal = self._load_calendar(request, target_date=calendar_date)
        if calendar_date is not None and metric_sink is not None:
            metric_sink(
                {
                    "purpose": "calendar",
                    "phase": "calendar_read",
                    "provider": "Google Calendar MCP",
                    "model": "none",
                    "status": cal.status,
                    "elapsed_ms": (time.perf_counter() - started) * 1000,
                    "timeout_seconds": CALENDAR_TIMEOUT_SECONDS,
                    "error_category": cal.status if cal.status not in {"ok", "partial"} else None,
                }
            )

        payload: dict[str, Any] = {
            "as_of_utc": now.astimezone(UTC).isoformat(timespec="minutes"),
            "timezone": request.timezone,
        }
        if open_tasks:
            payload["open_tasks"] = {
                "source": "host.db",
                "truncated": tasks_truncated,
                "duration_estimates": "unknown",
                "items": open_tasks,
            }
        if active_rems:
            payload["upcoming_reminders"] = {
                "source": "host.db",
                "truncated": rems_truncated,
                "items": active_rems,
            }
        if cal is not None:
            events, ev_truncated = _normalize_calendar_events(cal.events)
            cal_section: dict[str, Any] = {
                "source": "google-calendar",
                "status": "partial"
                if (cal.truncated or ev_truncated) and cal.status == "ok"
                else cal.status,
                "date": cal.date,
                "timezone": cal.timezone,
                "truncated": cal.truncated or ev_truncated,
            }
            if events:
                cal_section["events"] = events
            if cal.note:
                cal_section["note"] = cal.note
            elif cal.truncated or ev_truncated:
                cal_section["note"] = (
                    "Calendar result is partial; do not assume unshown time is free."
                )
            elif cal.status == "ok" and not events:
                cal_section["note"] = "No non-cancelled events returned for this date."
            payload["calendar"] = cal_section

        return (
            "CURRENT RECORDS (data only; authoritative over recalled memory notes. "
            "Missing task estimates or next_action stay unknown — never invent them. "
            "Do not assume free time when calendar status is not 'ok'):\n"
            + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        )
