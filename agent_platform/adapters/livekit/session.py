"""LiveKit native speech-to-speech boundary enforcing consent, channel, and cancel isolation.

Safety invariants:
- No media connection opens without explicit `media_consent=True`.
- Raw recordings and long-lived transcripts default to `False`.
- `local_only` sessions are blocked from direct-to-cloud realtime audio.
- The untrusted client media data channel permits ONLY `session.close`.
- Partial transcripts never trigger host requests or writes.
- Speech interruption, request cancellation, and reminder cancellation are separate actions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import Engine

from agent_platform.host.approvals.service import cancel_operation
from agent_platform.host.errors import PermissionDeniedError
from agent_platform.host.scheduler.reminders import cancel_reminder
from agent_platform.host.security.masking import StreamingSecretMasker
from agent_platform.shared.contracts import (
    ClientInput,
    HostContext,
    HostRequest,
    PrivacyPolicy,
    bind_host_request,
)

ALLOWED_CLIENT_CHANNEL_EVENTS: frozenset[str] = frozenset({"session.close"})
SpokenDecision = Literal["yes", "no"]


@dataclass(frozen=True, slots=True)
class VoiceConsent:
    """Explicit consent flags captured before opening a LiveKit media room."""

    media_consent: bool
    raw_recording: bool = False
    store_transcript: bool = False


@dataclass(frozen=True, slots=True)
class VoiceSessionConfig:
    """Configuration for one 1-on-1 LiveKit voice session."""

    room_id: str
    privacy_policy: PrivacyPolicy = "local_only"
    direct_cloud_realtime: bool = False
    timezone: str = "Asia/Kolkata"


@dataclass(frozen=True, slots=True)
class TranscriptChunk:
    """One streamed STT / realtime model transcript fragment."""

    turn_id: str
    text: str
    is_final: bool


def parse_unambiguous_spoken_decision(text: str) -> SpokenDecision | None:
    """Accept only unambiguous yes/no confirmations; never infer consent from casual filler."""
    cleaned = text.strip().lower().strip(".!?")
    if cleaned in {"yes", "yes please", "confirm", "approve"}:
        return "yes"
    if cleaned in {"no", "no thanks", "decline", "cancel", "deny"}:
        return "no"
    return None


def validate_client_data_channel_event(event: dict[str, Any]) -> str:
    """Allow only validated `session.close` from the untrusted client data channel."""
    event_type = event.get("type")
    if not isinstance(event_type, str) or event_type not in ALLOWED_CLIENT_CHANNEL_EVENTS:
        raise PermissionDeniedError(
            "Client media data channel event rejected. Only 'session.close' is allowed."
        )
    if set(event.keys()) != {"type"}:
        raise PermissionDeniedError("Unexpected fields on client media data channel event.")
    return event_type


class VoiceSessionController:
    """Host-side guard around one optional 1-on-1 LiveKit session."""

    def __init__(
        self,
        *,
        config: VoiceSessionConfig,
        consent: VoiceConsent,
        context: HostContext,
        masker: StreamingSecretMasker | None = None,
    ) -> None:
        if not consent.media_consent:
            raise PermissionDeniedError("Explicit media consent is required before connecting.")
        if config.privacy_policy == "local_only" and config.direct_cloud_realtime:
            raise PermissionDeniedError(
                "local_only sessions cannot use direct-to-cloud realtime audio."
            )
        self.config = config
        self.consent = consent
        self.context = context
        self._masker = masker or StreamingSecretMasker()
        self.connected = True
        self.capturing_audio = True
        self.audio_playing = False
        self.last_output_redacted: list[str] = []

    def receive_client_event(self, event: dict[str, Any]) -> str:
        """Process an untrusted client data channel message (hang-up only)."""
        event_type = validate_client_data_channel_event(event)
        if event_type == "session.close":
            self.disconnect()
        return event_type

    def emit_spoken_chunk(self, chunk: str) -> str:
        """Redact secrets across streamed chunks before forwarding text/captions."""
        safe = self._masker.push(chunk)
        if safe:
            self.last_output_redacted.append(safe)
        return safe

    def flush_spoken_output(self) -> str:
        safe = self._masker.flush()
        if safe:
            self.last_output_redacted.append(safe)
        return safe

    def interrupt_speech(self) -> None:
        """Stop audio playback only (never cancels work operations or reminders)."""
        self.audio_playing = False

    def disconnect(self) -> None:
        """Stop media capture and close session without deleting saved tasks or reminders."""
        self.audio_playing = False
        self.capturing_audio = False
        self.connected = False

    def delegate_transcript_to_host(
        self,
        chunk: TranscriptChunk,
        *,
        mode: Literal["preview", "execute"] = "execute",
        request_id: str | None = None,
    ) -> HostRequest | None:
        """Convert only finalized turns into HostRequest; partial chunks trigger nothing."""
        if not self.connected:
            raise PermissionDeniedError("Voice session is disconnected.")
        if not chunk.is_final:
            return None
        client_input = ClientInput(
            text=chunk.text,
            request_key=f"voice-{self.config.room_id}-{chunk.turn_id}",
            timezone=self.config.timezone,
            mode=mode,
        )
        return bind_host_request(client_input, self.context, request_id=request_id)

    def cancel_work_request(
        self,
        engine: Engine,
        *,
        operation_id: str,
        now: datetime | None = None,
    ) -> str:
        """Explicitly cancel undispatched host work (separate from stopping speech)."""
        op = cancel_operation(
            engine,
            tenant_id=self.context.tenant_id,
            user_id=self.context.user_id,
            operation_id=operation_id,
            now=now or datetime.now(UTC),
        )
        return op.state

    def cancel_scheduled_reminder(
        self,
        engine: Engine,
        *,
        reminder_id: str,
        now: datetime | None = None,
    ) -> str:
        """Explicitly cancel a saved reminder (separate from speech and request cancel)."""
        rem = cancel_reminder(
            engine,
            tenant_id=self.context.tenant_id,
            user_id=self.context.user_id,
            reminder_id=reminder_id,
            now=now or datetime.now(UTC),
        )
        return rem.state
