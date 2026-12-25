"""Synthetic calendar provider with optimistic concurrency and read-back verification."""

from __future__ import annotations

from datetime import datetime

from agent_platform.agents.life_agent.scheduling import CalendarEvent
from agent_platform.shared.contracts import ActionReceipt


class CalendarUnavailableError(RuntimeError):
    """Raised when the calendar provider is disconnected or offline."""


class FakeCalendarProvider:
    """In-memory calendar provider enforcing fixed-event protection and version checks."""

    def __init__(
        self,
        events: list[CalendarEvent] | None = None,
        *,
        available: bool = True,
    ) -> None:
        self._events: dict[str, CalendarEvent] = {e.event_id: e for e in (events or [])}
        self.available = available

    def list_events(self) -> tuple[CalendarEvent, ...]:
        """Return current calendar events or raise if unavailable."""
        if not self.available:
            raise CalendarUnavailableError("Calendar provider is unavailable.")
        return tuple(sorted(self._events.values(), key=lambda e: e.start))

    def get_event(self, event_id: str) -> CalendarEvent | None:
        """Read back a single event for verification."""
        if not self.available:
            raise CalendarUnavailableError("Calendar provider is unavailable.")
        return self._events.get(event_id)

    def create_event(
        self,
        *,
        operation_id: str,
        event_id: str,
        title: str,
        start: datetime,
        end: datetime,
        fixed: bool,
        approved: bool,
    ) -> ActionReceipt:
        """Create an event if authorized, then verify by read-back."""
        if not self.available:
            return ActionReceipt(
                operation_id=operation_id,
                state="unknown",
                reason="calendar_unavailable",
                next_step="retry_when_online",
                message="Calendar is unavailable. Availability is unknown.",
            )
        if not approved:
            return ActionReceipt(
                operation_id=operation_id,
                state="blocked",
                reason="approval_declined",
                next_step="none",
                message="Create was not approved. Calendar unchanged.",
            )
        if event_id in self._events:
            return ActionReceipt(
                operation_id=operation_id,
                state="conflict",
                reason="event_already_exists",
                next_step="refresh",
                message=f"Event '{event_id}' already exists.",
            )
        created = CalendarEvent(
            event_id=event_id,
            title=title,
            start=start,
            end=end,
            fixed=fixed,
            version=1,
        )
        self._events[event_id] = created
        read_back = self.get_event(event_id)
        if read_back is None or read_back.version != 1:
            return ActionReceipt(
                operation_id=operation_id,
                state="unknown",
                reason="read_back_failed",
                next_step="reconcile",
                message="Calendar create could not be verified.",
            )
        return ActionReceipt(
            operation_id=operation_id,
            state="verified",
            reason="event_created",
            next_step="done",
            evidence_type="read_back",
            target=read_back.event_id,
            resource_version=f"v{read_back.version}",
            message=f"Created '{read_back.title}' (v{read_back.version}).",
        )

    def move_event(
        self,
        *,
        operation_id: str,
        event_id: str,
        expected_version: str,
        new_start: datetime,
        new_end: datetime,
        approved: bool,
    ) -> ActionReceipt:
        """Move a non-fixed event if authorized and version matches, then read back."""
        if not self.available:
            return ActionReceipt(
                operation_id=operation_id,
                state="unknown",
                reason="calendar_unavailable",
                next_step="retry_when_online",
                message="Calendar is unavailable. Availability is unknown.",
            )
        if not approved:
            return ActionReceipt(
                operation_id=operation_id,
                state="blocked",
                reason="approval_declined",
                next_step="none",
                message="Move was not approved. Calendar event unchanged.",
            )
        event = self._events.get(event_id)
        if event is None:
            return ActionReceipt(
                operation_id=operation_id,
                state="failed",
                reason="event_not_found",
                next_step="refresh",
                message="Calendar event was not found.",
            )
        if event.fixed:
            return ActionReceipt(
                operation_id=operation_id,
                state="blocked",
                reason="fixed_event_protected",
                next_step="choose_another_slot",
                message="Fixed commitment cannot be moved automatically.",
            )
        current_version = f"v{event.version}"
        if current_version != expected_version:
            return ActionReceipt(
                operation_id=operation_id,
                state="conflict",
                reason="stale_event_version",
                next_step="refresh",
                message=f"Event changed ({current_version} != {expected_version}). Refresh first.",
            )

        updated = CalendarEvent(
            event_id=event.event_id,
            title=event.title,
            start=new_start,
            end=new_end,
            fixed=event.fixed,
            version=event.version + 1,
        )
        self._events[event_id] = updated

        read_back = self.get_event(event_id)
        if read_back is None or read_back.version != updated.version:
            return ActionReceipt(
                operation_id=operation_id,
                state="unknown",
                reason="read_back_failed",
                next_step="reconcile",
                message="Calendar write could not be verified.",
            )

        return ActionReceipt(
            operation_id=operation_id,
            state="verified",
            reason="event_moved",
            next_step="done",
            evidence_type="read_back",
            target=read_back.event_id,
            resource_version=f"v{read_back.version}",
            message=f"Moved '{read_back.title}' and verified version v{read_back.version}.",
        )
