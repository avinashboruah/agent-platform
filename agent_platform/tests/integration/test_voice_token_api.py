"""Integration tests for POST /api/voice/token consent, privacy, and secret isolation."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.storage.db import create_host_engine, upgrade_schema

TOKEN = "voice-test-user-token"
BASE_TIME = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)


def _make_client(tmp_path: Path, *, privacy_policy: str) -> tuple[TestClient, object]:
    host_db = tmp_path / "host.db"
    cp_db = tmp_path / "checkpoints.db"
    upgrade_schema(host_db)
    engine = create_host_engine(host_db)
    sessions = SessionStore(
        access_tokens={
            TOKEN: AuthenticatedPrincipal(
                tenant_id="local",
                user_id="local-user",
                actor_id="local-user",
                account_id="local",
                session_id="web-voice",
            )
        }
    )
    app = create_app(
        engine=engine,
        checkpoints_path=cp_db,
        sessions=sessions,
        privacy_policy=privacy_policy,  # type: ignore[arg-type]
        clock=lambda: BASE_TIME,
    )
    return TestClient(app), engine


def test_voice_token_requires_auth_consent_and_cloud_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Enforce auth, explicit consent, local_only block, and room_record=False in minted JWT."""
    fake_secret = "synthetic-livekit-api-secret-at-least-32-chars"
    monkeypatch.setenv("LIVEKIT_URL", "wss://synthetic.livekit.cloud")
    monkeypatch.setenv("LIVEKIT_API_KEY", "APISYNTHETICKEY")
    monkeypatch.setenv("LIVEKIT_API_SECRET", fake_secret)

    # local_only blocks direct cloud realtime audio.
    local_client, local_eng = _make_client(tmp_path / "local", privacy_policy="local_only")
    try:
        assert (
            local_client.post("/api/voice/token", json={"media_consent": True}).status_code == 401
        )
        hdrs = {"Authorization": f"Bearer {TOKEN}"}
        assert (
            local_client.post(
                "/api/voice/token", json={"media_consent": False}, headers=hdrs
            ).status_code
            == 403
        )
        assert (
            local_client.post(
                "/api/voice/token", json={"media_consent": True}, headers=hdrs
            ).status_code
            == 403
        )
    finally:
        local_eng.dispose()  # type: ignore[union-attr]

    # cloud_allowed + media_consent=True returns short-lived JWT with recording disabled.
    cloud_client, cloud_eng = _make_client(tmp_path / "cloud", privacy_policy="cloud_allowed")
    try:
        hdrs = {"Authorization": f"Bearer {TOKEN}"}
        res = cloud_client.post("/api/voice/token", json={"media_consent": True}, headers=hdrs)
        assert res.status_code == 200
        body = res.json()
        assert fake_secret not in res.text
        assert body["url"] == "wss://synthetic.livekit.cloud"
        assert body["expires_in_seconds"] == 600
        # Decode JWT payload segment to confirm room_record is strictly False.
        payload_b64 = body["token"].split(".")[1]
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        claims = json.loads(base64.urlsafe_b64decode(padded))
        assert claims["video"]["roomRecord"] is False
        assert claims["video"]["roomJoin"] is True
    finally:
        cloud_eng.dispose()  # type: ignore[union-attr]
