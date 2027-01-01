"""Scheduler single-worker ownership lock boundary (POSIX implementation today)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import BinaryIO, Protocol


class SchedulerLock(Protocol):
    """Abstract single-worker ownership guard for a scheduler store."""

    def acquire(self) -> None: ...
    def release(self) -> None: ...


class FileProcessLock:
    """Single-host POSIX flock lock for a local `scheduler.db`.

    Multi-host or Windows deployments require a dedicated lock implementation
    before sharing scheduler ownership.
    """

    def __init__(self, lock_path: Path) -> None:
        self._lock_path = lock_path
        self._file: BinaryIO | None = None

    def acquire(self) -> None:
        if os.name != "posix":
            raise NotImplementedError(
                "Local scheduler file locking currently supports POSIX hosts only."
            )
        import fcntl

        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self._lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        file_obj = os.fdopen(fd, "a+b")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            file_obj.close()
            raise RuntimeError(
                "A notification scheduler is already running for this data directory."
            ) from None
        self._file = file_obj

    def release(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None
