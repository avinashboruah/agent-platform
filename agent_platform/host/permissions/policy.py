"""Deterministic default-deny permission policy backed by `host.db`."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import Connection, and_, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from agent_platform.host.storage.schema import permissions

PolicyEffect = Literal["allow_auto", "needs_approval", "deny"]


def _iso_utc(now: datetime) -> str:
    return now.astimezone(UTC).isoformat()


def set_permission(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    agent_id: str,
    account_id: str,
    tool_name: str,
    effect: PolicyEffect,
    now: datetime,
) -> None:
    """Create or update an explicit tool permission grant."""
    stmt = sqlite_insert(permissions).values(
        tenant_id=tenant_id,
        user_id=user_id,
        agent_id=agent_id,
        account_id=account_id,
        tool_name=tool_name,
        effect=effect,
        updated_at=_iso_utc(now),
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["tenant_id", "user_id", "agent_id", "account_id", "tool_name"],
        set_={"effect": effect, "updated_at": _iso_utc(now)},
    )
    conn.execute(stmt)


def revoke_permission(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    agent_id: str,
    account_id: str,
    tool_name: str,
    now: datetime,
) -> None:
    """Explicitly deny a tool permission immediately."""
    set_permission(
        conn,
        tenant_id=tenant_id,
        user_id=user_id,
        agent_id=agent_id,
        account_id=account_id,
        tool_name=tool_name,
        effect="deny",
        now=now,
    )


def evaluate_policy(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    agent_id: str,
    account_id: str,
    tool_name: str,
) -> PolicyEffect:
    """Return the live policy effect; missing grants fail closed to `deny`."""
    stmt = select(permissions.c.effect).where(
        and_(
            permissions.c.tenant_id == tenant_id,
            permissions.c.user_id == user_id,
            permissions.c.agent_id == agent_id,
            permissions.c.account_id == account_id,
            permissions.c.tool_name == tool_name,
        )
    )
    row = conn.execute(stmt).first()
    if row is None:
        return "deny"
    effect: str = row[0]
    if effect == "allow_auto":
        return "allow_auto"
    if effect == "needs_approval":
        return "needs_approval"
    return "deny"


def seed_local_task_policy(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    agent_id: str = "life-agent",
    account_id: str = "local",
    now: datetime,
) -> None:
    """Seed minimal Phase 1C policy: list automatically, ask before creating tasks."""
    set_permission(
        conn,
        tenant_id=tenant_id,
        user_id=user_id,
        agent_id=agent_id,
        account_id=account_id,
        tool_name="tasks.list",
        effect="allow_auto",
        now=now,
    )
    set_permission(
        conn,
        tenant_id=tenant_id,
        user_id=user_id,
        agent_id=agent_id,
        account_id=account_id,
        tool_name="tasks.create",
        effect="needs_approval",
        now=now,
    )
