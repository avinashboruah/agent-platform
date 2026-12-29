"""Store confirmed profiles and private setup drafts.

Revision ID: 0010_personal_profiles
Revises: 0009_reminder_identity
"""

import sqlalchemy as sa
from alembic import op

revision = "0010_personal_profiles"
down_revision = "0009_reminder_identity"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "user_profiles",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("user_id", sa.String(128), primary_key=True),
        sa.Column("account_id", sa.String(128), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("confirmed_json", sa.Text(), nullable=True),
        sa.Column("context_cleared", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("draft_json", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.String(64), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_user_profiles_revision"),
        sa.CheckConstraint(
            "state IN ('draft', 'completed', 'skipped')", name="ck_user_profiles_state"
        ),
    )


def downgrade():
    op.drop_table("user_profiles")
