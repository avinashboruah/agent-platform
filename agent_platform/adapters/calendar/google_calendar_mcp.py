"""Google Calendar MCP 2.x stdio server with etag concurrency checks and read-back."""

from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from agent_platform.adapters.calendar.google_calendar_auth import (
    load_google_calendar_credentials,
)
from agent_platform.shared.contracts import validate_timezone


def _build_calendar_service() -> Any:
    from googleapiclient.discovery import build

    creds = load_google_calendar_credentials()
    return build("calendar", "v3", credentials=creds, cache_discovery=False)


def _day_bounds_iso(local_date: str, timezone: str) -> tuple[str, str]:
    parsed_date = date.fromisoformat(local_date)
    tz_name = validate_timezone(timezone)
    tz = ZoneInfo(tz_name)
    start = datetime.combine(parsed_date, time.min, tzinfo=tz)
    end = start + timedelta(days=1)
    return start.isoformat(), end.isoformat()


def list_events_impl(
    service: Any,
    *,
    local_date: str,
    timezone: str = "Asia/Kolkata",
) -> str:
    """List events for one local day from the primary calendar."""
    time_min, time_max = _day_bounds_iso(local_date, timezone)
    resp = (
        service.events()
        .list(
            calendarId="primary",
            timeMin=time_min,
            timeMax=time_max,
            singleEvents=True,
            orderBy="startTime",
            maxResults=50,
        )
        .execute()
    )
    items = [
        {
            "id": ev.get("id"),
            "summary": ev.get("summary", "(Untitled)"),
            "start": ev.get("start", {}).get("dateTime") or ev.get("start", {}).get("date"),
            "end": ev.get("end", {}).get("dateTime") or ev.get("end", {}).get("date"),
            "etag": ev.get("etag"),
        }
        for ev in resp.get("items", [])
    ]
    return json.dumps({"date": local_date, "timezone": timezone, "events": items})


def create_event_impl(
    service: Any,
    *,
    summary: str,
    start_iso: str,
    end_iso: str,
    timezone: str = "Asia/Kolkata",
) -> str:
    """Create a calendar event and read back the saved ID and etag."""
    tz_name = validate_timezone(timezone)
    cleaned = summary.strip()
    if not cleaned:
        raise ValueError("Event summary cannot be blank.")
    start_dt = datetime.fromisoformat(start_iso)
    end_dt = datetime.fromisoformat(end_iso)
    if start_dt.tzinfo is None or end_dt.tzinfo is None or end_dt <= start_dt:
        raise ValueError("Start and end must be timezone-aware with end > start.")
    created = (
        service.events()
        .insert(
            calendarId="primary",
            body={
                "summary": cleaned,
                "start": {"dateTime": start_dt.isoformat(), "timeZone": tz_name},
                "end": {"dateTime": end_dt.isoformat(), "timeZone": tz_name},
            },
        )
        .execute()
    )
    verified = service.events().get(calendarId="primary", eventId=created["id"]).execute()
    return json.dumps(
        {
            "id": verified.get("id"),
            "summary": verified.get("summary"),
            "start": verified.get("start", {}).get("dateTime"),
            "end": verified.get("end", {}).get("dateTime"),
            "etag": verified.get("etag"),
        }
    )


def move_event_impl(
    service: Any,
    *,
    event_id: str,
    expected_etag: str,
    new_start_iso: str,
    new_end_iso: str,
    timezone: str = "Asia/Kolkata",
) -> str:
    """Move an event only if its live etag matches `expected_etag`, then read back."""
    tz_name = validate_timezone(timezone)
    start_dt = datetime.fromisoformat(new_start_iso)
    end_dt = datetime.fromisoformat(new_end_iso)
    if start_dt.tzinfo is None or end_dt.tzinfo is None or end_dt <= start_dt:
        raise ValueError("New start and end must be timezone-aware with end > start.")
    current = service.events().get(calendarId="primary", eventId=event_id).execute()
    if current.get("etag") != expected_etag:
        raise ValueError("Event was modified elsewhere (stale etag); refusing blind overwrite.")
    current["start"] = {"dateTime": start_dt.isoformat(), "timeZone": tz_name}
    current["end"] = {"dateTime": end_dt.isoformat(), "timeZone": tz_name}
    updated = (
        service.events().update(calendarId="primary", eventId=event_id, body=current).execute()
    )
    verified = service.events().get(calendarId="primary", eventId=updated["id"]).execute()
    return json.dumps(
        {
            "id": verified.get("id"),
            "summary": verified.get("summary"),
            "start": verified.get("start", {}).get("dateTime"),
            "end": verified.get("end", {}).get("dateTime"),
            "etag": verified.get("etag"),
        }
    )


def run_server() -> None:
    """Run the Google Calendar MCP 2.x stdio server."""
    from mcp.server.mcpserver import MCPServer

    server = MCPServer("google-calendar")

    @server.tool()
    def list_events(local_date: str, timezone: str = "Asia/Kolkata") -> str:
        """List events for a local YYYY-MM-DD date from the user's primary calendar."""
        return list_events_impl(_build_calendar_service(), local_date=local_date, timezone=timezone)

    @server.tool()
    def create_event(
        summary: str,
        start_iso: str,
        end_iso: str,
        timezone: str = "Asia/Kolkata",
    ) -> str:
        """Create a primary calendar event after host approval and verify via read-back."""
        return create_event_impl(
            _build_calendar_service(),
            summary=summary,
            start_iso=start_iso,
            end_iso=end_iso,
            timezone=timezone,
        )

    @server.tool()
    def move_event(
        event_id: str,
        expected_etag: str,
        new_start_iso: str,
        new_end_iso: str,
        timezone: str = "Asia/Kolkata",
    ) -> str:
        """Move a primary calendar event if etag matches, then verify via read-back."""
        return move_event_impl(
            _build_calendar_service(),
            event_id=event_id,
            expected_etag=expected_etag,
            new_start_iso=new_start_iso,
            new_end_iso=new_end_iso,
            timezone=timezone,
        )

    server.run(transport="stdio")


def google_calendar_stdio_params() -> Any:
    """Build safe StdioServerParameters passing only minimal OS keyring env vars."""
    from mcp import StdioServerParameters

    allowed = ("HOME", "PATH", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR")
    safe_env = {k: os.environ[k] for k in allowed if k in os.environ}
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "agent_platform.adapters.calendar.google_calendar_mcp"],
        env=safe_env,
    )


if __name__ == "__main__":
    run_server()
