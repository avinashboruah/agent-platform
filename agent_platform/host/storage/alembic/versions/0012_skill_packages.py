"""Persist verified skill guidance snapshots, independently of enablement."""

import sqlalchemy as sa
from alembic import op

revision = "0012_skill_packages"
down_revision = "0011_conversations"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "skill_packages",
        sa.Column("skill_id", sa.String(128), primary_key=True),
        sa.Column("manifest_json", sa.Text(), nullable=False),
        sa.Column("capabilities_json", sa.Text(), nullable=False),
        sa.Column("guidance_text", sa.Text(), nullable=False),
        sa.Column("package_sha256", sa.String(64), nullable=False),
    )


def downgrade():
    op.drop_table("skill_packages")
