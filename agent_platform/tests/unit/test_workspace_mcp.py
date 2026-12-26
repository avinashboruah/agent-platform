"""Shared Workspace transport and service permission regressions, without real accounts."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select

from agent_platform.host.connections.workspace import WorkspaceConnections
from agent_platform.host.connections.workspace_catalog import WORKSPACE_SERVICES
from agent_platform.host.mcp.registry import canonical_schema_hash
from agent_platform.host.mcp.workspace import WorkspaceMcpClient, WorkspaceMcpError
from agent_platform.host.storage.schema import oauth_pending_states
from agent_platform.tests.unit.test_google_calendar_connections import _service


def test_remote_transport_pins_schemas_filters_writes_and_validates_arguments(monkeypatch):
    from agent_platform.host.mcp import workspace as module

    schema = {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}
    calls = []
    tools = [SimpleNamespace(name=n, input_schema=schema) for n in ("get_message", "send_message")]

    class Session:
        async def initialize(self):
            pass

        async def list_tools(self, *, params):
            return SimpleNamespace(tools=tools, next_cursor=None)

        async def call_tool(self, name, args):
            calls.append((name, args))
            return SimpleNamespace(is_error=False, model_dump=lambda **kw: {"content": []})

    @asynccontextmanager
    async def transport(url, *, http_client):
        assert url == WORKSPACE_SERVICES["gmail"].endpoint
        assert http_client.headers["Authorization"] == "Bearer fake-user-token"
        yield None, None

    @asynccontextmanager
    async def session(*args):
        yield Session()

    monkeypatch.setattr(module, "streamable_http_client", transport)
    monkeypatch.setattr(module, "ClientSession", session)

    async def exercise():
        client = WorkspaceMcpClient()
        discovered = await client.request("gmail", "fake-user-token")
        assert set(discovered) == {"get_message"}
        expected = canonical_schema_hash(schema)
        for tool, arguments, pinned in (
            ("send_message", {"id": "x"}, expected),
            ("get_message", {"id": 1}, expected),
            ("get_message", {"id": "x"}, "stale-schema"),
        ):
            with pytest.raises(WorkspaceMcpError):
                await client.request(
                    "gmail", "fake-user-token", tool=tool, arguments=arguments, expected_hash=pinned
                )
        assert not calls
        await client.request(
            "gmail",
            "fake-user-token",
            tool="get_message",
            arguments={"id": "x"},
            expected_hash=expected,
        )
        assert calls == [("get_message", {"id": "x"})]

    asyncio.run(exercise())


def test_workspace_consent_is_incremental_and_services_are_independent(tmp_path, monkeypatch):
    from agent_platform.host.connections import workspace as module

    engine, provider, cipher, oauth = _service(tmp_path)

    async def inline_fake(fn, *args, **kwargs):
        return fn(*args, **kwargs)

    monkeypatch.setattr(module, "run_in_threadpool", inline_fake)
    monkeypatch.setattr(oauth, "credentials", lambda **kw: SimpleNamespace(token="test-access"))

    class FakeMcp(WorkspaceMcpClient):
        fail = False

        async def request(self, connector_id, token, **kwargs):
            if self.fail:
                raise WorkspaceMcpError("Unavailable")
            assert token == "test-access"
            return {"read_doc": {"hash": "test", "schema": {}}}

    mcp = FakeMcp()
    workspace = WorkspaceConnections(engine, oauth, mcp)

    async def connect(connector):
        url = workspace.start(
            connector_id=connector,
            tenant_id="a",
            user_id="u",
            session_token="s",
            return_origin="https://app.example.test",
        )
        state = parse_qs(urlparse(url).query)["state"][0]
        pending = oauth.consume_state(state=state, tenant_id="a", user_id="u", session_token="s")
        assert pending.connector_id == connector
        assert set(WORKSPACE_SERVICES[connector].scopes).issubset(pending.scopes)
        with engine.connect() as conn:
            encrypted = conn.execute(select(oauth_pending_states.c.verifier_json)).scalars().all()
            assert all(pending.code_verifier not in value for value in encrypted)
        return await workspace.finish(pending, state, "good-code")

    async def exercise():
        assert await connect("google-calendar")
        assert workspace.status("a", "u", "gmail")["status"] == "disconnected"
        assert workspace.status("other", "u", "google-calendar")["status"] == "disconnected"
        assert await connect("gmail")
        granted = oauth.status(tenant_id="a", user_id="u")["granted_scopes"]
        assert set(WORKSPACE_SERVICES["google-calendar"].scopes).issubset(granted)
        assert workspace.disable("a", "u", "gmail")
        with pytest.raises(WorkspaceMcpError):
            await workspace.read("a", "u", "gmail", "get_message", {})
        assert workspace.status("a", "u", "google-calendar")["status"] == "connected"
        mcp.fail = True
        assert not await workspace.verify("a", "u", "google-calendar")
        assert workspace.status("a", "u", "google-calendar")["status"] == "invalidated"
        assert workspace.status("a", "u", "google-calendar")["tools"] == []

    try:
        asyncio.run(exercise())
    finally:
        engine.dispose()


def test_calendar_mcp_result_validation_and_pagination():
    from agent_platform.adapters.calendar.workspace_calendar import read_calendar_day

    class FakeWorkspace:
        def __init__(self):
            self.calls = []

        async def read(self, tenant, user, connector, tool, args):
            self.calls.append(dict(args))
            if len(self.calls) == 1:
                return {
                    "structuredContent": {
                        "events": [
                            {
                                "id": "event-1",
                                "summary": "Meeting",
                                "start": {"dateTime": "2026-12-26T10:00:00+05:30"},
                                "end": {"dateTime": "2026-12-26T11:00:00+05:30"},
                            }
                        ],
                        "nextPageToken": "next",
                    }
                }
            return {"content": [{"type": "text", "text": '{"events": []}'}]}

    async def exercise():
        workspace = FakeWorkspace()
        result = await read_calendar_day(workspace, "a", "u", "2026-12-26", "Asia/Kolkata")
        assert result["events"][0]["id"] == "event-1"
        assert workspace.calls[0]["startTime"] == "2026-12-26T00:00:00"
        assert workspace.calls[1]["pageToken"] == "next"
        assert workspace.calls[0]["timeZone"] == "Asia/Kolkata"

    asyncio.run(exercise())


def test_stale_oauth_cannot_restore_a_revoked_account(tmp_path):
    from agent_platform.host.connections.contracts import ConnectionServiceError

    engine, provider, cipher, oauth = _service(tmp_path)

    def start():
        url = oauth.start(
            tenant_id="a", user_id="u", session_token="s", return_origin="https://app.example.test"
        )
        state = parse_qs(urlparse(url).query)["state"][0]
        return state, oauth.consume_state(
            state=state, tenant_id="a", user_id="u", session_token="s"
        )

    try:
        state, pending = start()
        oauth.finish(pending=pending, state=state, code="good-code")
        state, pending = start()
        oauth.disconnect(tenant_id="a", user_id="u")
        with pytest.raises(ConnectionServiceError, match="changed during sign-in"):
            oauth.finish(pending=pending, state=state, code="good-code")
        assert not oauth.status(tenant_id="a", user_id="u")["connected"]
    finally:
        engine.dispose()


def test_workspace_migration_preserves_existing_calendar_consent(tmp_path):
    from alembic import command
    from alembic.config import Config

    from agent_platform.host.storage.db import upgrade_schema
    from agent_platform.host.storage.schema import workspace_services

    engine, provider, cipher, oauth = _service(tmp_path)
    cfg = Config()
    cfg.set_main_option("script_location", "agent_platform/host/storage/alembic")
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{tmp_path / 'host.db'}")
    try:
        command.downgrade(cfg, "0006_oauth_pkce")
        url = oauth.start(
            tenant_id="a", user_id="u", session_token="s", return_origin="https://app.example.test"
        )
        state = parse_qs(urlparse(url).query)["state"][0]
        pending = oauth.consume_state(state=state, tenant_id="a", user_id="u", session_token="s")
        oauth.finish(pending=pending, state=state, code="good-code")
        before = oauth.credentials(tenant_id="a", user_id="u")
        upgrade_schema(tmp_path / "host.db")
        assert oauth.credentials(tenant_id="a", user_id="u") == before
        with engine.connect() as conn:
            row = conn.execute(select(workspace_services)).mappings().one()
        assert row["enabled"] and row["connector_id"] == "google-calendar"
        assert row["last_error"] == "verification_required"
    finally:
        engine.dispose()
