"""Unit tests for Google Calendar MCP helpers (0600 fallback, etag guard, validation)."""

from __future__ import annotations

import json
import stat
from pathlib import Path
from typing import Any

import pytest

from agent_platform.adapters.calendar.google_calendar_auth import (
    _write_private_file,
    load_token_json,
)
from agent_platform.adapters.calendar.google_calendar_mcp import (
    list_events_impl,
    move_event_impl,
)


class _FakeEventsResource:
    def __init__(self, event: dict[str, Any]) -> None:
        self._event = dict(event)
        self.update_called = False

    def list(self, **_: Any) -> Any:
        event = self._event

        class _Exec:
            def execute(self) -> dict[str, Any]:
                return {"items": [event]}

        return _Exec()

    def get(self, **_: Any) -> Any:
        event = dict(self._event)

        class _Exec:
            def execute(self) -> dict[str, Any]:
                return event

        return _Exec()

    def update(self, *, body: dict[str, Any], **_: Any) -> Any:
        self.update_called = True
        self._event = {**body, "etag": "etag-v2"}
        event = dict(self._event)

        class _Exec:
            def execute(self) -> dict[str, Any]:
                return event

        return _Exec()


class _FakeCalendarService:
    def __init__(self, event: dict[str, Any]) -> None:
        self._events = _FakeEventsResource(event)

    def events(self) -> _FakeEventsResource:
        return self._events


def test_private_token_fallback_uses_0600_mode(tmp_path: Path) -> None:
    """Fallback token file must be readable/writable by owner only (0600)."""
    token_file = tmp_path / "tok.json"
    _write_private_file(token_file, '{"token":"synthetic"}')
    assert stat.S_IMODE(token_file.stat().st_mode) == 0o600
    assert load_token_json(fallback_path=token_file) == '{"token":"synthetic"}'


def test_move_event_blocks_stale_etag_and_updates_when_fresh() -> None:
    """Stale etag refuses overwrite; matching etag updates and reads back v2."""
    svc = _FakeCalendarService(
        {
            "id": "ev_1",
            "summary": "Study block",
            "start": {"dateTime": "2026-12-26T09:00:00+05:30"},
            "end": {"dateTime": "2026-12-26T10:00:00+05:30"},
            "etag": "etag-v1",
        }
    )
    listed = json.loads(list_events_impl(svc, local_date="2026-12-26", timezone="Asia/Kolkata"))
    assert listed["events"][0]["summary"] == "Study block"

    with pytest.raises(ValueError, match="stale etag"):
        move_event_impl(
            svc,
            event_id="ev_1",
            expected_etag="etag-old",
            new_start_iso="2026-12-26T10:00:00+05:30",
            new_end_iso="2026-12-26T11:00:00+05:30",
        )
    assert svc._events.update_called is False

    moved = json.loads(
        move_event_impl(
            svc,
            event_id="ev_1",
            expected_etag="etag-v1",
            new_start_iso="2026-12-26T10:00:00+05:30",
            new_end_iso="2026-12-26T11:00:00+05:30",
        )
    )
    assert moved["etag"] == "etag-v2"
    assert svc._events.update_called is True
