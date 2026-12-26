"""Add tenant-scoped provider connections and one-time OAuth state.

Revision ID: 0005_hosted_connections
Revises: 0004_hardening
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_hosted_connections"
down_revision: str | Sequence[str] | None = "0004_hardening"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "provider_connections",
        sa.Column("connection_id", sa.String(128), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("provider_subject", sa.String(256), nullable=False),
        sa.Column("display_account", sa.String(320), nullable=False),
        sa.Column("scopes_json", sa.Text(), nullable=False),
        sa.Column("encryption_key_id", sa.String(128), nullable=False),
        sa.Column("nonce", sa.LargeBinary(12), nullable=False),
        sa.Column("token_ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False),
        sa.PrimaryKeyConstraint("connection_id"),
        sa.UniqueConstraint(
            "tenant_id", "user_id", "provider", name="uq_provider_connection_owner"
        ),
    )
    op.create_index(
        "ix_provider_connections_owner",
        "provider_connections",
        ["tenant_id", "user_id", "provider"],
    )

    op.create_table(
        "oauth_pending_states",
        sa.Column("state_hash", sa.String(64), nullable=False),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("session_hash", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("return_origin", sa.String(512), nullable=False),
        sa.Column("created_at", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.String(64), nullable=False),
        sa.Column("consumed_at", sa.String(64), nullable=True),
        sa.PrimaryKeyConstraint("state_hash"),
    )
    op.create_index(
        "ix_oauth_states_owner_expiry",
        "oauth_pending_states",
        ["tenant_id", "user_id", "expires_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_oauth_states_owner_expiry", table_name="oauth_pending_states")
    op.drop_table("oauth_pending_states")
    op.drop_index("ix_provider_connections_owner", table_name="provider_connections")
    op.drop_table("provider_connections")
