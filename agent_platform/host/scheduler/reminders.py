"""Owner-scoped reminder CRUD, snooze, skip, cancel, and coaching pause settings."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, and_, insert, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from agent_platform.host.errors import NotFoundError
from agent_platform.host.storage.schema import coaching_settings, reminder_occurrences, reminders
from agent_platform.shared.contracts import validate_timezone

ReminderKind = Literal["reminder", "checkin"]
Recurrence = Literal["once", "daily"]

_HHMM_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


def _iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def _validate_hhmm(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    if not _HHMM_RE.match(value):
        raise ValueError(f"{field_name} must be HH:MM in 24-hour format")
    return value


def occurrence_key_for(
    *,
    tenant_id: str,
    user_id: str,
    reminder_id: str,
    schedule_revision: int,
    intended_for: datetime,
    channel: str,
) -> str:
    """Build the deterministic unique occurrence key."""
    return (
        f"{tenant_id}:{user_id}:{reminder_id}:r{schedule_revision}:"
        f"{_iso_utc(intended_for)}:{channel}"
    )


@dataclass(frozen=True, slots=True)
class ReminderRecord:
    """Authoritative schedule row owned by `host.db`."""

    reminder_id: str
    tenant_id: str
    user_id: str
    account_id: str
    agent_id: str
    title: str
    message: str
    kind: str
    timezone: str
    scheduled_for: str
    local_time: str
    recurrence: str
    revision: int
    state: str
    quiet_start: str | None
    quiet_end: str | None
    expires_at: str | None
    channel: str
    trigger_sync_pending: bool


def _row_to_reminder(row: Any) -> ReminderRecord:
    m = row._mapping
    return ReminderRecord(
        reminder_id=m["reminder_id"],
        tenant_id=m["tenant_id"],
        user_id=m["user_id"],
        account_id=m["account_id"],
        agent_id=m["agent_id"],
        title=m["title"],
        message=m["message"],
        kind=m["kind"],
        timezone=m["timezone"],
        scheduled_for=m["scheduled_for"],
        local_time=m["local_time"],
        recurrence=m["recurrence"],
        revision=m["revision"],
        state=m["state"],
        quiet_start=m["quiet_start"],
        quiet_end=m["quiet_end"],
        expires_at=m["expires_at"],
        channel=m["channel"],
        trigger_sync_pending=bool(m["trigger_sync_pending"]),
    )


def create_reminder(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    account_id: str,
    title: str,
    message: str,
    timezone: str,
    scheduled_for: datetime,
    now: datetime,
    agent_id: str = "life-agent",
    kind: ReminderKind = "reminder",
    recurrence: Recurrence = "once",
    quiet_start: str | None = None,
    quiet_end: str | None = None,
    expires_at: datetime | None = None,
    channel: str = "fake",
) -> ReminderRecord:
    """Persist a reminder and its initial occurrence + sync flag in one transaction."""
    if scheduled_for.tzinfo is None:
        raise ValueError("scheduled_for must be timezone-aware")
    tz_name = validate_timezone(timezone)
    _validate_hhmm(quiet_start, "quiet_start")
    _validate_hhmm(quiet_end, "quiet_end")
    local_dt = scheduled_for.astimezone(ZoneInfo(tz_name))
    stamp = _iso_utc(now)
    reminder_id = f"rem_{uuid4().hex}"
    scheduled_utc = _iso_utc(scheduled_for)
    occ_key = occurrence_key_for(
        tenant_id=tenant_id,
        user_id=user_id,
        reminder_id=reminder_id,
        schedule_revision=1,
        intended_for=scheduled_for,
        channel=channel,
    )
    with engine.begin() as conn:
        conn.execute(
            insert(reminders).values(
                reminder_id=reminder_id,
                tenant_id=tenant_id,
                user_id=user_id,
                account_id=account_id,
                agent_id=agent_id,
                title=title.strip(),
                message=message.strip(),
                kind=kind,
                timezone=tz_name,
                scheduled_for=scheduled_utc,
                local_time=local_dt.strftime("%H:%M"),
                recurrence=recurrence,
                revision=1,
                state="active",
                quiet_start=quiet_start,
                quiet_end=quiet_end,
                expires_at=_iso_utc(expires_at) if expires_at is not None else None,
                channel=channel,
                trigger_sync_pending=1,
                created_at=stamp,
                updated_at=stamp,
            )
        )
        conn.execute(
            insert(reminder_occurrences).values(
                occurrence_id=f"occ_{uuid4().hex}",
                reminder_id=reminder_id,
                tenant_id=tenant_id,
                user_id=user_id,
                schedule_revision=1,
                intended_for=scheduled_utc,
                occurrence_key=occ_key,
                skipped=0,
                state="scheduled",
                worker_id=None,
                lease_expires_at=None,
                claim_generation=0,
                operation_id=None,
                external_id=None,
                reason=None,
                updated_at=stamp,
            )
        )
        row = conn.execute(select(reminders).where(reminders.c.reminder_id == reminder_id)).one()
        return _row_to_reminder(row)


def snooze_reminder(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    reminder_id: str,
    new_time: datetime,
    now: datetime,
) -> ReminderRecord:
    """Bump revision, schedule a fresh snoozed occurrence, and mark trigger sync pending."""
    if new_time.tzinfo is None:
        raise ValueError("new_time must be timezone-aware")
    stamp = _iso_utc(now)
    with engine.begin() as conn:
        row = conn.execute(
            select(reminders).where(
                and_(
                    reminders.c.reminder_id == reminder_id,
                    reminders.c.tenant_id == tenant_id,
                    reminders.c.user_id == user_id,
                )
            )
        ).first()
        if row is None:
            raise NotFoundError("Reminder not found.")
        current = _row_to_reminder(row)
        if current.state == "cancelled":
            raise ValueError("Cannot snooze a cancelled reminder.")
        next_rev = current.revision + 1
        scheduled_utc = _iso_utc(new_time)
        local_dt = new_time.astimezone(ZoneInfo(current.timezone))
        conn.execute(
            update(reminder_occurrences)
            .where(
                and_(
                    reminder_occurrences.c.reminder_id == reminder_id,
                    reminder_occurrences.c.tenant_id == tenant_id,
                    reminder_occurrences.c.user_id == user_id,
                    reminder_occurrences.c.state == "scheduled",
                )
            )
            .values(state="blocked", reason="snoozed", updated_at=stamp)
        )
        conn.execute(
            update(reminders)
            .where(
                and_(
                    reminders.c.reminder_id == reminder_id,
                    reminders.c.tenant_id == tenant_id,
                    reminders.c.user_id == user_id,
                )
            )
            .values(
                revision=next_rev,
                state="snoozed",
                scheduled_for=scheduled_utc,
                local_time=local_dt.strftime("%H:%M"),
                trigger_sync_pending=1,
                updated_at=stamp,
            )
        )
        conn.execute(
            insert(reminder_occurrences).values(
                occurrence_id=f"occ_{uuid4().hex}",
                reminder_id=reminder_id,
                tenant_id=tenant_id,
                user_id=user_id,
                schedule_revision=next_rev,
                intended_for=scheduled_utc,
                occurrence_key=occurrence_key_for(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    reminder_id=reminder_id,
                    schedule_revision=next_rev,
                    intended_for=new_time,
                    channel=current.channel,
                ),
                skipped=0,
                state="scheduled",
                worker_id=None,
                lease_expires_at=None,
                claim_generation=0,
                operation_id=None,
                external_id=None,
                reason=None,
                updated_at=stamp,
            )
        )
        updated = conn.execute(
            select(reminders).where(reminders.c.reminder_id == reminder_id)
        ).one()
        return _row_to_reminder(updated)


def cancel_reminder(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    reminder_id: str,
    now: datetime,
) -> ReminderRecord:
    """Cancel a reminder and flag its trigger for removal in one transaction."""
    stamp = _iso_utc(now)
    with engine.begin() as conn:
        row = conn.execute(
            select(reminders).where(
                and_(
                    reminders.c.reminder_id == reminder_id,
                    reminders.c.tenant_id == tenant_id,
                    reminders.c.user_id == user_id,
                )
            )
        ).first()
        if row is None:
            raise NotFoundError("Reminder not found.")
        current = _row_to_reminder(row)
        conn.execute(
            update(reminders)
            .where(
                and_(
                    reminders.c.reminder_id == reminder_id,
                    reminders.c.tenant_id == tenant_id,
                    reminders.c.user_id == user_id,
                )
            )
            .values(
                revision=current.revision + 1,
                state="cancelled",
                trigger_sync_pending=1,
                updated_at=stamp,
            )
        )
        conn.execute(
            update(reminder_occurrences)
            .where(
                and_(
                    reminder_occurrences.c.reminder_id == reminder_id,
                    reminder_occurrences.c.tenant_id == tenant_id,
                    reminder_occurrences.c.user_id == user_id,
                    reminder_occurrences.c.state == "scheduled",
                )
            )
            .values(state="blocked", reason="cancelled", updated_at=stamp)
        )
        updated = conn.execute(
            select(reminders).where(reminders.c.reminder_id == reminder_id)
        ).one()
        return _row_to_reminder(updated)


def skip_occurrence(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    occurrence_id: str,
    now: datetime,
) -> None:
    """Skip one specific occurrence without cancelling future occurrences."""
    stamp = _iso_utc(now)
    with engine.begin() as conn:
        res = conn.execute(
            update(reminder_occurrences)
            .where(
                and_(
                    reminder_occurrences.c.occurrence_id == occurrence_id,
                    reminder_occurrences.c.tenant_id == tenant_id,
                    reminder_occurrences.c.user_id == user_id,
                    reminder_occurrences.c.state == "scheduled",
                )
            )
            .values(skipped=1, state="skipped", reason="user_skipped", updated_at=stamp)
        )
        if res.rowcount != 1:
            raise NotFoundError("Scheduled occurrence not found.")


def set_coaching_paused(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    account_id: str,
    paused: bool,
    now: datetime,
) -> None:
    """Pause or resume opt-in check-ins independently of ordinary reminders."""
    stmt = sqlite_insert(coaching_settings).values(
        tenant_id=tenant_id,
        user_id=user_id,
        account_id=account_id,
        coaching_paused=1 if paused else 0,
        updated_at=_iso_utc(now),
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["tenant_id", "user_id", "account_id"],
        set_={"coaching_paused": 1 if paused else 0, "updated_at": _iso_utc(now)},
    )
    with engine.begin() as conn:
        conn.execute(stmt)


def is_coaching_paused(
    engine: Engine,
    *,
    tenant_id: str,
    user_id: str,
    account_id: str,
) -> bool:
    """Return True when opt-in coaching check-ins are paused for the account."""
    with engine.connect() as conn:
        row = conn.execute(
            select(coaching_settings.c.coaching_paused).where(
                and_(
                    coaching_settings.c.tenant_id == tenant_id,
                    coaching_settings.c.user_id == user_id,
                    coaching_settings.c.account_id == account_id,
                )
            )
        ).first()
    return bool(row[0]) if row is not None else False


def list_reminders(engine: Engine, *, tenant_id: str, user_id: str) -> list[ReminderRecord]:
    """List owner-scoped reminders."""
    with engine.connect() as conn:
        rows = conn.execute(
            select(reminders)
            .where(and_(reminders.c.tenant_id == tenant_id, reminders.c.user_id == user_id))
            .order_by(reminders.c.scheduled_for.asc())
        ).all()
        return [_row_to_reminder(r) for r in rows]


def schedule_next_daily_occurrence(
    engine: Engine,
    *,
    reminder_id: str,
    after_utc: datetime,
    now: datetime,
) -> str | None:
    """Create the next day's occurrence for an active daily reminder (idempotent)."""
    with engine.begin() as conn:
        row = conn.execute(select(reminders).where(reminders.c.reminder_id == reminder_id)).first()
        if row is None:
            return None
        rem = _row_to_reminder(row)
        if rem.recurrence != "daily" or rem.state not in {"active", "snoozed"}:
            return None

        tz = ZoneInfo(rem.timezone)
        local_prev = after_utc.astimezone(tz)
        hour, minute = (int(part) for part in rem.local_time.split(":"))
        next_local_date = local_prev.date() + timedelta(days=1)
        next_local = datetime(
            next_local_date.year,
            next_local_date.month,
            next_local_date.day,
            hour,
            minute,
            tzinfo=tz,
        )
        next_utc = _iso_utc(next_local)
        occ_key = occurrence_key_for(
            tenant_id=rem.tenant_id,
            user_id=rem.user_id,
            reminder_id=rem.reminder_id,
            schedule_revision=rem.revision,
            intended_for=next_local,
            channel=rem.channel,
        )
        existing = conn.execute(
            select(reminder_occurrences.c.occurrence_id).where(
                reminder_occurrences.c.occurrence_key == occ_key
            )
        ).first()
        if existing is not None:
            return existing[0]

        occ_id = f"occ_{uuid4().hex}"
        stamp = _iso_utc(now)
        conn.execute(
            insert(reminder_occurrences).values(
                occurrence_id=occ_id,
                reminder_id=rem.reminder_id,
                tenant_id=rem.tenant_id,
                user_id=rem.user_id,
                schedule_revision=rem.revision,
                intended_for=next_utc,
                occurrence_key=occ_key,
                skipped=0,
                state="scheduled",
                worker_id=None,
                lease_expires_at=None,
                claim_generation=0,
                operation_id=None,
                external_id=None,
                reason=None,
                updated_at=stamp,
            )
        )
        conn.execute(
            update(reminders)
            .where(reminders.c.reminder_id == rem.reminder_id)
            .values(scheduled_for=next_utc, trigger_sync_pending=1, updated_at=stamp)
        )
        return occ_id
