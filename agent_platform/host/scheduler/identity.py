"""Version-one reminder identity rules, also used by migration 0009.

Keep these rules stable; a future identity change requires a new migration.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

RESERVING_STATES = ("active", "snoozed", "paused")


def normalized_title(title: str) -> str:
    return " ".join(title.split()).casefold()


def schedule_key(
    *, recurrence: str, scheduled_for: datetime, timezone: str, local_time: str | None = None
) -> str:
    if recurrence == "daily":
        wall_time = local_time or scheduled_for.astimezone(ZoneInfo(timezone)).strftime("%H:%M")
        return f"daily:{timezone}:{wall_time}"
    return f"once:{scheduled_for.astimezone(UTC).isoformat()}"


def equivalent_settings(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    def message(row: Mapping[str, Any]) -> str:
        text = " ".join(row["message"].split())
        # Title-generated messages follow the title's case/whitespace identity.
        return "" if normalized_title(text) == normalized_title(row["title"]) else text

    def expiry(row: Mapping[str, Any]) -> str | None:
        value = row.get("expires_at")
        if value is None:
            return None
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value)
        return parsed.astimezone(UTC).isoformat()

    return (
        message(left) == message(right)
        and expiry(left) == expiry(right)
        and all(
            left.get(key) == right.get(key)
            for key in ("timezone", "channel", "quiet_start", "quiet_end")
        )
    )
