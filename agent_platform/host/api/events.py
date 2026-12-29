"""Owner-scoped sequenced event log for SSE replay (never re-runs commands)."""

from __future__ import annotations

from dataclasses import dataclass
from threading import Lock

from agent_platform.shared.contracts import EventType, HostEvent, canonical_json


@dataclass(frozen=True, slots=True)
class _StreamKey:
    tenant_id: str
    user_id: str
    request_id: str


class EventLog:
    """Thread-safe in-memory owner-scoped sequence buffer for request SSE streams."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._streams: dict[_StreamKey, list[HostEvent]] = {}

    def append(
        self,
        *,
        tenant_id: str,
        user_id: str,
        request_id: str,
        event_type: EventType,
        payload: dict[str, object],
    ) -> HostEvent:
        """Append the next sequenced HostEvent for an authenticated owner stream."""
        key = _StreamKey(tenant_id, user_id, request_id)
        with self._lock:
            events = self._streams.setdefault(key, [])
            event = HostEvent(
                request_id=request_id,
                sequence=len(events),
                type=event_type,
                payload_json=canonical_json(payload),
            )
            events.append(event)
            return event

    def replay_since(
        self,
        *,
        tenant_id: str,
        user_id: str,
        request_id: str,
        after_seq: int = -1,
    ) -> list[HostEvent] | None:
        """Return events strictly after `after_seq`, or None if stream missing/unauthorized."""
        key = _StreamKey(tenant_id, user_id, request_id)
        with self._lock:
            events = self._streams.get(key)
            if events is None:
                return None
            return [e for e in events if e.sequence > after_seq]


def format_sse(event: HostEvent) -> str:
    """Encode a HostEvent as a Server-Sent Event frame with sequence ID."""
    return f"id: {event.sequence}\nevent: {event.type}\ndata: {event.model_dump_json()}\n\n"
