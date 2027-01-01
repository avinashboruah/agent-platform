"""Owner-scoped bounded sequenced event log for SSE replay (never re-runs commands)."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock

from agent_platform.shared.contracts import EventType, HostEvent, canonical_json

DEFAULT_MAX_STREAMS = 500
DEFAULT_MAX_EVENTS_PER_STREAM = 100
DEFAULT_STREAM_MAX_AGE = timedelta(hours=2)


@dataclass(frozen=True, slots=True)
class _StreamKey:
    tenant_id: str
    user_id: str
    request_id: str


@dataclass(slots=True)
class _StreamEntry:
    events: list[HostEvent]
    next_seq: int
    updated_at: datetime


class EventLog:
    """Thread-safe bounded in-memory owner-scoped buffer for request SSE streams."""

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        max_streams: int = DEFAULT_MAX_STREAMS,
        max_events_per_stream: int = DEFAULT_MAX_EVENTS_PER_STREAM,
        max_age: timedelta = DEFAULT_STREAM_MAX_AGE,
    ) -> None:
        if max_streams < 1 or max_events_per_stream < 1:
            raise ValueError("EventLog bounds must be >= 1")
        self._clock = clock
        self._max_streams = max_streams
        self._max_events_per_stream = max_events_per_stream
        self._max_age = max_age
        self._lock = Lock()
        self._streams: OrderedDict[_StreamKey, _StreamEntry] = OrderedDict()

    def _evict_expired_locked(self, now: datetime) -> None:
        cutoff = now - self._max_age
        expired = [k for k, entry in self._streams.items() if entry.updated_at <= cutoff]
        for key in expired:
            self._streams.pop(key, None)

    def append(
        self,
        *,
        tenant_id: str,
        user_id: str,
        request_id: str,
        event_type: EventType,
        payload: dict[str, object],
    ) -> HostEvent:
        """Append the next monotonically sequenced HostEvent for an owner stream."""
        now = self._clock()
        key = _StreamKey(tenant_id, user_id, request_id)
        with self._lock:
            self._evict_expired_locked(now)
            entry = self._streams.get(key)
            if entry is None:
                while len(self._streams) >= self._max_streams:
                    self._streams.popitem(last=False)
                entry = _StreamEntry(events=[], next_seq=0, updated_at=now)
                self._streams[key] = entry
            event = HostEvent(
                request_id=request_id,
                sequence=entry.next_seq,
                type=event_type,
                payload_json=canonical_json(payload),
            )
            entry.next_seq += 1
            entry.updated_at = now
            entry.events.append(event)
            if len(entry.events) > self._max_events_per_stream:
                del entry.events[: len(entry.events) - self._max_events_per_stream]
            self._streams.move_to_end(key)
            return event

    def replay_since(
        self,
        *,
        tenant_id: str,
        user_id: str,
        request_id: str,
        after_seq: int = -1,
    ) -> list[HostEvent] | None:
        """Return events strictly after `after_seq`, or None if missing/expired/unauthorized."""
        now = self._clock()
        key = _StreamKey(tenant_id, user_id, request_id)
        with self._lock:
            self._evict_expired_locked(now)
            entry = self._streams.get(key)
            if entry is None:
                return None
            return [e for e in entry.events if e.sequence > after_seq]


def format_sse(event: HostEvent) -> str:
    """Encode a HostEvent as a Server-Sent Event frame with sequence ID."""
    return f"id: {event.sequence}\nevent: {event.type}\ndata: {event.model_dump_json()}\n\n"
