"""SQLAlchemy Core schema for the host-owned operational database (`host.db`)."""

from __future__ import annotations

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)

metadata = MetaData()

permissions = Table(
    "permissions",
    metadata,
    Column("tenant_id", String(128), primary_key=True),
    Column("user_id", String(128), primary_key=True),
    Column("agent_id", String(128), primary_key=True),
    Column("account_id", String(128), primary_key=True),
    Column("tool_name", String(128), primary_key=True),
    Column("effect", String(32), nullable=False),
    Column("updated_at", String(64), nullable=False),
    CheckConstraint(
        "effect IN ('allow_auto', 'needs_approval', 'deny')",
        name="ck_permissions_effect",
    ),
)

operations = Table(
    "operations",
    metadata,
    Column("operation_id", String(128), primary_key=True),
    Column("tenant_id", String(128), nullable=False),
    Column("user_id", String(128), nullable=False),
    Column("actor_id", String(128), nullable=False),
    Column("agent_id", String(128), nullable=False),
    Column("account_id", String(128), nullable=False),
    Column("request_id", String(128), nullable=False),
    Column("request_key", String(128), nullable=False),
    Column("action_slot", String(64), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("tool_name", String(128), nullable=False),
    Column("provider", String(64), nullable=False),
    Column("expected_resource_version", String(64), nullable=True),
    Column("sources_json", Text, nullable=False),
    Column("canonical_args_json", Text, nullable=False),
    Column("snapshot_hash", String(64), nullable=False),
    Column("state", String(32), nullable=False),
    Column("claim_count", Integer, nullable=False, server_default="0"),
    Column("expires_at", String(64), nullable=True),
    Column("cancelled_at", String(64), nullable=True),
    Column("superseded_by", String(128), nullable=True),
    Column("created_at", String(64), nullable=False),
    Column("updated_at", String(64), nullable=False),
    CheckConstraint("revision >= 1", name="ck_operations_revision"),
    CheckConstraint(
        "state IN ('draft', 'needs_approval', 'approved', 'declined', 'claiming', "
        "'verified', 'failed', 'blocked', 'unknown', 'cancelled', 'superseded')",
        name="ck_operations_state",
    ),
    UniqueConstraint(
        "tenant_id",
        "user_id",
        "request_key",
        "action_slot",
        "revision",
        name="uq_operations_slot_rev",
    ),
    Index("ix_operations_owner_updated", "tenant_id", "user_id", "updated_at"),
)

request_keys = Table(
    "request_keys",
    metadata,
    Column("tenant_id", String(128), primary_key=True),
    Column("user_id", String(128), primary_key=True),
    Column("request_key", String(128), primary_key=True),
    Column("intent_hash", String(64), nullable=False),
    Column(
        "operation_id",
        String(128),
        ForeignKey("operations.operation_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("created_at", String(64), nullable=False),
)

approvals = Table(
    "approvals",
    metadata,
    Column("approval_id", String(128), primary_key=True),
    Column(
        "operation_id",
        String(128),
        ForeignKey("operations.operation_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("tenant_id", String(128), nullable=False),
    Column("user_id", String(128), nullable=False),
    Column("authorized_actor_id", String(128), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("snapshot_hash", String(64), nullable=False),
    Column("decision", String(32), nullable=False),
    Column("decided_by", String(128), nullable=True),
    Column("decided_at", String(64), nullable=True),
    Column("expires_at", String(64), nullable=False),
    Column("created_at", String(64), nullable=False),
    CheckConstraint("revision >= 1", name="ck_approvals_revision"),
    CheckConstraint(
        "decision IN ('pending', 'approved', 'declined', 'expired', 'invalidated')",
        name="ck_approvals_decision",
    ),
    UniqueConstraint("operation_id", "revision", name="uq_approvals_op_rev"),
    Index("ix_approvals_owner_decision", "tenant_id", "user_id", "decision"),
)

receipts = Table(
    "receipts",
    metadata,
    Column("receipt_id", String(128), primary_key=True),
    Column(
        "operation_id",
        String(128),
        ForeignKey("operations.operation_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("tenant_id", String(128), nullable=False),
    Column("user_id", String(128), nullable=False),
    Column("state", String(32), nullable=False),
    Column("reason", String(128), nullable=False),
    Column("next_step", String(128), nullable=False),
    Column("evidence_type", String(64), nullable=True),
    Column("target", String(128), nullable=True),
    Column("resource_version", String(64), nullable=True),
    Column("message", Text, nullable=False),
    Column("created_at", String(64), nullable=False),
    CheckConstraint(
        "state IN ('blocked', 'needs_approval', 'conflict', 'pending', "
        "'verified', 'failed', 'unknown')",
        name="ck_receipts_state",
    ),
    Index("ix_receipts_owner_op", "tenant_id", "user_id", "operation_id"),
)

tasks = Table(
    "tasks",
    metadata,
    Column("task_id", String(128), primary_key=True),
    Column("tenant_id", String(128), nullable=False),
    Column("user_id", String(128), nullable=False),
    Column("account_id", String(128), nullable=False),
    Column("title", String(1000), nullable=False),
    Column("timezone", String(128), nullable=False),
    Column("status", String(32), nullable=False),
    Column("version", Integer, nullable=False),
    Column(
        "source_operation_id",
        String(128),
        ForeignKey("operations.operation_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("created_at", String(64), nullable=False),
    Column("updated_at", String(64), nullable=False),
    CheckConstraint("status IN ('open', 'completed')", name="ck_tasks_status"),
    CheckConstraint("version >= 1", name="ck_tasks_version"),
    UniqueConstraint("source_operation_id", name="uq_tasks_source_op"),
    Index("ix_tasks_owner_created", "tenant_id", "user_id", "created_at"),
)
