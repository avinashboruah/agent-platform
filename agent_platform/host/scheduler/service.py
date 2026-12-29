"""One host-owned APScheduler, scoped delivery and restart recovery.

Persist only wake callbacks and opaque IDs. Runtime listeners receive injected
DB/provider dependencies; credentials and model/user content never enter jobs.
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, BinaryIO
from uuid import uuid4
from zoneinfo import ZoneInfo

from apscheduler.events import EVENT_JOB_EXECUTED, JobExecutionEvent
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import Engine, and_, or_, select, update

from agent_platform.adapters.notifications.fake import NotificationProvider
from agent_platform.host.scheduler.reminders import schedule_next_daily_occurrence
from agent_platform.host.scheduler.triggers import (
    open_paused_scheduler,
    rebuild_triggers_from_host,
    reconciliation_trigger_target,
)
from agent_platform.host.scheduler.worker import (
    claim_due_occurrence,
    dispatch_occurrence,
    reconcile_missed_occurrences,
)
from agent_platform.host.storage.schema import reminder_occurrences as occurrences
from agent_platform.host.storage.schema import reminders

_logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class NotificationOwner:
    tenant_id: str
    user_id: str
    account_id: str = "local"
    agent_id: str = "life-agent"


class ReminderDeliveryService:
    """Single-user destination for local serve; never shared across unrelated users."""

    def __init__(
        self,
        *,
        engine: Engine,
        scheduler_path: Path,
        owner: NotificationOwner,
        notifier: NotificationProvider,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        interval_seconds: float = 15,
    ) -> None:
        self.engine = engine
        self.scheduler_path = scheduler_path
        self.owner = owner
        self.notifier = notifier
        self.clock = clock
        self.interval_seconds = interval_seconds
        self.worker_id = f"notify_{uuid4().hex}"
        self.scheduler: BackgroundScheduler | None = None
        self._file: BinaryIO | None = None
        self._mutex = threading.RLock()
        self.running = False
        self.last_error: str | None = None

    def serves(self, *, tenant_id: str, user_id: str, account_id: str) -> bool:
        return (tenant_id, user_id, account_id) == (
            self.owner.tenant_id,
            self.owner.user_id,
            self.owner.account_id,
        )

    def _filters(self) -> list[Any]:
        return [
            reminders.c.tenant_id == self.owner.tenant_id,
            reminders.c.user_id == self.owner.user_id,
            reminders.c.account_id == self.owner.account_id,
            reminders.c.agent_id == self.owner.agent_id,
            reminders.c.channel == "apprise",
        ]

    def start(self) -> None:
        """Lock before opening the job store; reconcile while paused, then resume."""
        import fcntl

        if self.running:
            return
        self.scheduler_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.scheduler_path.with_suffix(".lock")
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        self._file = os.fdopen(fd, "a+b")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self._file.close()
            self._file = None
            raise RuntimeError(
                "A notification scheduler is already running for this data directory."
            ) from None
        try:
            self.scheduler = open_paused_scheduler(self.scheduler_path)
            # This store is rebuildable. Discard callbacks from previous worker versions.
            self.scheduler.remove_all_jobs()
            self.tick()
            self.scheduler.add_listener(self._on_wake, EVENT_JOB_EXECUTED)
            self.scheduler.add_job(
                reconciliation_trigger_target,
                "interval",
                seconds=self.interval_seconds,
                id="notifications:reconcile",
                replace_existing=True,
            )
            self.running = True
            self.scheduler.resume()
        except BaseException:
            self.stop()
            raise

    def stop(self) -> None:
        """Finish any in-flight send and state recording before releasing ownership."""
        self.running = False
        if self.scheduler is not None:
            self.scheduler.pause()
            # APScheduler holds its store lock during shutdown. Let a listener
            # finish rebuilding jobs before shutdown waits for its executor.
            with self._mutex:
                pass
            self.scheduler.shutdown(wait=True)
            self.scheduler = None
        # Also wait for an event listener already running on a completed job's thread.
        with self._mutex:
            if self._file is not None:
                self._file.close()
                self._file = None

    def _on_wake(self, event: JobExecutionEvent) -> None:
        # APScheduler may invoke a completed callback on its scheduler thread
        # while holding the store lock. Never wait there for a tick rebuilding
        # that same store. The ongoing tick / next interval will reconcile.
        if not self._mutex.acquire(blocking=False):
            return
        try:
            if not self.running:
                return
            if event.job_id == "notifications:reconcile" or event.job_id.startswith("rem:"):
                try:
                    self.tick()
                    self.last_error = None
                except Exception:
                    self.last_error = "notification_worker_error"
                    # No exception text: diagnostics may contain private data.
                    _logger.error("Notification worker needs attention; no automatic send retry.")
        finally:
            self._mutex.release()

    def tick(self) -> None:
        """Bound a batch, reclaim only pre-send leases, and never retry uncertain sends."""
        with self._mutex:
            now = self.clock()
            self._recover(now)
            self._roll_daily(now)
            with self.engine.connect() as conn:
                ids = (
                    conn.execute(
                        select(occurrences.c.occurrence_id)
                        .join(reminders, reminders.c.reminder_id == occurrences.c.reminder_id)
                        .where(
                            *self._filters(),
                            occurrences.c.intended_for <= now.astimezone(UTC).isoformat(),
                            or_(
                                occurrences.c.state == "scheduled",
                                and_(
                                    occurrences.c.state == "claimed",
                                    occurrences.c.lease_expires_at
                                    <= now.astimezone(UTC).isoformat(),
                                ),
                            ),
                        )
                        .order_by(occurrences.c.intended_for)
                        .limit(10)
                    )
                    .scalars()
                    .all()
                )
            for occurrence_id in ids:
                claim = claim_due_occurrence(
                    self.engine,
                    occurrence_id=occurrence_id,
                    worker_id=self.worker_id,
                    now=self.clock(),
                )
                if claim is not None:
                    dispatch_occurrence(
                        self.engine,
                        claim=claim,
                        notifier=self.notifier,
                        now=self.clock(),
                    )
            if self.scheduler is not None:
                rebuild_triggers_from_host(
                    self.engine,
                    self.scheduler,
                    tenant_id=self.owner.tenant_id,
                    user_id=self.owner.user_id,
                    account_id=self.owner.account_id,
                    agent_id=self.owner.agent_id,
                    channel="apprise",
                )

    def _recover(self, now: datetime) -> None:
        stamp = now.astimezone(UTC).isoformat()
        with self.engine.begin() as conn:
            owned = select(reminders.c.reminder_id).where(*self._filters())
            # An interrupted provider call may have sent. Do not replay it.
            conn.execute(
                update(occurrences)
                .where(
                    occurrences.c.reminder_id.in_(owned),
                    occurrences.c.state == "dispatching",
                    occurrences.c.lease_expires_at <= stamp,
                )
                .values(state="unknown", reason="interrupted_dispatch", updated_at=stamp)
            )
        reconcile_missed_occurrences(
            self.engine,
            tenant_id=self.owner.tenant_id,
            user_id=self.owner.user_id,
            account_id=self.owner.account_id,
            agent_id=self.owner.agent_id,
            channel="apprise",
            now=now,
        )

    def _roll_daily(self, now: datetime) -> None:
        """Repair a crash between recording an outcome and creating the next day."""
        with self.engine.connect() as conn:
            rows = (
                conn.execute(
                    select(reminders).where(
                        *self._filters(),
                        reminders.c.recurrence == "daily",
                        reminders.c.state.in_(["active", "snoozed"]),
                    )
                )
                .mappings()
                .all()
            )
            candidates = []
            for rem in rows:
                states = conn.execute(
                    select(occurrences.c.state, occurrences.c.intended_for)
                    .where(
                        occurrences.c.reminder_id == rem["reminder_id"],
                        occurrences.c.schedule_revision == rem["revision"],
                    )
                    .order_by(occurrences.c.intended_for.desc())
                ).all()
                if not states or any(
                    s[0] in {"scheduled", "claimed", "dispatching"} for s in states
                ):
                    continue
                candidates.append((rem, states[0][1]))
        for rem, latest in candidates:
            local_now = now.astimezone(ZoneInfo(rem["timezone"]))
            hour, minute = (int(p) for p in rem["local_time"].split(":"))
            today = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            baseline = today if today <= local_now else today - timedelta(days=1)
            after = max(datetime.fromisoformat(latest), baseline)
            schedule_next_daily_occurrence(
                self.engine,
                reminder_id=rem["reminder_id"],
                after_utc=after,
                now=now,
            )
