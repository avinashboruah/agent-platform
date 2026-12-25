"""Add goals, routines, habit_checkins, and extended task fields (Step 2).

Revision ID: 0002_step2_records
Revises: 0001_initial
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_step2_records"
down_revision: str | Sequence[str] | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "goals",
        sa.Column("goal_id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("account_id", sa.String(128), nullable=False),
        sa.Column("title", sa.String(1000), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("target_date", sa.String(32), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False),
        sa.CheckConstraint("status IN ('active', 'paused', 'completed')", name="ck_goals_status"),
        sa.CheckConstraint("version >= 1", name="ck_goals_version"),
        sa.PrimaryKeyConstraint("goal_id"),
    )
    op.create_index("ix_goals_owner_status", "goals", ["tenant_id", "user_id", "status"])

    op.create_table(
        "routines",
        sa.Column("routine_id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("account_id", sa.String(128), nullable=False),
        sa.Column("title", sa.String(1000), nullable=False),
        sa.Column("cadence", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False),
        sa.CheckConstraint("status IN ('active', 'paused')", name="ck_routines_status"),
        sa.CheckConstraint("version >= 1", name="ck_routines_version"),
        sa.PrimaryKeyConstraint("routine_id"),
    )
    op.create_index("ix_routines_owner_status", "routines", ["tenant_id", "user_id", "status"])

    op.create_table(
        "habit_checkins",
        sa.Column("checkin_id", sa.String(128), nullable=False),
        sa.Column("routine_id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("local_date", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.String(64), nullable=False),
        sa.CheckConstraint(
            "status IN ('done', 'skipped', 'missed')", name="ck_habit_checkins_status"
        ),
        sa.ForeignKeyConstraint(["routine_id"], ["routines.routine_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("checkin_id"),
        sa.UniqueConstraint(
            "tenant_id", "user_id", "routine_id", "local_date", name="uq_habit_day"
        ),
    )
    op.create_index(
        "ix_habit_checkins_owner_date", "habit_checkins", ["tenant_id", "user_id", "local_date"]
    )

    with op.batch_alter_table("tasks") as batch_op:
        batch_op.add_column(sa.Column("priority", sa.Integer(), server_default="1", nullable=False))
        batch_op.add_column(sa.Column("notes", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("due_at", sa.String(64), nullable=True))
        batch_op.add_column(sa.Column("next_action", sa.String(1000), nullable=True))
        batch_op.add_column(sa.Column("goal_id", sa.String(128), nullable=True))
        batch_op.add_column(sa.Column("deleted_at", sa.String(64), nullable=True))
        batch_op.create_check_constraint("ck_tasks_priority", "priority >= 1 AND priority <= 5")
        batch_op.create_foreign_key(
            "fk_tasks_goal_id_goals", "goals", ["goal_id"], ["goal_id"], ondelete="SET NULL"
        )


def downgrade() -> None:
    with op.batch_alter_table("tasks") as batch_op:
        batch_op.drop_constraint("fk_tasks_goal_id_goals", type_="foreignkey")
        batch_op.drop_constraint("ck_tasks_priority", type_="check")
        batch_op.drop_column("deleted_at")
        batch_op.drop_column("goal_id")
        batch_op.drop_column("next_action")
        batch_op.drop_column("due_at")
        batch_op.drop_column("notes")
        batch_op.drop_column("priority")

    op.drop_index("ix_habit_checkins_owner_date", table_name="habit_checkins")
    op.drop_table("habit_checkins")
    op.drop_index("ix_routines_owner_status", table_name="routines")
    op.drop_table("routines")
    op.drop_index("ix_goals_owner_status", table_name="goals")
    op.drop_table("goals")
