"""Add memory_records, memory_suggestions, and reminders.agent_id (hardening 0004).

Revision ID: 0004_hardening
Revises: 0003_step3_reminders
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_hardening"
down_revision: str | Sequence[str] | None = "0003_step3_reminders"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("reminders") as batch_op:
        batch_op.add_column(
            sa.Column("agent_id", sa.String(128), server_default="life-agent", nullable=False)
        )

    op.create_table(
        "memory_records",
        sa.Column("record_id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("owner_agent_id", sa.String(128), nullable=False),
        sa.Column("shared_with_json", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("owner_locked", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_mem_records_rev"),
        sa.CheckConstraint("owner_locked IN (0, 1)", name="ck_mem_records_lock"),
        sa.PrimaryKeyConstraint("record_id"),
    )
    op.create_index(
        "ix_mem_records_owner", "memory_records", ["tenant_id", "user_id", "owner_agent_id"]
    )

    op.create_table(
        "memory_suggestions",
        sa.Column("suggestion_id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("owner_agent_id", sa.String(128), nullable=False),
        sa.Column("proposed_shared_with_json", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("expires_at", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("created_at", sa.String(64), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'kept', 'discarded')",
            name="ck_mem_suggestions_status",
        ),
        sa.PrimaryKeyConstraint("suggestion_id"),
    )
    op.create_index(
        "ix_mem_suggestions_owner", "memory_suggestions", ["tenant_id", "user_id", "status"]
    )


def downgrade() -> None:
    op.drop_index("ix_mem_suggestions_owner", table_name="memory_suggestions")
    op.drop_table("memory_suggestions")
    op.drop_index("ix_mem_records_owner", table_name="memory_records")
    op.drop_table("memory_records")
    with op.batch_alter_table("reminders") as batch_op:
        batch_op.drop_column("agent_id")
