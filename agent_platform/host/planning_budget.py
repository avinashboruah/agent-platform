"""Per-request planning limits, checked between steps; no background cancellation."""

import math
import time
from collections.abc import Callable
from datetime import UTC, datetime

from agent_platform.host.errors import PlanningBudgetError


class PlanningBudget:
    LIMITS = {"memory": 1, "routing": 2, "planning": 2, "calendar": 1, "mcp": 3}

    def __init__(
        self,
        *,
        seconds: float = 60,
        deadline: datetime | None = None,
        now: datetime | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        tool_planning: bool = False,
    ):
        if not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("Planning budget seconds must be positive and finite.")
        remaining = seconds
        if deadline is not None:
            if deadline.tzinfo is None:
                raise ValueError("Planning deadline must include a timezone.")
            remaining = min(remaining, (deadline - (now or datetime.now(UTC))).total_seconds())
        self._clock = monotonic
        self._expires = monotonic() + remaining
        self._counts: dict[str, int] = {}
        self._limits = {**self.LIMITS, "planning": 4 if tool_planning else 2}

    def before_step(self, stage: str) -> None:
        if self._clock() >= self._expires:
            raise PlanningBudgetError(
                "Planning time limit reached; no further planning step was started."
            )
        if stage == "checkpoint":
            return
        limit = self._limits.get(stage)
        if limit is None:
            raise ValueError("Unknown planning stage.")
        count = self._counts.get(stage, 0)
        if count >= limit:
            raise PlanningBudgetError(f"Planning {stage} limit reached.")
        self._counts[stage] = count + 1
