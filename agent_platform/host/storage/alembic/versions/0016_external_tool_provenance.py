"""Retain external-tool provenance without storing raw tool results."""

import sqlalchemy as sa
from alembic import op

revision = "0016_external_tool_provenance"
down_revision = "0015_calendar_read_evidence"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "conversation_turns",
        sa.Column("used_external_tools", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )


def downgrade():
    op.drop_column("conversation_turns", "used_external_tools")
