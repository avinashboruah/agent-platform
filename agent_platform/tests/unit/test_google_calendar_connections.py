"""Isolation, encrypted storage, and OAuth-state tests for hosted Calendar connections."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx2
import pytest
from sqlalchemy import select

from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.connections.contracts import ConnectionServiceError, OAuthGrant
from agent_platform.host.connections.credentials import (
    AesGcmSecretCipher,
    CredentialEncryptionError,
    EncryptedSecret,
    StaticEncryptionKeyRing,
)
from agent_platform.host.connections.google_oauth import (
    GOOGLE_PROVIDER,
    GOOGLE_SCOPES,
)
from agent_platform.host.connections.service import OAuthConnectionService
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import provider_connections

BASE_TIME = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)
TOKEN_A = "test-login-a"
TOKEN_B = "test-login-b"


class FakeGoogleOAuthProvider:
    def __init__(self) -> None:
        self.revoked: list[str] = []
        self.verifiers: dict[str, str] = {}

    def authorization_url(
        self, *, state: str, code_verifier: str, scopes: tuple[str, ...] = ()
    ) -> str:
        self.verifiers[state] = code_verifier
        return f"https://accounts.google.com/o/oauth2/auth?state={state}"

    def exchange_code(
        self, *, state: str, code: str, code_verifier: str, scopes: tuple[str, ...] = ()
    ) -> OAuthGrant:
        assert code_verifier == self.verifiers[state]
        if code != "good-code":
            raise ConnectionServiceError("Google sign-in failed.")
        return OAuthGrant(
            provider_subject="test-subject",
            display_account=f"{state[:8]}@example.test",
            granted_scopes=scopes or GOOGLE_SCOPES,
            token_json=f'{{"refresh_token":"refresh-{state[:8]}"}}',
        )

    def credentials_from_json(self, token_json: str) -> tuple[object, None]:
        return token_json, None

    def revoke(self, token_json: str) -> None:
        self.revoked.append(token_json)


def _service(tmp_path, *, now: datetime = BASE_TIME):
    path = tmp_path / "host.db"
    upgrade_schema(path)
    engine = create_host_engine(path)
    provider = FakeGoogleOAuthProvider()
    cipher = AesGcmSecretCipher(
        StaticEncryptionKeyRing(active_key_id="test-v1", keys={"test-v1": b"k" * 32})
    )
    service = OAuthConnectionService(
        provider_id=GOOGLE_PROVIDER,
        engine=engine,
        provider=provider,
        cipher=cipher,
        clock=lambda: now,
    )
    return engine, provider, cipher, service


def test_token_cipher_is_authenticated_and_bound_to_owner() -> None:
    cipher = AesGcmSecretCipher(StaticEncryptionKeyRing(active_key_id="v1", keys={"v1": b"k" * 32}))
    encrypted = cipher.encrypt(
        "refresh-token",
        tenant_id="tenant-a",
        user_id="user-a",
        provider=GOOGLE_PROVIDER,
        connection_id="connection-a",
    )
    assert b"refresh-token" not in encrypted.ciphertext
    assert (
        cipher.decrypt(
            encrypted,
            tenant_id="tenant-a",
            user_id="user-a",
            provider=GOOGLE_PROVIDER,
            connection_id="connection-a",
        )
        == "refresh-token"
    )
    with pytest.raises(CredentialEncryptionError):
        cipher.decrypt(
            encrypted,
            tenant_id="tenant-a",
            user_id="user-b",
            provider=GOOGLE_PROVIDER,
            connection_id="connection-a",
        )
    tampered = EncryptedSecret(
        key_id=encrypted.key_id,
        nonce=encrypted.nonce,
        ciphertext=encrypted.ciphertext[:-1] + bytes([encrypted.ciphertext[-1] ^ 1]),
    )
    with pytest.raises(CredentialEncryptionError):
        cipher.decrypt(
            tampered,
            tenant_id="tenant-a",
            user_id="user-a",
            provider=GOOGLE_PROVIDER,
            connection_id="connection-a",
        )


def test_pending_state_is_one_use_expiring_and_bound_to_owner_session(tmp_path) -> None:
    _, _, _, service = _service(tmp_path)
    auth_url = service.start(
        tenant_id="tenant-a",
        user_id="user-a",
        session_token="session-a",
        return_origin="https://app.example.test",
    )
    state = parse_qs(urlparse(auth_url).query)["state"][0]
    with pytest.raises(ConnectionServiceError):
        service.consume_state(
            state=state,
            tenant_id="tenant-a",
            user_id="user-b",
            session_token="session-b",
        )
    pending = service.consume_state(
        state=state,
        tenant_id="tenant-a",
        user_id="user-a",
        session_token="session-a",
    )
    assert pending.return_origin == "https://app.example.test"
    with pytest.raises(ConnectionServiceError):
        service.consume_state(
            state=state,
            tenant_id="tenant-a",
            user_id="user-a",
            session_token="session-a",
        )

    expired_engine, _, _, expired_service = _service(tmp_path / "expired", now=BASE_TIME)
    expired_url = expired_service.start(
        tenant_id="tenant-a",
        user_id="user-a",
        session_token="session-a",
        return_origin="https://app.example.test",
    )
    expired_state = parse_qs(urlparse(expired_url).query)["state"][0]
    expired_service._clock = lambda: BASE_TIME + timedelta(minutes=11)
    with pytest.raises(ConnectionServiceError):
        expired_service.consume_state(
            state=expired_state,
            tenant_id="tenant-a",
            user_id="user-a",
            session_token="session-a",
        )
    expired_engine.dispose()


def test_connection_records_and_credentials_are_scoped_per_user(tmp_path) -> None:
    engine, provider, _, service = _service(tmp_path)
    try:
        pending_a_url = service.start(
            tenant_id="tenant-a",
            user_id="user-a",
            session_token="session-a",
            return_origin="https://app.example.test",
        )
        state_a = parse_qs(urlparse(pending_a_url).query)["state"][0]
        pending_a = service.consume_state(
            state=state_a,
            tenant_id="tenant-a",
            user_id="user-a",
            session_token="session-a",
        )
        account_a = service.finish(pending=pending_a, state=state_a, code="good-code")

        pending_b_url = service.start(
            tenant_id="tenant-a",
            user_id="user-b",
            session_token="session-b",
            return_origin="https://app.example.test",
        )
        state_b = parse_qs(urlparse(pending_b_url).query)["state"][0]
        pending_b = service.consume_state(
            state=state_b,
            tenant_id="tenant-a",
            user_id="user-b",
            session_token="session-b",
        )
        account_b = service.finish(pending=pending_b, state=state_b, code="good-code")

        assert account_a != account_b
        assert (
            service.status(tenant_id="tenant-a", user_id="user-a")["connected_account"] == account_a
        )
        assert (
            service.status(tenant_id="tenant-a", user_id="user-b")["connected_account"] == account_b
        )
        assert service.status(tenant_id="tenant-b", user_id="user-a")["connected"] is False
        credentials_a = service.credentials(tenant_id="tenant-a", user_id="user-a")
        credentials_b = service.credentials(tenant_id="tenant-a", user_id="user-b")
        assert isinstance(credentials_a, str) and "refresh-" in credentials_a
        assert isinstance(credentials_b, str) and credentials_a != credentials_b
    finally:
        engine.dispose()


def test_connect_and_disconnect_are_user_scoped_in_tools_api(tmp_path, monkeypatch) -> None:
    engine, provider, cipher, service = _service(tmp_path)
    sessions = SessionStore(
        access_tokens={
            TOKEN_A: AuthenticatedPrincipal("tenant-a", "user-a", "user-a", "acct", "user-a"),
            TOKEN_B: AuthenticatedPrincipal("tenant-a", "user-b", "user-b", "acct", "user-b"),
        }
    )
    from agent_platform.host.connections import workspace as workspace_module
    from agent_platform.host.mcp.workspace import WorkspaceMcpClient

    async def inline_fake(function, *args, **kwargs):
        return function(*args, **kwargs)

    class FakeWorkspaceMcp(WorkspaceMcpClient):
        async def request(self, connector_id, token, **kwargs):
            return {"list_events": {"schema": {}, "hash": "test-hash"}}

    monkeypatch.setattr(workspace_module, "run_in_threadpool", inline_fake)
    monkeypatch.setattr("agent_platform.host.api.app.run_in_threadpool", inline_fake)
    monkeypatch.setattr(
        service, "credentials", lambda **kwargs: SimpleNamespace(token="fake-access")
    )
    app = create_app(
        workspace_mcp=FakeWorkspaceMcp(),
        engine=engine,
        checkpoints_path=tmp_path / "checkpoints.db",
        sessions=sessions,
        google_connections=service,
        allowed_origins=frozenset({"http://testserver"}),
    )

    async def exercise_api() -> None:
        transport = httpx2.ASGITransport(app=app)
        async with (
            httpx2.AsyncClient(transport=transport, base_url="http://testserver") as client_a,
            httpx2.AsyncClient(transport=transport, base_url="http://testserver") as client_b,
        ):
            for client, token in ((client_a, TOKEN_A), (client_b, TOKEN_B)):
                response = await client.post(
                    "/api/auth/login",
                    json={"token": token},
                    headers={"Origin": "http://testserver"},
                )
                assert response.status_code == 200
                assert "samesite=lax" in response.headers["set-cookie"].lower()

            started = await client_a.post(
                "/api/mcp/connectors/google-calendar/connect",
                json={},
                headers={"Origin": "http://testserver"},
            )
            assert started.status_code == 200
            state = parse_qs(urlparse(started.json()["authorization_url"]).query)["state"][0]
            callback = await client_a.get(
                "/api/connections/google/callback",
                params={"state": state, "code": "good-code"},
                follow_redirects=False,
            )
            assert callback.status_code == 303
            assert "calendar_connection=connected" in callback.headers["location"]

            connectors_a = (await client_a.get("/api/mcp/connectors")).json()["connectors"]
            connectors_b = (await client_b.get("/api/mcp/connectors")).json()["connectors"]
            google_a = next(
                item for item in connectors_a if item["connector_id"] == GOOGLE_PROVIDER
            )
            google_b = next(
                item for item in connectors_b if item["connector_id"] == GOOGLE_PROVIDER
            )
            assert google_a["status"] == "connected"
            assert google_a["connected_account"]
            assert google_b["status"] == "disconnected"

            disconnected = await client_a.post(
                "/api/mcp/connectors/google-calendar/disconnect",
                headers={"Origin": "http://testserver"},
            )
            assert disconnected.status_code == 200
            # Disabling a card keeps shared consent for the other services.
            assert service.status(tenant_id="tenant-a", user_id="user-a")["connected"] is True
            assert len(provider.revoked) == 0
            gmail = await client_a.post(
                "/api/mcp/connectors/gmail/connect",
                json={},
                headers={"Origin": "http://testserver"},
            )
            gmail_state = parse_qs(urlparse(gmail.json()["authorization_url"]).query)["state"][0]
            gmail_callback = await client_a.get(
                "/api/connections/google/callback",
                params={"state": gmail_state, "code": "good-code"},
                follow_redirects=False,
            )
            assert gmail_callback.status_code == 303
            catalog = (await client_a.get("/api/mcp/connectors")).json()["connectors"]
            assert next(c for c in catalog if c["connector_id"] == "gmail")["status"] == "connected"
            assert (
                next(c for c in catalog if c["connector_id"] == GOOGLE_PROVIDER)["status"]
                == "disconnected"
            )
            forbidden = await client_a.post(
                "/api/mcp/connectors/gmail/read/send_message",
                json={},
                headers={"Origin": "http://testserver"},
            )
            assert forbidden.status_code == 403
            revoked = await client_a.post(
                "/api/connections/google/disconnect", headers={"Origin": "http://testserver"}
            )
            assert revoked.status_code == 200
            assert service.status(tenant_id="tenant-a", user_id="user-a")["connected"] is False
            assert len(provider.revoked) == 1

            with engine.connect() as conn:
                stored = conn.execute(select(provider_connections.c.token_ciphertext)).first()
            assert stored is None

    try:
        asyncio.run(exercise_api())
    finally:
        engine.dispose()


def test_shared_service_isolates_providers_for_the_same_user(tmp_path) -> None:
    engine, provider, cipher, google = _service(tmp_path)
    other = OAuthConnectionService(
        provider_id="example-provider",
        engine=engine,
        provider=provider,
        cipher=cipher,
        clock=lambda: BASE_TIME,
    )
    try:
        states = {}
        for service in (google, other):
            url = service.start(
                tenant_id="tenant-a",
                user_id="user-a",
                session_token="session-a",
                return_origin="https://app.example.test",
            )
            states[service.provider_id] = parse_qs(urlparse(url).query)["state"][0]
        with pytest.raises(ConnectionServiceError):
            other.consume_state(
                state=states[GOOGLE_PROVIDER],
                tenant_id="tenant-a",
                user_id="user-a",
                session_token="session-a",
            )
        for service in (google, other):
            state = states[service.provider_id]
            pending = service.consume_state(
                state=state,
                tenant_id="tenant-a",
                user_id="user-a",
                session_token="session-a",
            )
            if service is google:
                with pytest.raises(ConnectionServiceError):
                    other.finish(pending=pending, state=state, code="good-code")
            service.finish(pending=pending, state=state, code="good-code")
        assert google.credentials(tenant_id="tenant-a", user_id="user-a") != other.credentials(
            tenant_id="tenant-a", user_id="user-a"
        )
        other.disconnect(tenant_id="tenant-a", user_id="user-a")
        assert google.status(tenant_id="tenant-a", user_id="user-a")["connected"] is True
        assert other.status(tenant_id="tenant-a", user_id="user-a")["connected"] is False
    finally:
        engine.dispose()


def test_google_adapter_preserves_pkce_across_separate_flow_instances(monkeypatch) -> None:
    import base64
    import hashlib

    from google_auth_oauthlib.flow import Flow

    from agent_platform.host.connections.google_oauth import GoogleWebOAuthProvider

    provider = GoogleWebOAuthProvider(
        client_id="test-client",
        client_secret="test-secret",
        redirect_uri="http://127.0.0.1:8000/api/connections/google/callback",
    )
    verifier = "v" * 64
    url = provider.authorization_url(state="test-state", code_verifier=verifier)
    query = parse_qs(urlparse(url).query)
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    assert query["code_challenge"] == [expected]
    assert query["code_challenge_method"] == ["S256"]

    class ExchangeReached(Exception):
        pass

    def capture_exchange(flow, **kwargs):
        assert flow.code_verifier == verifier
        assert kwargs["code"] == "test-code"
        raise ExchangeReached

    monkeypatch.setattr(Flow, "fetch_token", capture_exchange)
    with pytest.raises(ConnectionServiceError) as failure:
        provider.exchange_code(state="test-state", code="test-code", code_verifier=verifier)
    assert isinstance(failure.value.__cause__, ExchangeReached)


def test_google_adapter_uses_canonical_scopes_without_incremental_expansion(monkeypatch) -> None:
    from google_auth_oauthlib.flow import Flow
    from oauthlib.oauth2.rfc6749.parameters import validate_token_parameters
    from oauthlib.oauth2.rfc6749.tokens import OAuth2Token

    from agent_platform.host.connections.google_oauth import GoogleWebOAuthProvider

    assert "email" not in GOOGLE_SCOPES
    assert "https://www.googleapis.com/auth/userinfo.email" in GOOGLE_SCOPES

    provider = GoogleWebOAuthProvider(
        client_id="test-client",
        client_secret="test-secret",
        redirect_uri="http://127.0.0.1:8000/api/connections/google/callback",
    )
    url = provider.authorization_url(state="test-state", code_verifier="v" * 64)
    query = parse_qs(urlparse(url).query)
    assert "include_granted_scopes" not in query

    # Google returns canonical full scope URLs in the token response.
    token = OAuth2Token(
        {
            "access_token": "fake",
            "token_type": "Bearer",
            "scope": (
                "openid https://www.googleapis.com/auth/userinfo.email "
                "https://www.googleapis.com/auth/calendar.readonly "
                "https://www.googleapis.com/auth/calendar.events"
            ),
        },
        old_scope=list(GOOGLE_SCOPES),
    )
    assert token.scope_changed is False
    validate_token_parameters(token)

    def raise_scope_warning(_flow, **_kwargs):
        raise Warning("Scope has changed")

    monkeypatch.setattr(Flow, "fetch_token", raise_scope_warning)
    with pytest.raises(ConnectionServiceError, match="different permissions"):
        provider.exchange_code(state="test-state", code="test-code", code_verifier="v" * 64)


def test_google_adapter_revokes_token_via_oauth_endpoint(monkeypatch) -> None:
    import google.auth.transport.requests as req_mod

    from agent_platform.host.connections.google_oauth import GoogleWebOAuthProvider

    provider = GoogleWebOAuthProvider(
        client_id="test-client",
        client_secret="test-secret",
        redirect_uri="http://127.0.0.1:8000/api/connections/google/callback",
    )
    calls: list[dict[str, object]] = []
    status_box = {"status": 200, "data": b""}

    class FakeResponse:
        def __init__(self, status: int, data: bytes) -> None:
            self.status = status
            self.data = data

    class FakeRequest:
        def __call__(self, url, method="GET", body=None, headers=None, timeout=None, **_kwargs):
            calls.append(
                {
                    "url": url,
                    "method": method,
                    "body": body,
                    "headers": headers,
                    "timeout": timeout,
                }
            )
            return FakeResponse(int(status_box["status"]), bytes(status_box["data"]))  # type: ignore[arg-type]

    monkeypatch.setattr(req_mod, "Request", FakeRequest)
    provider.revoke('{"refresh_token": "fake-refresh", "token": "fake-access"}')
    assert len(calls) == 1
    assert calls[0]["url"] == "https://oauth2.googleapis.com/revoke"
    assert calls[0]["method"] == "POST"
    assert calls[0]["body"] == b"token=fake-refresh"
    assert calls[0]["headers"] == {"Content-Type": "application/x-www-form-urlencoded"}

    # Already-revoked token returns 400 invalid_token; user can still disconnect cleanly.
    status_box["status"] = 400
    status_box["data"] = b'{"error": "invalid_token"}'
    provider.revoke('{"refresh_token": "fake-refresh"}')

    # Server error does not falsely confirm disconnect.
    status_box["status"] = 500
    status_box["data"] = b""
    with pytest.raises(ConnectionServiceError, match="did not confirm disconnect"):
        provider.revoke('{"refresh_token": "fake-refresh"}')
