"""Deterministic default-deny permission policy backed by `host.db`."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import Connection, and_, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from agent_platform.host.storage.schema import permissions

PolicyEffect = Literal["allow_auto", "needs_approval", "deny"]

DIRECT_USER_REQUEST_SOURCES = frozenset({"cli", "web", "livekit"})
DIRECT_USER_DATA_SOURCES = frozenset({"user", "local"})
DIRECT_AUTO_TOOLS = frozenset(
    {"tasks.create", "tasks.update", "tasks.complete", "reminders.create"}
)


def _iso_utc(now: datetime) -> str:
    return now.astimezone(UTC).isoformat()


def _is_direct_user_origin(
    *,
    sources: Sequence[str] | None,
    request_source: str | None,
) -> bool:
    """Return True only when both data and request origin are direct user channels."""
    if sources is None or not sources:
        return False
    if any(tag not in DIRECT_USER_DATA_SOURCES for tag in sources):
        return False
    return not (request_source is not None and request_source not in DIRECT_USER_REQUEST_SOURCES)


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
    sources: Sequence[str] | None = None,
    request_source: str | None = None,
) -> PolicyEffect:
    """Return the live policy effect; missing grants fail closed to `deny`.

    For `tasks.create`, `allow_auto` applies only to direct user-initiated requests
    with direct user/local data sources; indirect or untrusted sources (email, web,
    mcp, external-file, scheduler, or mixed/missing sources) require approval.
    """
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
        if tool_name in DIRECT_AUTO_TOOLS and not _is_direct_user_origin(
            sources=sources,
            request_source=request_source,
        ):
            return "needs_approval"
        return "allow_auto"
    if effect == "needs_approval":
        return "needs_approval"
    return "deny"


def _seed_permission_if_missing(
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
    """Insert a default permission only if the user has no existing setting."""
    stmt = sqlite_insert(permissions).values(
        tenant_id=tenant_id,
        user_id=user_id,
        agent_id=agent_id,
        account_id=account_id,
        tool_name=tool_name,
        effect=effect,
        updated_at=_iso_utc(now),
    )
    stmt = stmt.on_conflict_do_nothing(
        index_elements=["tenant_id", "user_id", "agent_id", "account_id", "tool_name"]
    )
    conn.execute(stmt)


def seed_local_task_policy(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    agent_id: str = "life-agent",
    account_id: str = "local",
    tasks_create_effect: PolicyEffect = "allow_auto",
    now: datetime,
) -> None:
    """Seed default policy for new installations without overwriting existing choices.

    Direct user task creation defaults to `allow_auto` (indirect/external sources
    are still downgraded to `needs_approval` by `evaluate_policy`).
    """
    _seed_permission_if_missing(
        conn,
        tenant_id=tenant_id,
        user_id=user_id,
        agent_id=agent_id,
        account_id=account_id,
        tool_name="tasks.list",
        effect="allow_auto",
        now=now,
    )
    _seed_permission_if_missing(
        conn,
        tenant_id=tenant_id,
        user_id=user_id,
        agent_id=agent_id,
        account_id=account_id,
        tool_name="tasks.create",
        effect=tasks_create_effect,
        now=now,
    )
    mutation_defaults: tuple[tuple[str, PolicyEffect], ...] = (
        ("tasks.update", "allow_auto"),
        ("tasks.complete", "allow_auto"),
        ("tasks.delete", "needs_approval"),
    )
    for tool, effect in mutation_defaults:
        _seed_permission_if_missing(
            conn,
            tenant_id=tenant_id,
            user_id=user_id,
            agent_id=agent_id,
            account_id=account_id,
            tool_name=tool,
            effect=effect,
            now=now,
        )
    _seed_permission_if_missing(
        conn,
        tenant_id=tenant_id,
        user_id=user_id,
        agent_id=agent_id,
        account_id=account_id,
        tool_name="reminders.create",
        effect="allow_auto",
        now=now,
    )


def seed_notification_policy(
    conn: Connection,
    *,
    tenant_id: str,
    user_id: str,
    account_id: str,
    agent_id: str = "life-agent",
    now: datetime,
) -> None:
    """Enable opted-in local reminder delivery, preserving any existing denial."""
    _seed_permission_if_missing(
        conn,
        tenant_id=tenant_id,
        user_id=user_id,
        account_id=account_id,
        agent_id=agent_id,
        tool_name="notifications.send",
        effect="allow_auto",
        now=now,
    )
