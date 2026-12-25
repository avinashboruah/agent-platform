"""Notification provider protocol and deterministic fake adapter for Step 3."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

DeliveryState = Literal["accepted", "delivered", "failed", "unknown"]


@dataclass(frozen=True, slots=True)
class NotificationRequest:
    """Single-destination delivery payload passed to a notification adapter."""

    operation_id: str
    occurrence_key: str
    channel: str
    title: str
    message: str


@dataclass(frozen=True, slots=True)
class NotificationOutcome:
    """Explicit provider outcome keeping accepted, delivered, failed, and unknown distinct."""

    state: DeliveryState
    reason: str
    external_id: str | None = None


class NotificationProvider(Protocol):
    """Contract for delivery providers (fake, Apprise, etc.)."""

    def send(self, request: NotificationRequest) -> NotificationOutcome:
        """Deliver one notification to a single destination."""
        ...


class FakeNotificationProvider:
    """In-memory notification double with idempotency and failure injection."""

    def __init__(
        self,
        *,
        mode: DeliveryState = "delivered",
        deduplicate: bool = True,
    ) -> None:
        self.mode: DeliveryState = mode
        self.deduplicate = deduplicate
        self.sent: list[NotificationRequest] = []
        self._by_key: dict[str, NotificationOutcome] = {}

    def send(self, request: NotificationRequest) -> NotificationOutcome:
        if self.deduplicate and request.occurrence_key in self._by_key:
            return self._by_key[request.occurrence_key]

        if self.mode == "unknown":
            # Record ambiguous timeout without claiming delivery or refusal.
            return NotificationOutcome(state="unknown", reason="provider_timeout", external_id=None)
        if self.mode == "failed":
            outcome = NotificationOutcome(
                state="failed", reason="provider_refused", external_id=None
            )
            self._by_key[request.occurrence_key] = outcome
            return outcome

        self.sent.append(request)
        outcome = NotificationOutcome(
            state=self.mode,
            reason="provider_delivered" if self.mode == "delivered" else "provider_accepted",
            external_id=f"msg_{len(self.sent)}",
        )
        self._by_key[request.occurrence_key] = outcome
        return outcome
