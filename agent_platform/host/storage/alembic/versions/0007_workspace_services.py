"""Track each user's enabled Google Workspace services independently."""

import sqlalchemy as sa
from alembic import op

revision = "0007_workspace_services"
down_revision = "0006_oauth_pkce"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workspace_services",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("user_id", sa.String(128), primary_key=True),
        sa.Column("connector_id", sa.String(64), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("bindings_json", sa.Text(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
    )
    # Preserve explicit Calendar connections; discovery is required before ready.
    op.execute(
        "INSERT INTO workspace_services SELECT tenant_id, user_id, 'google-calendar', "
        "1, '{}', 'verification_required' FROM provider_connections "
        "WHERE provider = 'google-calendar'"
    )


def downgrade() -> None:
    op.drop_table("workspace_services")
