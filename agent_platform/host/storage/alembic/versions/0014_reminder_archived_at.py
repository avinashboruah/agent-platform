"""Add archived_at column to reminders for non-destructive hiding of finished items."""

import sqlalchemy as sa
from alembic import op

revision = "0014_reminder_archived_at"
down_revision = "0013_personality_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("reminders", sa.Column("archived_at", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("reminders", "archived_at")
