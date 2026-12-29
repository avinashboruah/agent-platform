"""Bounded, user-confirmed answers for the five-question profile setup."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from agent_platform.shared.contracts import validate_timezone

Situation = Literal["working", "studying", "job_search", "business", "caregiving", "mixed"]
Obstacle = Literal["choosing", "starting", "switching", "remembering", "estimating", "changes"]
Support = Literal["next_action", "day_plan", "small_steps", "check_ins"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class GoalAnswer(StrictModel):
    goal_id: str | None = Field(default=None, min_length=1, max_length=128)
    version: int | None = Field(default=None, ge=1)
    title: str = Field(default="", max_length=200)
    target_date: str | None = None
    main: bool = False

    @field_validator("target_date")
    @classmethod
    def valid_date(cls, value: str | None) -> str | None:
        if value is not None:
            date.fromisoformat(value)
        return value


class RoutineAnswer(StrictModel):
    routine_id: str | None = Field(default=None, min_length=1, max_length=128)
    version: int | None = Field(default=None, ge=1)
    title: str = Field(default="", max_length=200)
    cadence: str = Field(default="", max_length=200)
    protection: Literal["fixed", "preferred"] = "preferred"


class WorkWindow(StrictModel):
    days: list[int] = Field(default_factory=list, max_length=7)
    start: str = Field(default="", pattern=r"^(?:(?:[01]\d|2[0-3]):[0-5]\d)?$")
    end: str = Field(default="", pattern=r"^(?:(?:[01]\d|2[0-3]):[0-5]\d)?$")

    @model_validator(mode="after")
    def valid_window(self):
        if len(set(self.days)) != len(self.days) or any(day not in range(7) for day in self.days):
            raise ValueError("Choose distinct weekdays from Monday (0) to Sunday (6).")
        if self.start and self.end and self.end <= self.start:
            raise ValueError(
                "End time must follow start time. Split overnight hours into two windows."
            )
        return self


class ProfileAnswers(StrictModel):
    preferred_name: str = Field(default="", max_length=80)
    timezone: str = "UTC"
    situations: list[Situation] = Field(default_factory=list, max_length=6)
    situation_details: str = Field(default="", max_length=500)
    goals: list[GoalAnswer] = Field(default_factory=list, max_length=3)
    help_choose_priority: bool = False
    day_pattern: Literal["unknown", "regular", "varies"] = "unknown"
    work_windows: list[WorkWindow] = Field(default_factory=list, max_length=7)
    routines: list[RoutineAnswer] = Field(default_factory=list, max_length=8)
    obstacles: list[Obstacle] = Field(default_factory=list, max_length=2)
    support: list[Support] = Field(default_factory=list, max_length=4)
    check_in: Literal["off", "day_start", "block_end", "custom", "later"] = "off"
    check_in_time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        return validate_timezone(value)

    @model_validator(mode="after")
    def consistent_answers(self):
        if sum(goal.main for goal in self.goals) > 1:
            raise ValueError("Choose at most one main goal.")
        for items in (self.situations, self.obstacles, self.support):
            if len(items) != len(set(items)):
                raise ValueError("Choices must not repeat.")
        for ids in (
            [g.goal_id for g in self.goals if g.goal_id],
            [r.routine_id for r in self.routines if r.routine_id],
        ):
            if len(ids) != len(set(ids)):
                raise ValueError("A record can only be linked once.")
        if self.day_pattern != "regular":
            self.work_windows = []
        if "check_ins" not in self.support:
            self.check_in = "off"
        if self.check_in != "custom":
            self.check_in_time = None
        goal_keys = [
            (" ".join(g.title.split()).casefold(), g.target_date) for g in self.goals if g.title
        ]
        routine_keys = [
            (
                " ".join(r.title.split()).casefold(),
                " ".join((r.cadence or "Not specified").split()).casefold(),
            )
            for r in self.routines
            if r.title
        ]
        if len(set(goal_keys)) != len(goal_keys) or len(set(routine_keys)) != len(routine_keys):
            raise ValueError("Choose each goal or commitment only once.")
        complete = [w for w in self.work_windows if w.days and w.start and w.end]
        for index, left in enumerate(complete):
            for right in complete[index + 1 :]:
                if (
                    set(left.days) & set(right.days)
                    and left.start < right.end
                    and right.start < left.end
                ):
                    raise ValueError("Usual work hours must not overlap on the same day.")
        return self


class ProfileWrite(StrictModel):
    expected_revision: int = Field(ge=0)
    action: Literal["draft", "confirm", "skip"]
    answers: ProfileAnswers | None = None

    @model_validator(mode="after")
    def needs_answers(self):
        if self.action != "skip" and self.answers is None:
            raise ValueError("Answers are required for saving.")
        if self.action == "confirm" and self.answers is not None:
            if self.answers.check_in == "custom" and self.answers.check_in_time is None:
                raise ValueError("Choose a time for your check-in preference or choose later.")
            if any(not goal.title for goal in self.answers.goals):
                raise ValueError("Add a name to each goal or remove the empty entry.")
            if any(not routine.title for routine in self.answers.routines):
                raise ValueError("Add a name to each commitment or remove the empty entry.")
            if any(
                not window.days or not window.start or not window.end
                for window in self.answers.work_windows
            ):
                raise ValueError("Finish or remove incomplete work hours before confirming.")
        return self


class ProfileClear(StrictModel):
    expected_revision: int = Field(ge=0)
