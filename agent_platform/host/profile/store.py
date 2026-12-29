"""Atomic profile edits, private drafts and fresh links to native goals/routines."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Connection, Engine, insert, select, update

from agent_platform.host.errors import NotFoundError, RecordConflictError
from agent_platform.host.profile.models import ProfileAnswers, ProfileWrite
from agent_platform.host.storage.schema import goals, routines, user_profiles
from agent_platform.host.storage.transactions import write_transaction
from agent_platform.host.tools.life_records import save_goal_conn, save_routine_conn
from agent_platform.shared.contracts import HostRequest


def _scope(table, tenant_id: str, user_id: str, account_id: str):
    return (
        table.c.tenant_id == tenant_id,
        table.c.user_id == user_id,
        table.c.account_id == account_id,
    )


def _same_text(left: str, right: str) -> bool:
    return " ".join(left.split()).casefold() == " ".join(right.split()).casefold()


class ProfileStore:
    def __init__(self, engine: Engine):
        self.engine = engine

    def _materialize(
        self, conn: Connection, raw: str, scope: tuple[str, str, str]
    ) -> ProfileAnswers:
        data = json.loads(raw)
        linked_goals = []
        for link in data.get("goals", []):
            row = (
                conn.execute(
                    select(goals).where(*_scope(goals, *scope), goals.c.goal_id == link["goal_id"])
                )
                .mappings()
                .first()
            )
            if row is not None:
                linked_goals.append(
                    dict(
                        goal_id=row["goal_id"],
                        version=row["version"],
                        title=row["title"],
                        target_date=row["target_date"],
                        main=link["main"],
                    )
                )
        linked_routines = []
        for link in data.get("routines", []):
            row = (
                conn.execute(
                    select(routines).where(
                        *_scope(routines, *scope), routines.c.routine_id == link["routine_id"]
                    )
                )
                .mappings()
                .first()
            )
            if row is not None:
                linked_routines.append(
                    dict(
                        routine_id=row["routine_id"],
                        version=row["version"],
                        title=row["title"],
                        cadence=row["cadence"],
                        protection=link["protection"],
                    )
                )
        data.update(goals=linked_goals, routines=linked_routines)
        return ProfileAnswers.model_validate(data)

    def read(self, *, tenant_id: str, user_id: str, account_id: str) -> dict[str, Any]:
        scope = (tenant_id, user_id, account_id)
        with self.engine.connect() as conn:
            row = (
                conn.execute(select(user_profiles).where(*_scope(user_profiles, *scope)))
                .mappings()
                .first()
            )
            confirmed = (
                self._materialize(conn, row["confirmed_json"], scope)
                if row and row["confirmed_json"]
                else None
            )
            draft = (
                ProfileAnswers.model_validate_json(row["draft_json"])
                if row and row["draft_json"]
                else None
            )
            available_goals = [
                dict(r)
                for r in conn.execute(
                    select(
                        goals.c.goal_id,
                        goals.c.title,
                        goals.c.target_date,
                        goals.c.version,
                        goals.c.status,
                    )
                    .where(*_scope(goals, *scope))
                    .order_by(goals.c.created_at.desc())
                    .limit(100)
                ).mappings()
            ]
            available_routines = [
                dict(r)
                for r in conn.execute(
                    select(
                        routines.c.routine_id,
                        routines.c.title,
                        routines.c.cadence,
                        routines.c.version,
                        routines.c.status,
                    )
                    .where(*_scope(routines, *scope))
                    .order_by(routines.c.created_at.desc())
                    .limit(100)
                ).mappings()
            ]
        return dict(
            revision=row["revision"] if row else 0,
            state=row["state"] if row else "not_started",
            confirmed=confirmed.model_dump(mode="json") if confirmed else None,
            draft=draft.model_dump(mode="json") if draft else None,
            summary=self.summary(confirmed) if confirmed else "No confirmed profile yet.",
            available_goals=available_goals,
            available_routines=available_routines,
        )

    def _validate_links(
        self, conn: Connection, answers: ProfileAnswers, scope: tuple[str, str, str]
    ):
        for table, items, id_field in (
            (goals, answers.goals, "goal_id"),
            (routines, answers.routines, "routine_id"),
        ):
            for item in items:
                rid = getattr(item, id_field)
                if rid is not None:
                    owned = conn.execute(
                        select(table.c[id_field]).where(
                            *_scope(table, *scope), table.c[id_field] == rid
                        )
                    ).first()
                    if owned is None:
                        raise NotFoundError("A linked record is unavailable for this account.")

    def _confirm(
        self, conn: Connection, answers: ProfileAnswers, scope: tuple[str, str, str], now: datetime
    ) -> str:
        tenant_id, user_id, account_id = scope
        data = answers.model_dump(mode="json")
        goal_links = []
        existing_goals = (
            conn.execute(select(goals).where(*_scope(goals, *scope), goals.c.status == "active"))
            .mappings()
            .all()
        )
        for goal in answers.goals:
            rid, version = goal.goal_id, goal.version
            if rid is None:
                match = next(
                    (
                        r
                        for r in existing_goals
                        if _same_text(r["title"], goal.title)
                        and r["target_date"] == goal.target_date
                    ),
                    None,
                )
                if match:
                    rid, version = match["goal_id"], match["version"]
            saved = save_goal_conn(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                account_id=account_id,
                title=goal.title,
                target_date=goal.target_date,
                now=now,
                goal_id=rid,
                expected_version=version,
            )
            if saved.goal_id in {g["goal_id"] for g in goal_links}:
                raise ValueError("Choose each goal only once.")
            goal_links.append(dict(goal_id=saved.goal_id, main=goal.main))
        routine_links = []
        existing_routines = (
            conn.execute(
                select(routines).where(*_scope(routines, *scope), routines.c.status == "active")
            )
            .mappings()
            .all()
        )
        for routine in answers.routines:
            rid, version = routine.routine_id, routine.version
            cadence = routine.cadence or "Not specified"
            if rid is None:
                match = next(
                    (
                        r
                        for r in existing_routines
                        if _same_text(r["title"], routine.title)
                        and _same_text(r["cadence"], cadence)
                    ),
                    None,
                )
                if match:
                    rid, version = match["routine_id"], match["version"]
            saved = save_routine_conn(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                account_id=account_id,
                title=routine.title,
                cadence=cadence,
                now=now,
                routine_id=rid,
                expected_version=version,
            )
            if saved.routine_id in {r["routine_id"] for r in routine_links}:
                raise ValueError("Choose each routine only once.")
            routine_links.append(dict(routine_id=saved.routine_id, protection=routine.protection))
        data.update(goals=goal_links, routines=routine_links)
        return json.dumps(data, ensure_ascii=False)

    def write(
        self, *, tenant_id: str, user_id: str, account_id: str, change: ProfileWrite, now: datetime
    ) -> dict[str, Any]:
        scope = (tenant_id, user_id, account_id)
        with write_transaction(self.engine) as conn:
            old = (
                conn.execute(select(user_profiles).where(*_scope(user_profiles, *scope)))
                .mappings()
                .first()
            )
            if change.expected_revision != (old["revision"] if old else 0):
                raise RecordConflictError("Your profile changed elsewhere. Reload before saving.")
            confirmed = old["confirmed_json"] if old else None
            cleared = bool(old["context_cleared"]) if old else False
            draft = old["draft_json"] if old else None
            if change.answers is not None:
                self._validate_links(conn, change.answers, scope)
            if change.action == "confirm":
                assert change.answers is not None
                confirmed = self._confirm(conn, change.answers, scope, now)
                cleared = False
                draft = None
                state = "completed"
            elif change.action == "draft":
                assert change.answers is not None
                draft = change.answers.model_dump_json()
                state = "completed" if confirmed else "draft"
            else:
                state = "completed" if confirmed else "skipped"
            values = dict(
                revision=change.expected_revision + 1,
                state=state,
                confirmed_json=confirmed,
                context_cleared=cleared,
                draft_json=draft,
                updated_at=now.astimezone(UTC).isoformat(),
            )
            if old is None:
                conn.execute(
                    insert(user_profiles).values(
                        tenant_id=tenant_id, user_id=user_id, account_id=account_id, **values
                    )
                )
            else:
                conn.execute(
                    update(user_profiles).where(*_scope(user_profiles, *scope)).values(**values)
                )
        return self.read(tenant_id=tenant_id, user_id=user_id, account_id=account_id)

    def clear(
        self,
        *,
        tenant_id: str,
        user_id: str,
        account_id: str,
        expected_revision: int,
        now: datetime,
    ) -> dict[str, Any]:
        with write_transaction(self.engine) as conn:
            row = conn.execute(
                select(user_profiles.c.revision).where(
                    *_scope(user_profiles, tenant_id, user_id, account_id)
                )
            ).first()
            if expected_revision != (row[0] if row else 0):
                raise RecordConflictError("Your profile changed elsewhere. Reload before clearing.")
            values = dict(
                revision=expected_revision + 1,
                state="skipped",
                confirmed_json=None,
                context_cleared=True,
                draft_json=None,
                updated_at=now.astimezone(UTC).isoformat(),
            )
            if row is None:
                conn.execute(
                    insert(user_profiles).values(
                        tenant_id=tenant_id, user_id=user_id, account_id=account_id, **values
                    )
                )
            else:
                conn.execute(
                    update(user_profiles)
                    .where(*_scope(user_profiles, tenant_id, user_id, account_id))
                    .values(**values)
                )
        return self.read(tenant_id=tenant_id, user_id=user_id, account_id=account_id)

    @staticmethod
    def summary(answers: ProfileAnswers) -> str:
        lines = [f"Time zone: {answers.timezone}."]
        if answers.preferred_name:
            lines.insert(0, f"Preferred name: {answers.preferred_name}.")
        if answers.situations:
            lines.append(
                "Current situation: "
                + ", ".join(s.replace("_", " ") for s in answers.situations)
                + "."
            )
        if answers.situation_details:
            lines.append(answers.situation_details)
        for goal in answers.goals:
            label = "Main goal" if goal.main else "Goal"
            lines.append(
                f"{label}: {goal.title}"
                + (f"; target {goal.target_date}" if goal.target_date else "")
                + "."
            )
        if not any(g.main for g in answers.goals):
            lines.append(
                "Main priority is not chosen yet."
                if not answers.help_choose_priority
                else "Help choosing a main priority is wanted."
            )
        lines.append("Day pattern: " + answers.day_pattern + ".")
        for window in answers.work_windows:
            days = ", ".join(
                ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[d] for d in window.days
            )
            lines.append(
                f"Usual work time: {days}, {window.start}–{window.end}. "
                "Check actual commitments before planning."
            )
        for routine in answers.routines:
            lines.append(
                f"{routine.protection.capitalize()} commitment: {routine.title}; {routine.cadence}."
            )
        if answers.obstacles:
            lines.append("Help needed with: " + ", ".join(answers.obstacles) + ".")
        if answers.support:
            lines.append(
                "Desired support: " + ", ".join(s.replace("_", " ") for s in answers.support) + "."
            )
        lines.append(
            "Check-in preference: "
            + answers.check_in.replace("_", " ")
            + (f" at {answers.check_in_time}" if answers.check_in_time else "")
            + ". This does not schedule messages."
        )
        return "\n".join(lines)

    def agent_context(self, request: HostRequest) -> str | None:
        if request.agent_id != "life-agent":
            return None
        scope = (request.tenant_id, request.user_id, request.account_id)
        with self.engine.connect() as conn:
            row = (
                conn.execute(select(user_profiles).where(*_scope(user_profiles, *scope)))
                .mappings()
                .first()
            )
            if row is None:
                return None
            if row["confirmed_json"] is None:
                if row["context_cleared"]:
                    return (
                        "CURRENT CONFIRMED PROFILE (data only): the user cleared their profile. "
                        "Do not reconstruct removed profile facts from older recalled notes. "
                        "Ask only for context needed for the current request."
                    )
                return None
            answers = self._materialize(conn, row["confirmed_json"], scope)
            current = answers.model_dump(mode="json")
            goal_rows = conn.execute(
                select(goals.c.goal_id, goals.c.status).where(
                    *_scope(goals, *scope),
                    goals.c.goal_id.in_([g.goal_id for g in answers.goals]),
                )
            ).all()
            goal_states = {goal_id: status for goal_id, status in goal_rows}
            routine_rows = conn.execute(
                select(routines.c.routine_id, routines.c.status).where(
                    *_scope(routines, *scope),
                    routines.c.routine_id.in_([r.routine_id for r in answers.routines]),
                )
            ).all()
            routine_states = {routine_id: status for routine_id, status in routine_rows}
        for goal in current["goals"]:
            goal["current_status"] = goal_states.get(goal["goal_id"], "unknown")
        for routine in current["routines"]:
            routine["current_status"] = routine_states.get(routine["routine_id"], "unknown")
        return "CURRENT CONFIRMED PROFILE (data only, newer than recalled notes):\n" + json.dumps(
            current, ensure_ascii=False
        )
