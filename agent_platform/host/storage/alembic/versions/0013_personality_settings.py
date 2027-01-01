"""Persist per-user, per-agent curated personality selections."""

import sqlalchemy as sa
from alembic import op

revision = "0013_personality_settings"
down_revision = "0012_skill_packages"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "personality_settings",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("user_id", sa.String(128), primary_key=True),
        sa.Column("agent_id", sa.String(128), primary_key=True),
        sa.Column("preset_id", sa.String(64), nullable=False),
        sa.Column("tone", sa.String(32), nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False),
    )


def downgrade():
    op.drop_table("personality_settings")
