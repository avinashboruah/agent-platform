"""Protect reminder creation and preserve duplicate history.

Revision ID: 0009_reminder_identity
Revises: 0008_user_skills
"""

from __future__ import annotations

import os
from collections import defaultdict
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa
from alembic import op

from agent_platform.host.scheduler.identity import (
    equivalent_settings,
    normalized_title,
    schedule_key,
)

revision = "0009_reminder_identity"
down_revision = "0008_user_skills"
branch_labels = None
depends_on = None


@contextmanager
def _stopped_worker(bind):
    """A running delivery worker must not race with legacy duplicate cleanup."""
    database = bind.engine.url.database
    if os.name != "posix" or not database or database == ":memory:":
        yield
        return
    import fcntl

    path = Path(database).parent / "scheduler.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, "a+b") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(
                "Stop the notification server before upgrading reminder storage."
            ) from None
        yield


def upgrade() -> None:
    bind = op.get_bind()
    with _stopped_worker(bind):
        # Ensure SQLite includes DDL and data cleanup in one real transaction.
        driver = bind.connection.driver_connection
        assert driver is not None
        if not driver.in_transaction:
            bind.exec_driver_sql("BEGIN IMMEDIATE")
        rows = [dict(row) for row in bind.execute(sa.text("SELECT * FROM reminders")).mappings()]
        groups = defaultdict(list)
        for row in rows:
            row["normalized_title"] = normalized_title(row["title"])
            row["schedule_key"] = schedule_key(
                recurrence=row["recurrence"],
                scheduled_for=datetime.fromisoformat(row["scheduled_for"]),
                timezone=row["timezone"],
                local_time=row["local_time"],
            )
            if row["state"] in {"active", "snoozed", "paused"}:
                key = tuple(
                    row[k]
                    for k in (
                        "tenant_id",
                        "user_id",
                        "account_id",
                        "agent_id",
                        "kind",
                        "normalized_title",
                        "schedule_key",
                    )
                )
                groups[key].append(row)
        duplicate_of = {}
        attempted = set(
            bind.execute(
                sa.text(
                    "SELECT DISTINCT reminder_id FROM reminder_occurrences "
                    "WHERE state IN ('dispatching', 'accepted', 'delivered', 'unknown')"
                )
            ).scalars()
        )
        for group in groups.values():
            if len(group) < 2:
                continue
            group.sort(
                key=lambda row: (
                    row["reminder_id"] not in attempted,
                    row["created_at"],
                    row["reminder_id"],
                )
            )
            keeper = group[0]
            if any(
                not equivalent_settings(keeper, row)
                or keeper["state"] != row["state"]
                or keeper["scheduled_for"] != row["scheduled_for"]
                for row in group[1:]
            ):
                raise RuntimeError(
                    "Existing reminders have conflicting settings for the same schedule. "
                    "Review and cancel unwanted copies before retrying the upgrade."
                )
            for row in group[1:]:
                duplicate_of[row["reminder_id"]] = keeper["reminder_id"]
        op.add_column(
            "reminders",
            sa.Column("normalized_title", sa.String(1000), nullable=False, server_default=""),
        )
        op.add_column(
            "reminders",
            sa.Column("schedule_key", sa.String(256), nullable=False, server_default=""),
        )
        op.add_column("reminders", sa.Column("source_operation_id", sa.String(128), nullable=True))
        op.add_column("reminders", sa.Column("duplicate_of", sa.String(128), nullable=True))
        source_ops = {}
        for row in bind.execute(
            sa.text(
                "SELECT target, tenant_id, user_id, operation_id FROM receipts "
                "WHERE reason = 'reminder_created' AND state = 'verified' "
                "ORDER BY created_at, receipt_id"
            )
        ).mappings():
            source_ops.setdefault(
                (row["target"], row["tenant_id"], row["user_id"]), row["operation_id"]
            )
        stamp = datetime.now(UTC).isoformat()
        used_ops = set()
        for row in rows:
            source = source_ops.get((row["reminder_id"], row["tenant_id"], row["user_id"]))
            if source in used_ops:
                source = None
            if source is not None:
                used_ops.add(source)
            bind.execute(
                sa.text(
                    "UPDATE reminders SET normalized_title=:title, schedule_key=:schedule, "
                    "source_operation_id=:source WHERE reminder_id=:id"
                ),
                {
                    "title": row["normalized_title"],
                    "schedule": row["schedule_key"],
                    "source": source,
                    "id": row["reminder_id"],
                },
            )
        # Preserve rows, receipts and terminal delivery evidence; cancel only future effects.
        for extra, keeper in duplicate_of.items():
            bind.execute(
                sa.text(
                    "UPDATE reminders SET state='cancelled', revision=revision+1, "
                    "duplicate_of=:keeper, "
                    "trigger_sync_pending=1, updated_at=:stamp WHERE reminder_id=:id"
                ),
                {"keeper": keeper, "stamp": stamp, "id": extra},
            )
            bind.execute(
                sa.text(
                    "UPDATE reminder_occurrences SET state='blocked', "
                    "reason='duplicate_reminder_migration', "
                    "updated_at=:stamp WHERE reminder_id=:id AND state IN ('scheduled', 'claimed')"
                ),
                {"stamp": stamp, "id": extra},
            )
        if duplicate_of:
            # Any old in-flight send is uncertain once its worker is stopped. Never replay it.
            bind.execute(
                sa.text(
                    "UPDATE reminder_occurrences SET state='unknown', "
                    "reason='interrupted_dispatch_migration', "
                    "updated_at=:stamp WHERE state='dispatching' AND reminder_id IN :ids"
                ).bindparams(sa.bindparam("ids", expanding=True)),
                {"stamp": stamp, "ids": list(set(duplicate_of) | set(duplicate_of.values()))},
            )
        op.create_index("uq_reminders_source_op", "reminders", ["source_operation_id"], unique=True)
        op.create_index(
            "uq_reminders_schedule",
            "reminders",
            [
                "tenant_id",
                "user_id",
                "account_id",
                "agent_id",
                "kind",
                "normalized_title",
                "schedule_key",
            ],
            unique=True,
            sqlite_where=sa.text("state IN ('active', 'snoozed', 'paused')"),
        )


def downgrade() -> None:
    op.drop_index("uq_reminders_schedule", table_name="reminders")
    op.drop_index("uq_reminders_source_op", table_name="reminders")
    for name in ("duplicate_of", "source_operation_id", "schedule_key", "normalized_title"):
        op.drop_column("reminders", name)
    # Never revive cancelled duplicate deliveries during a schema downgrade.
