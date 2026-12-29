"""Deterministic occurrence claiming, pre-dispatch gates, delivery, and reconciliation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, and_, or_, select, update

from agent_platform.adapters.notifications.fake import NotificationProvider, NotificationRequest
from agent_platform.host.permissions.policy import evaluate_policy
from agent_platform.host.scheduler.reminders import schedule_next_daily_occurrence
from agent_platform.host.storage.schema import coaching_settings, reminder_occurrences, reminders


def _iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def _parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def is_in_quiet_hours(local_dt: datetime, quiet_start: str | None, quiet_end: str | None) -> bool:
    """Return True if local wall-clock time falls inside `[quiet_start, quiet_end)`."""
    if not quiet_start or not quiet_end:
        return False
    current = local_dt.strftime("%H:%M")
    if quiet_start == quiet_end:
        return False
    if quiet_start < quiet_end:
        return quiet_start <= current < quiet_end
    # Overnight window (e.g. 22:00 -> 07:00).
    return current >= quiet_start or current < quiet_end


@dataclass(frozen=True, slots=True)
class ClaimedOccurrence:
    """Leased occurrence owned by one worker generation."""

    occurrence_id: str
    reminder_id: str
    tenant_id: str
    user_id: str
    schedule_revision: int
    intended_for: str
    occurrence_key: str
    worker_id: str
    claim_generation: int


@dataclass(frozen=True, slots=True)
class DispatchResult:
    """Final recorded state after gates and optional provider dispatch."""

    occurrence_id: str
    state: str
    reason: str
    external_id: str | None = None


@dataclass(frozen=True, slots=True)
class MissedSummary:
    """Single consolidated summary for occurrences missed while offline."""

    count: int
    occurrence_ids: tuple[str, ...]
    titles: tuple[str, ...]
    message: str


def claim_due_occurrence(
    engine: Engine,
    *,
    occurrence_id: str,
    worker_id: str,
    now: datetime,
    lease_duration: timedelta = timedelta(seconds=60),
) -> ClaimedOccurrence | None:
    """Atomically claim a due occurrence, or reclaim an expired pre-dispatch lease."""
    now_utc = _iso_utc(now)
    lease_until = _iso_utc(now + lease_duration)
    with engine.begin() as conn:
        # Never reclaim `dispatching`, `accepted`, `delivered`, `unknown`, `blocked`, or `skipped`.
        res = conn.execute(
            update(reminder_occurrences)
            .where(
                and_(
                    reminder_occurrences.c.occurrence_id == occurrence_id,
                    reminder_occurrences.c.intended_for <= now_utc,
                    reminder_occurrences.c.skipped == 0,
                    or_(
                        reminder_occurrences.c.state == "scheduled",
                        and_(
                            reminder_occurrences.c.state == "claimed",
                            reminder_occurrences.c.lease_expires_at.is_not(None),
                            reminder_occurrences.c.lease_expires_at <= now_utc,
                        ),
                    ),
                )
            )
            .values(
                state="claimed",
                worker_id=worker_id,
                lease_expires_at=lease_until,
                claim_generation=reminder_occurrences.c.claim_generation + 1,
                updated_at=now_utc,
            )
        )
        if res.rowcount != 1:
            return None
        row = conn.execute(
            select(reminder_occurrences).where(
                reminder_occurrences.c.occurrence_id == occurrence_id
            )
        ).one()
        m = row._mapping
        return ClaimedOccurrence(
            occurrence_id=m["occurrence_id"],
            reminder_id=m["reminder_id"],
            tenant_id=m["tenant_id"],
            user_id=m["user_id"],
            schedule_revision=m["schedule_revision"],
            intended_for=m["intended_for"],
            occurrence_key=m["occurrence_key"],
            worker_id=m["worker_id"],
            claim_generation=m["claim_generation"],
        )


def dispatch_occurrence(
    engine: Engine,
    *,
    claim: ClaimedOccurrence,
    notifier: NotificationProvider,
    now: datetime,
) -> DispatchResult:
    """Recheck every gate immediately before dispatch, call provider outside DB lock, record."""
    stamp = _iso_utc(now)
    operation_id = f"op_rem_{uuid4().hex}"
    req: NotificationRequest | None = None

    with engine.begin() as conn:
        occ_row = conn.execute(
            select(reminder_occurrences).where(
                and_(
                    reminder_occurrences.c.occurrence_id == claim.occurrence_id,
                    reminder_occurrences.c.tenant_id == claim.tenant_id,
                    reminder_occurrences.c.user_id == claim.user_id,
                )
            )
        ).first()
        if occ_row is None:
            return DispatchResult(claim.occurrence_id, "blocked", "occurrence_missing")
        occ = occ_row._mapping

        if (
            occ["state"] != "claimed"
            or occ["worker_id"] != claim.worker_id
            or occ["claim_generation"] != claim.claim_generation
        ):
            return DispatchResult(claim.occurrence_id, "blocked", "stale_lease")

        if occ["lease_expires_at"] is None or now.astimezone(UTC) >= _parse_iso(
            occ["lease_expires_at"]
        ):
            return DispatchResult(claim.occurrence_id, "blocked", "lease_expired")

        rem_row = conn.execute(
            select(reminders).where(
                and_(
                    reminders.c.reminder_id == claim.reminder_id,
                    reminders.c.tenant_id == claim.tenant_id,
                    reminders.c.user_id == claim.user_id,
                )
            )
        ).first()

        block_reason: str | None = None
        if rem_row is None:
            block_reason = "reminder_missing"
        else:
            rem: Any = rem_row._mapping
            if occ["skipped"]:
                block_reason = "user_skipped"
            elif rem["state"] in {"cancelled", "paused"}:
                block_reason = f"reminder_{rem['state']}"
            elif rem["revision"] != claim.schedule_revision:
                block_reason = "stale_revision"
            elif rem["expires_at"] is not None and now.astimezone(UTC) >= _parse_iso(
                rem["expires_at"]
            ):
                block_reason = "expired"
            elif rem["kind"] == "checkin":
                paused_row = conn.execute(
                    select(coaching_settings.c.coaching_paused).where(
                        and_(
                            coaching_settings.c.tenant_id == rem["tenant_id"],
                            coaching_settings.c.user_id == rem["user_id"],
                            coaching_settings.c.account_id == rem["account_id"],
                        )
                    )
                ).first()
                if paused_row is not None and paused_row[0] == 1:
                    block_reason = "coaching_paused"

            if block_reason is None:
                local_dt = now.astimezone(ZoneInfo(rem["timezone"]))
                if is_in_quiet_hours(local_dt, rem["quiet_start"], rem["quiet_end"]):
                    block_reason = "quiet_hours"

            if block_reason is None:
                policy = evaluate_policy(
                    conn,
                    tenant_id=rem["tenant_id"],
                    user_id=rem["user_id"],
                    agent_id=rem["agent_id"],
                    account_id=rem["account_id"],
                    tool_name="notifications.send",
                )
                if policy != "allow_auto":
                    block_reason = "permission_denied"

            if block_reason is None:
                conn.execute(
                    update(reminder_occurrences)
                    .where(
                        and_(
                            reminder_occurrences.c.occurrence_id == claim.occurrence_id,
                            reminder_occurrences.c.state == "claimed",
                            reminder_occurrences.c.claim_generation == claim.claim_generation,
                        )
                    )
                    .values(state="dispatching", operation_id=operation_id, updated_at=stamp)
                )
                req = NotificationRequest(
                    operation_id=operation_id,
                    occurrence_key=claim.occurrence_key,
                    channel=rem["channel"],
                    title=rem["title"],
                    message=rem["message"],
                )

        if block_reason is not None:
            conn.execute(
                update(reminder_occurrences)
                .where(
                    and_(
                        reminder_occurrences.c.occurrence_id == claim.occurrence_id,
                        reminder_occurrences.c.claim_generation == claim.claim_generation,
                    )
                )
                .values(state="blocked", reason=block_reason, updated_at=stamp)
            )
            return DispatchResult(claim.occurrence_id, "blocked", block_reason)

    assert req is not None
    # Execute provider call strictly outside any SQLite write lock.
    try:
        outcome = notifier.send(req)
        final_state = outcome.state
        final_reason = outcome.reason
        ext_id = outcome.external_id
    except Exception:
        final_state = "unknown"
        final_reason = "provider_exception"
        ext_id = None

    with engine.begin() as conn:
        conn.execute(
            update(reminder_occurrences)
            .where(
                and_(
                    reminder_occurrences.c.occurrence_id == claim.occurrence_id,
                    reminder_occurrences.c.claim_generation == claim.claim_generation,
                )
            )
            .values(
                state=final_state,
                external_id=ext_id,
                reason=final_reason,
                updated_at=_iso_utc(now),
            )
        )
    if final_state in {"accepted", "delivered"}:
        schedule_next_daily_occurrence(
            engine,
            reminder_id=claim.reminder_id,
            after_utc=_parse_iso(claim.intended_for),
            now=now,
        )
    return DispatchResult(claim.occurrence_id, final_state, final_reason, ext_id)


def reconcile_missed_occurrences(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    now: datetime,
    grace: timedelta = timedelta(minutes=15),
    account_id: str | None = None,
    agent_id: str | None = None,
    channel: str | None = None,
) -> MissedSummary:
    """Summarize overdue un-dispatched occurrences instead of firing a stale alert burst."""
    cutoff = _iso_utc(now - grace)
    stamp = _iso_utc(now)
    scope = []
    if account_id is not None:
        scope.append(reminders.c.account_id == account_id)
    if agent_id is not None:
        scope.append(reminders.c.agent_id == agent_id)
    if channel is not None:
        scope.append(reminders.c.channel == channel)
    with engine.begin() as conn:
        rows = conn.execute(
            select(
                reminder_occurrences.c.occurrence_id,
                reminders.c.title,
            )
            .join(reminders, reminders.c.reminder_id == reminder_occurrences.c.reminder_id)
            .where(
                and_(
                    reminder_occurrences.c.tenant_id == tenant_id,
                    reminder_occurrences.c.user_id == user_id,
                    or_(
                        reminder_occurrences.c.state == "scheduled",
                        and_(
                            reminder_occurrences.c.state == "claimed",
                            reminder_occurrences.c.lease_expires_at <= stamp,
                        ),
                    ),
                    reminder_occurrences.c.skipped == 0,
                    reminder_occurrences.c.intended_for < cutoff,
                    reminders.c.state.in_(["active", "snoozed"]),
                    reminder_occurrences.c.schedule_revision == reminders.c.revision,
                    *scope,
                )
            )
            .order_by(reminder_occurrences.c.intended_for.asc())
        ).all()
        if not rows:
            return MissedSummary(0, (), (), "No missed reminders.")
        ids = tuple(r[0] for r in rows)
        titles = tuple(r[1] for r in rows)
        conn.execute(
            update(reminder_occurrences)
            .where(reminder_occurrences.c.occurrence_id.in_(ids))
            .values(state="missed_summarized", reason="missed_while_offline", updated_at=stamp)
        )
        msg = f"Missed {len(ids)} reminder(s) while offline: " + ", ".join(titles)
        return MissedSummary(len(ids), ids, titles, msg)
