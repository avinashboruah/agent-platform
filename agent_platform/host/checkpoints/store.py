"""Owner-scoped LangGraph SQLite checkpointer kept separate from `host.db`."""

from __future__ import annotations

import hashlib
import os
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver

from agent_platform.host.errors import PermissionDeniedError


def scoped_thread_id(
    *,
    tenant_id: str,
    user_id: str,
    agent_id: str,
    request_key: str,
) -> str:
    """Derive a collision-resistant checkpoint thread ID bound to owner scope."""
    material = f"{tenant_id}\0{user_id}\0{agent_id}\0{request_key}"
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]
    return f"thr_{digest}"


def assert_checkpoint_owner(
    state_values: dict[str, Any],
    *,
    tenant_id: str,
    user_id: str,
    agent_id: str,
) -> None:
    """Verify loaded checkpoint state matches the active authenticated caller."""
    if (
        state_values.get("tenant_id") != tenant_id
        or state_values.get("user_id") != user_id
        or state_values.get("agent_id") != agent_id
    ):
        raise PermissionDeniedError("Checkpoint scope does not match authenticated caller.")


@contextmanager
def open_checkpointer(db_path: Path) -> Generator[SqliteSaver]:
    """Open `checkpoints.db` with `0600` permissions, isolated from `host.db`."""
    resolved = db_path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    if resolved.name == "host.db":
        raise ValueError("checkpoints must use a dedicated file, not host.db")
    conn = sqlite3.connect(str(resolved), check_same_thread=False)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        saver = SqliteSaver(conn)
        saver.setup()
        if resolved.exists():
            os.chmod(resolved, 0o600)
        yield saver
    finally:
        conn.close()
