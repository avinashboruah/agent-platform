"""Short-lived LiveKit room token minting with strict consent and privacy gates."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

from agent_platform.adapters.livekit.session import VoiceConsent
from agent_platform.host.errors import PermissionDeniedError
from agent_platform.shared.contracts import PrivacyPolicy


class VoiceConfigError(RuntimeError):
    """Raised when LiveKit credentials are missing or voice extra is unavailable."""


@dataclass(frozen=True, slots=True)
class VoiceTokenBundle:
    """Safe connection bundle returned to an authenticated browser/phone client."""

    url: str
    room: str
    token: str
    expires_in_seconds: int


def is_voice_configured() -> bool:
    """Return True when all three required LiveKit env vars are present."""
    return all(
        bool(os.environ.get(k, "").strip())
        for k in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
    )


def mint_voice_token(
    *,
    user_id: str,
    tenant_id: str,
    consent: VoiceConsent,
    privacy_policy: PrivacyPolicy,
    ttl_seconds: int = 600,
    room_name: str | None = None,
) -> VoiceTokenBundle:
    """Mint a short-lived single-room LiveKit JWT with recording disabled."""
    if not consent.media_consent:
        raise PermissionDeniedError("Explicit media consent is required before starting voice.")
    if privacy_policy == "local_only":
        raise PermissionDeniedError(
            "Private (local_only) sessions cannot connect to cloud LiveKit realtime audio."
        )

    url = os.environ.get("LIVEKIT_URL", "").strip()
    api_key = os.environ.get("LIVEKIT_API_KEY", "").strip()
    api_secret = os.environ.get("LIVEKIT_API_SECRET", "").strip()
    if not (url and api_key and api_secret):
        raise VoiceConfigError("LiveKit credentials are not configured in .env.")

    try:
        from livekit import api as lk_api
    except ImportError as exc:
        raise VoiceConfigError(
            "LiveKit voice extra is not installed. Run: uv sync --extra voice"
        ) from exc

    room = room_name or f"life-{tenant_id}-{user_id}-{uuid4().hex[:10]}"
    identity = f"{tenant_id}:{user_id}"
    jwt_token = (
        lk_api.AccessToken(api_key=api_key, api_secret=api_secret)
        .with_identity(identity)
        .with_name(user_id)
        .with_ttl(timedelta(seconds=ttl_seconds))
        .with_grants(
            lk_api.VideoGrants(
                room_join=True,
                room=room,
                room_record=False,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=True,
            )
        )
        .to_jwt()
    )
    return VoiceTokenBundle(
        url=url,
        room=room,
        token=jwt_token,
        expires_in_seconds=ttl_seconds,
    )
