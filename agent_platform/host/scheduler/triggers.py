"""APScheduler 3.x bridge using a dedicated `0600` `scheduler.db`, started paused.

Only opaque `(reminder_id, revision)` IDs are stored in APScheduler's job store.
The host's `host.db` remains the sole authority for schedules, permissions, and delivery.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.date import DateTrigger
from sqlalchemy import Engine, and_, select, update

from agent_platform.host.storage.schema import reminders


def noop_trigger_target(reminder_id: str, revision: int) -> tuple[str, int]:
    """Trusted top-level callback storing only opaque IDs (no secrets or user payloads)."""
    return reminder_id, revision


def open_paused_scheduler(scheduler_db_path: Path) -> BackgroundScheduler:
    """Create a paused BackgroundScheduler backed by a dedicated `0600` `scheduler.db`."""
    resolved = scheduler_db_path.resolve()
    if resolved.name == "host.db":
        raise ValueError("APScheduler must use a dedicated scheduler.db, not host.db")
    resolved.parent.mkdir(parents=True, exist_ok=True)
    # Pre-create with owner-only permissions before SQLAlchemy opens the file.
    if not resolved.exists():
        fd = os.open(resolved, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
    else:
        os.chmod(resolved, 0o600)
    jobstore = SQLAlchemyJobStore(url=f"sqlite:///{resolved}")
    scheduler = BackgroundScheduler(
        jobstores={"default": jobstore},
        job_defaults={"coalesce": True, "max_instances": 1},
    )
    # Start paused so reconciliation & stale-trigger cleanup run before any misfire fires.
    scheduler.start(paused=True)
    return scheduler


def rebuild_triggers_from_host(
    engine: Engine,
    scheduler: BackgroundScheduler,
    *,
    tenant_id: str,
    user_id: str,
) -> int:
    """Rebuild/remove APScheduler triggers from authoritative `host.db` schedules."""
    synced = 0
    with engine.begin() as conn:
        rows = conn.execute(
            select(reminders).where(
                and_(reminders.c.tenant_id == tenant_id, reminders.c.user_id == user_id)
            )
        ).all()
        active_ids: set[str] = set()
        for row in rows:
            m = row._mapping
            job_id = f"rem:{m['reminder_id']}"
            if m["state"] in {"active", "snoozed"}:
                active_ids.add(job_id)
                run_at = datetime.fromisoformat(m["scheduled_for"])
                scheduler.add_job(
                    noop_trigger_target,
                    trigger=DateTrigger(run_date=run_at),
                    args=[m["reminder_id"], m["revision"]],
                    id=job_id,
                    replace_existing=True,
                )
            elif scheduler.get_job(job_id) is not None:
                scheduler.remove_job(job_id)
            if m["trigger_sync_pending"] == 1:
                conn.execute(
                    update(reminders)
                    .where(reminders.c.reminder_id == m["reminder_id"])
                    .values(trigger_sync_pending=0)
                )
                synced += 1

        # Remove any orphaned triggers no longer present in host.db.
        for job in list(scheduler.get_jobs()):
            if job.id.startswith("rem:") and job.id not in active_ids:
                scheduler.remove_job(job.id)
    return synced
