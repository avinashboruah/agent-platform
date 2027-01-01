"""Store host-owned conversations, turns, and per-user persistence toggle.

Revision ID: 0011_conversations
Revises: 0010_personal_profiles
"""

import sqlalchemy as sa
from alembic import op

revision = "0011_conversations"
down_revision = "0010_personal_profiles"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "conversation_settings",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("user_id", sa.String(128), primary_key=True),
        sa.Column("account_id", sa.String(128), primary_key=True),
        sa.Column("persistence_enabled", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("updated_at", sa.String(64), nullable=False),
    )
    op.create_table(
        "conversations",
        sa.Column("conversation_id", sa.String(128), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("account_id", sa.String(128), nullable=False),
        sa.Column("agent_id", sa.String(128), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("next_sequence", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("active_claim_id", sa.String(128), nullable=True),
        sa.Column("active_claim_expires_at", sa.String(64), nullable=True),
        sa.Column("deleted_at", sa.String(64), nullable=True),
        sa.Column("created_at", sa.String(64), nullable=False),
        sa.Column("last_activity_at", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_conversations_revision"),
        sa.CheckConstraint("next_sequence >= 1", name="ck_conversations_next_seq"),
    )
    op.create_index(
        "ix_conversations_owner_activity",
        "conversations",
        ["tenant_id", "user_id", "account_id", "agent_id", "deleted_at", "last_activity_at"],
    )
    op.create_table(
        "conversation_turns",
        sa.Column("turn_id", sa.String(128), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.String(128),
            sa.ForeignKey("conversations.conversation_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("account_id", sa.String(128), nullable=False),
        sa.Column("agent_id", sa.String(128), nullable=False),
        sa.Column("request_key", sa.String(128), nullable=False),
        sa.Column("request_id", sa.String(128), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("privacy_policy", sa.String(32), nullable=False),
        sa.Column("user_text", sa.Text(), nullable=False),
        sa.Column("assistant_reply", sa.Text(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("used_skill", sa.String(128), nullable=True),
        sa.Column("operation_ids_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("suggested_tasks_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("suggested_reminders_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("approval_id", sa.String(128), nullable=True),
        sa.Column("approval_revision", sa.Integer(), nullable=True),
        sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False),
        sa.CheckConstraint("sequence >= 1", name="ck_conv_turns_seq"),
        sa.CheckConstraint("mode IN ('preview', 'execute')", name="ck_conv_turns_mode"),
        sa.CheckConstraint(
            "status IN ('processing', 'completed', 'awaiting_approval', 'failed', 'unknown')",
            name="ck_conv_turns_status",
        ),
        sa.UniqueConstraint("conversation_id", "sequence", name="uq_conv_turn_seq"),
        sa.UniqueConstraint("tenant_id", "user_id", "request_key", name="uq_conv_turn_req_key"),
    )
    op.create_index("ix_conv_turns_conv_seq", "conversation_turns", ["conversation_id", "sequence"])


def downgrade():
    op.drop_index("ix_conv_turns_conv_seq", table_name="conversation_turns")
    op.drop_table("conversation_turns")
    op.drop_index("ix_conversations_owner_activity", table_name="conversations")
    op.drop_table("conversations")
    op.drop_table("conversation_settings")
