"""Explicit environment gate for tests that wake an event loop from worker threads."""

import asyncio

import pytest


def require_worker_wakeups() -> None:
    loop = asyncio.get_running_loop()
    wakeup_socket = getattr(loop, "_csock", None)
    if wakeup_socket is not None:
        try:
            wakeup_socket.send(b"")
        except PermissionError:
            pytest.skip("Sandbox denies asyncio socket wakeups required by worker/stdio tests")
