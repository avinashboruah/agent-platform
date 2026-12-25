"""Initial operational schema for host.db (Phase 1C).

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "permissions",
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("agent_id", sa.String(128), nullable=False),
        sa.Column("account_id", sa.String(128), nullable=False),
        sa.Column("tool_name", sa.String(128), nullable=False),
        sa.Column("effect", sa.String(32), nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False),
        sa.CheckConstraint(
            "effect IN ('allow_auto', 'needs_approval', 'deny')",
            name="ck_permissions_effect",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "user_id", "agent_id", "account_id", "tool_name"),
    )

    op.create_table(
        "operations",
        sa.Column("operation_id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("actor_id", sa.String(128), nullable=False),
        sa.Column("agent_id", sa.String(128), nullable=False),
        sa.Column("account_id", sa.String(128), nullable=False),
        sa.Column("request_id", sa.String(128), nullable=False),
        sa.Column("request_key", sa.String(128), nullable=False),
        sa.Column("action_slot", sa.String(64), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("tool_name", sa.String(128), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("expected_resource_version", sa.String(64), nullable=True),
        sa.Column("sources_json", sa.Text(), nullable=False),
        sa.Column("canonical_args_json", sa.Text(), nullable=False),
        sa.Column("snapshot_hash", sa.String(64), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("claim_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("expires_at", sa.String(64), nullable=True),
        sa.Column("cancelled_at", sa.String(64), nullable=True),
        sa.Column("superseded_by", sa.String(128), nullable=True),
        sa.Column("created_at", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_operations_revision"),
        sa.CheckConstraint(
            "state IN ('draft', 'needs_approval', 'approved', 'declined', 'claiming', "
            "'verified', 'failed', 'blocked', 'unknown', 'cancelled', 'superseded')",
            name="ck_operations_state",
        ),
        sa.PrimaryKeyConstraint("operation_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "user_id",
            "request_key",
            "action_slot",
            "revision",
            name="uq_operations_slot_rev",
        ),
    )
    op.create_index(
        "ix_operations_owner_updated", "operations", ["tenant_id", "user_id", "updated_at"]
    )

    op.create_table(
        "request_keys",
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("request_key", sa.String(128), nullable=False),
        sa.Column("intent_hash", sa.String(64), nullable=False),
        sa.Column("operation_id", sa.String(128), nullable=False),
        sa.Column("created_at", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(["operation_id"], ["operations.operation_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("tenant_id", "user_id", "request_key"),
    )

    op.create_table(
        "approvals",
        sa.Column("approval_id", sa.String(128), nullable=False),
        sa.Column("operation_id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("authorized_actor_id", sa.String(128), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("snapshot_hash", sa.String(64), nullable=False),
        sa.Column("decision", sa.String(32), nullable=False),
        sa.Column("decided_by", sa.String(128), nullable=True),
        sa.Column("decided_at", sa.String(64), nullable=True),
        sa.Column("expires_at", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(64), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_approvals_revision"),
        sa.CheckConstraint(
            "decision IN ('pending', 'approved', 'declined', 'expired', 'invalidated')",
            name="ck_approvals_decision",
        ),
        sa.ForeignKeyConstraint(["operation_id"], ["operations.operation_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("approval_id"),
        sa.UniqueConstraint("operation_id", "revision", name="uq_approvals_op_rev"),
    )
    op.create_index(
        "ix_approvals_owner_decision", "approvals", ["tenant_id", "user_id", "decision"]
    )

    op.create_table(
        "receipts",
        sa.Column("receipt_id", sa.String(128), nullable=False),
        sa.Column("operation_id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("reason", sa.String(128), nullable=False),
        sa.Column("next_step", sa.String(128), nullable=False),
        sa.Column("evidence_type", sa.String(64), nullable=True),
        sa.Column("target", sa.String(128), nullable=True),
        sa.Column("resource_version", sa.String(64), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(64), nullable=False),
        sa.CheckConstraint(
            "state IN ('blocked', 'needs_approval', 'conflict', 'pending', "
            "'verified', 'failed', 'unknown')",
            name="ck_receipts_state",
        ),
        sa.ForeignKeyConstraint(["operation_id"], ["operations.operation_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("receipt_id"),
    )
    op.create_index("ix_receipts_owner_op", "receipts", ["tenant_id", "user_id", "operation_id"])

    op.create_table(
        "tasks",
        sa.Column("task_id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("account_id", sa.String(128), nullable=False),
        sa.Column("title", sa.String(1000), nullable=False),
        sa.Column("timezone", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("source_operation_id", sa.String(128), nullable=False),
        sa.Column("created_at", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False),
        sa.CheckConstraint("status IN ('open', 'completed')", name="ck_tasks_status"),
        sa.CheckConstraint("version >= 1", name="ck_tasks_version"),
        sa.ForeignKeyConstraint(
            ["source_operation_id"], ["operations.operation_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("task_id"),
        sa.UniqueConstraint("source_operation_id", name="uq_tasks_source_op"),
    )
    op.create_index("ix_tasks_owner_created", "tasks", ["tenant_id", "user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_tasks_owner_created", table_name="tasks")
    op.drop_table("tasks")
    op.drop_index("ix_receipts_owner_op", table_name="receipts")
    op.drop_table("receipts")
    op.drop_index("ix_approvals_owner_decision", table_name="approvals")
    op.drop_table("approvals")
    op.drop_table("request_keys")
    op.drop_index("ix_operations_owner_updated", table_name="operations")
    op.drop_table("operations")
    op.drop_table("permissions")
