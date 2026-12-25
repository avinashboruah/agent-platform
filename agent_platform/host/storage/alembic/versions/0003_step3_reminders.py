"""Add reminders, reminder_occurrences, and coaching_settings (Step 3).

Revision ID: 0003_step3_reminders
Revises: 0002_step2_records
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_step3_reminders"
down_revision: str | Sequence[str] | None = "0002_step2_records"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "coaching_settings",
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("account_id", sa.String(128), nullable=False),
        sa.Column("coaching_paused", sa.Integer(), server_default="0", nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False),
        sa.CheckConstraint("coaching_paused IN (0, 1)", name="ck_coaching_paused_bool"),
        sa.PrimaryKeyConstraint("tenant_id", "user_id", "account_id"),
    )

    op.create_table(
        "reminders",
        sa.Column("reminder_id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("account_id", sa.String(128), nullable=False),
        sa.Column("title", sa.String(1000), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("timezone", sa.String(128), nullable=False),
        sa.Column("scheduled_for", sa.String(64), nullable=False),
        sa.Column("local_time", sa.String(8), nullable=False),
        sa.Column("recurrence", sa.String(32), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("quiet_start", sa.String(8), nullable=True),
        sa.Column("quiet_end", sa.String(8), nullable=True),
        sa.Column("expires_at", sa.String(64), nullable=True),
        sa.Column("channel", sa.String(64), nullable=False),
        sa.Column("trigger_sync_pending", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False),
        sa.CheckConstraint("kind IN ('reminder', 'checkin')", name="ck_reminders_kind"),
        sa.CheckConstraint("recurrence IN ('once', 'daily')", name="ck_reminders_recurrence"),
        sa.CheckConstraint(
            "state IN ('active', 'snoozed', 'cancelled', 'paused')",
            name="ck_reminders_state",
        ),
        sa.CheckConstraint("revision >= 1", name="ck_reminders_revision"),
        sa.CheckConstraint("trigger_sync_pending IN (0, 1)", name="ck_reminders_sync_bool"),
        sa.PrimaryKeyConstraint("reminder_id"),
    )
    op.create_index("ix_reminders_owner_state", "reminders", ["tenant_id", "user_id", "state"])

    op.create_table(
        "reminder_occurrences",
        sa.Column("occurrence_id", sa.String(128), nullable=False),
        sa.Column("reminder_id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("schedule_revision", sa.Integer(), nullable=False),
        sa.Column("intended_for", sa.String(64), nullable=False),
        sa.Column("occurrence_key", sa.String(512), nullable=False),
        sa.Column("skipped", sa.Integer(), server_default="0", nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("worker_id", sa.String(128), nullable=True),
        sa.Column("lease_expires_at", sa.String(64), nullable=True),
        sa.Column("claim_generation", sa.Integer(), server_default="0", nullable=False),
        sa.Column("operation_id", sa.String(128), nullable=True),
        sa.Column("external_id", sa.String(256), nullable=True),
        sa.Column("reason", sa.String(128), nullable=True),
        sa.Column("updated_at", sa.String(64), nullable=False),
        sa.CheckConstraint("skipped IN (0, 1)", name="ck_occurrences_skipped_bool"),
        sa.CheckConstraint("schedule_revision >= 1", name="ck_occurrences_rev"),
        sa.CheckConstraint("claim_generation >= 0", name="ck_occurrences_gen"),
        sa.CheckConstraint(
            "state IN ('scheduled', 'claimed', 'dispatching', 'accepted', 'delivered', "
            "'failed', 'blocked', 'unknown', 'missed_summarized', 'skipped')",
            name="ck_occurrences_state",
        ),
        sa.ForeignKeyConstraint(["reminder_id"], ["reminders.reminder_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("occurrence_id"),
        sa.UniqueConstraint("occurrence_key", name="uq_occurrences_key"),
    )
    op.create_index(
        "ix_occurrences_owner_state",
        "reminder_occurrences",
        ["tenant_id", "user_id", "state", "intended_for"],
    )


def downgrade() -> None:
    op.drop_index("ix_occurrences_owner_state", table_name="reminder_occurrences")
    op.drop_table("reminder_occurrences")
    op.drop_index("ix_reminders_owner_state", table_name="reminders")
    op.drop_table("reminders")
    op.drop_table("coaching_settings")
