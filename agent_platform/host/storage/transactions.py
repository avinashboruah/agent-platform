"""Acquire SQLite's writer slot before reading a read-modify-write transaction."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, Engine
from sqlalchemy.exc import OperationalError


@contextmanager
def write_transaction(engine: Engine) -> Iterator[Connection]:
    """Retry only lock acquisition; never replay a body or an external effect."""
    with engine.connect() as conn:
        for attempt in range(3):
            try:
                conn.exec_driver_sql("BEGIN IMMEDIATE")
                break
            except OperationalError as error:
                conn.rollback()
                code = getattr(error.orig, "sqlite_errorcode", 0) & 0xFF
                if code not in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED} or attempt == 2:
                    raise
                time.sleep(0.02 * (attempt + 1))
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
