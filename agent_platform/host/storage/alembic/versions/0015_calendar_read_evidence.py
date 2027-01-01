"""Keep bounded Calendar read metadata with its owning conversation turn."""

import sqlalchemy as sa
from alembic import op

revision = "0015_calendar_read_evidence"
down_revision = "0014_reminder_archived_at"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("conversation_turns", sa.Column("calendar_read_json", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("conversation_turns", "calendar_read_json")
