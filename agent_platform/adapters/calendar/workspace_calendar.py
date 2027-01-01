"""Translate the Calendar view's day request to the Workspace MCP read contract."""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from typing import Any, Protocol, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, model_validator

from agent_platform.host.mcp.workspace import WorkspaceMcpError


class CalendarReader(Protocol):
    async def read(
        self,
        tenant_id: str,
        user_id: str,
        connector_id: str,
        tool: str,
        arguments: dict[str, Any],
        /,
    ) -> dict[str, Any]: ...


class EventTime(BaseModel):
    model_config = ConfigDict(extra="ignore")
    dateTime: str | None = None
    date: str | None = None

    @model_validator(mode="after")
    def require_time(self) -> Self:
        if not self.dateTime and not self.date:
            raise ValueError("Event time is missing.")
        return self


class CalendarEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    summary: str = "(Untitled)"
    start: EventTime
    end: EventTime
    status: str | None = None


_CALENDAR_METADATA_KEYS = frozenset(
    {"accessRole", "summary", "defaultReminders", "updated", "kind"}
)


class CalendarPage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    events: list[CalendarEvent]
    nextPageToken: str | None = None

    @model_validator(mode="before")
    @classmethod
    def allow_omitted_empty_events(cls, data: Any) -> Any:
        """Accept Google MCP omitting `events` on empty days, never on malformed/error dicts."""
        if not isinstance(data, dict) or "events" in data:
            return data
        if "error" in data:
            return data
        if "timeZone" in data and (_CALENDAR_METADATA_KEYS & data.keys()):
            return {**data, "events": []}
        return data


def _payload(result: dict[str, Any]) -> dict[str, Any]:
    payload = result.get("structuredContent")
    if isinstance(payload, dict):
        return payload
    for block in result.get("content", []):
        if block.get("type") == "text":
            try:
                payload = json.loads(block["text"])
            except ValueError, KeyError:
                continue
            if isinstance(payload, dict):
                return payload
    raise WorkspaceMcpError("Google returned an unsupported calendar response.")


async def read_calendar_day(
    workspace: CalendarReader, tenant_id: str, user_id: str, local_date: str, timezone: str
) -> dict[str, Any]:
    day = date.fromisoformat(local_date)
    try:
        ZoneInfo(timezone)
    except ZoneInfoNotFoundError:
        raise ValueError("Unknown calendar timezone.") from None
    start = datetime.combine(day, time.min)
    arguments: dict[str, Any] = {
        "startTime": start.isoformat(),
        "endTime": (start + timedelta(days=1)).isoformat(),
        "timeZone": timezone,
        "orderBy": "startTime",
        "pageSize": 250,
    }
    events = []
    for _ in range(10):
        result = await workspace.read(
            tenant_id, user_id, "google-calendar", "list_events", arguments
        )
        page = CalendarPage.model_validate(_payload(result))
        events.extend(
            {
                "id": ev.id,
                "summary": ev.summary,
                "start": ev.start.dateTime or ev.start.date,
                "end": ev.end.dateTime or ev.end.date,
                "status": ev.status,
                "etag": None,
            }
            for ev in page.events
            if (ev.status or "").casefold() != "cancelled"
        )
        if not page.nextPageToken:
            return {"date": local_date, "timezone": timezone, "events": events}
        arguments["pageToken"] = page.nextPageToken
    raise WorkspaceMcpError("Calendar result exceeded its page limit.")
