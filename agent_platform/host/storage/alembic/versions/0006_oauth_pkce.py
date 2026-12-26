"""Persist encrypted OAuth PKCE verifiers across callbacks."""

import sqlalchemy as sa
from alembic import op

revision = "0006_oauth_pkce"
down_revision = "0005_hosted_connections"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("oauth_pending_states", sa.Column("verifier_json", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("oauth_pending_states", "verifier_json")
