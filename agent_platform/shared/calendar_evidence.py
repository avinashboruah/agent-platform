"""Small host-observed Calendar facts for conversation continuity, not live authority."""

from datetime import date as CalendarDate
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class CalendarReadEvidence(BaseModel):
    """Historical result metadata only: no event titles, bodies, tokens or error text."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source: Literal["google-calendar"] = "google-calendar"
    date: CalendarDate
    timezone: str = Field(min_length=1, max_length=64)
    observed_at: AwareDatetime
    status: Literal[
        "ok",
        "partial",
        "unavailable",
        "timeout",
        "not_connected",
        "blocked_by_privacy",
        "blocked_by_permission",
    ]
    returned_event_count: int | None = Field(default=None, ge=0, le=12)
    truncated: bool = False
