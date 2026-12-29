"""SQLite WAL engine setup, Alembic migration runner, and safe backup/restore."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any
from uuid import uuid4

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, event

_ALEMBIC_DIR = Path(__file__).parent / "alembic"
_BUSY_TIMEOUT_MS = 5_000


def _configure_sqlite_connection(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute(f"PRAGMA busy_timeout={_BUSY_TIMEOUT_MS}")
    finally:
        cursor.close()


def create_host_engine(db_path: Path) -> Engine:
    """Create a SQLAlchemy Core engine for `host.db` with WAL and foreign keys enabled."""
    resolved = db_path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{resolved}",
        connect_args={"timeout": _BUSY_TIMEOUT_MS / 1000, "check_same_thread": False},
        future=True,
    )
    event.listen(engine, "connect", _configure_sqlite_connection)
    return engine


def _build_alembic_config(db_path: Path) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(_ALEMBIC_DIR))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.resolve()}")
    return cfg


def upgrade_schema(db_path: Path) -> None:
    """Apply all Alembic migrations to `host.db`."""
    resolved = db_path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    config = _build_alembic_config(resolved)
    if resolved.exists() and resolved.stat().st_size:
        with sqlite3.connect(resolved) as source:
            try:
                current = source.execute("SELECT version_num FROM alembic_version").fetchone()
            except sqlite3.OperationalError:
                current = None
        target = ScriptDirectory.from_config(config).get_current_head()
        if current is None or current[0] != target:
            backup_database(
                resolved,
                resolved.parent / "backups" / f"pre-upgrade-{uuid4().hex}.db",
            )
    command.upgrade(config, "head")
    if resolved.exists():
        os.chmod(resolved, 0o600)


def backup_database(source_path: Path, backup_path: Path) -> Path:
    """Create a consistent WAL-safe SQLite backup with owner-only permissions."""
    src_resolved = source_path.resolve()
    dst_resolved = backup_path.resolve()
    dst_resolved.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst_resolved.parent / f".{dst_resolved.name}.{uuid4().hex}.tmp"
    src_conn = sqlite3.connect(src_resolved, timeout=_BUSY_TIMEOUT_MS / 1000)
    dst_conn = sqlite3.connect(tmp_path, timeout=_BUSY_TIMEOUT_MS / 1000)
    try:
        src_conn.backup(dst_conn)
        dst_conn.close()
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, dst_resolved)
    except Exception:
        dst_conn.close()
        tmp_path.unlink(missing_ok=True)
        raise
    finally:
        src_conn.close()
    return dst_resolved


def restore_database(backup_path: Path, target_path: Path) -> Path:
    """Atomically restore a SQLite backup into `target_path` with `0600` mode."""
    src_resolved = backup_path.resolve()
    dst_resolved = target_path.resolve()
    dst_resolved.parent.mkdir(parents=True, exist_ok=True)
    # Use SQLite backup API to verify the source is a readable SQLite database
    # and clean up any stale WAL/SHM sidecars at the destination.
    tmp_path = dst_resolved.parent / f".{dst_resolved.name}.{uuid4().hex}.tmp"
    src_conn = sqlite3.connect(src_resolved, timeout=_BUSY_TIMEOUT_MS / 1000)
    dst_conn = sqlite3.connect(tmp_path, timeout=_BUSY_TIMEOUT_MS / 1000)
    try:
        src_conn.backup(dst_conn)
        dst_conn.close()
        os.chmod(tmp_path, 0o600)
        for suffix in ("-wal", "-shm"):
            Path(f"{dst_resolved}{suffix}").unlink(missing_ok=True)
        os.replace(tmp_path, dst_resolved)
    except Exception:
        dst_conn.close()
        tmp_path.unlink(missing_ok=True)
        raise
    finally:
        src_conn.close()
    return dst_resolved
