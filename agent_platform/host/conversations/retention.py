"""Periodic chat expiry for the supported single-worker host."""

from collections.abc import Callable
from datetime import datetime
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler

from agent_platform.host.conversations.store import ConversationStore


class ConversationRetentionService:
    """Sweep all owners at startup and every 15 minutes, independent of UI activity."""

    def __init__(
        self, store: ConversationStore, clock: Callable[[], datetime], scheduler: Any | None = None
    ) -> None:
        self.store = store
        self.clock = clock
        self.scheduler = scheduler if scheduler is not None else BackgroundScheduler(timezone="UTC")

    def sweep(self) -> None:
        self.store.prune_expired(now=self.clock())

    def start(self) -> None:
        self.sweep()
        self.scheduler.add_job(
            self.sweep,
            "interval",
            minutes=15,
            id="chat-expiry",
            max_instances=1,
            coalesce=True,
            replace_existing=True,
        )
        self.scheduler.start()

    def stop(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=True)
