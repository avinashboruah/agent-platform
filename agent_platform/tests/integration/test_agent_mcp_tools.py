"""Shared tool discovery, explicit grants, host dispatch and bounded agent reasoning."""

import asyncio
import json
from datetime import UTC, datetime
from typing import TypedDict

import httpx
import pytest
from sqlalchemy import func, select

from agent_platform.adapters.models.langchain_model import AgentTaskDraft, LangChainTaskModel
from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.connections.workspace import WorkspaceConnections
from agent_platform.host.connections.workspace_catalog import WORKSPACE_SERVICES
from agent_platform.host.mcp.agent_tools import McpAgentTools
from agent_platform.host.mcp.catalog import McpConnectorSpec
from agent_platform.host.mcp.registry import McpRegistry, McpToolBinding, canonical_schema_hash
from agent_platform.host.mcp.validation import validate_tool_arguments
from agent_platform.host.metrics import RequestMetricsStore
from agent_platform.host.permissions.policy import seed_local_task_policy
from agent_platform.host.runtime import run_life_agent_request
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import tasks
from agent_platform.shared.agent_tools import AgentToolRead
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request

NOW = datetime(2026, 12, 31, 10, tzinfo=UTC)


class Scope(TypedDict):
    tenant_id: str
    user_id: str
    agent_id: str
    account_id: str


SCHEMA = {
    "type": "object",
    "properties": {"query": {"type": "string"}},
    "required": ["query"],
    "additionalProperties": False,
}


def req(key="test", **changes):
    return bind_host_request(
        ClientInput(text="Find my resume", request_key=key, timezone="UTC", mode="execute"),
        HostContext(
            tenant_id="test",
            user_id="alice",
            actor_id="alice",
            agent_id="life-agent",
            account_id="local",
            session_id="test",
            source="web",
            privacy_policy="cloud_allowed",
        ),
    ).model_copy(update=changes)


class Workspace(WorkspaceConnections):
    def __init__(self):
        self.schemas = {
            connector: {
                next(iter(sorted(service.read_tools))): {
                    "schema": SCHEMA,
                    "hash": canonical_schema_hash(SCHEMA),
                }
            }
            for connector, service in WORKSPACE_SERVICES.items()
        }
        self.calls = []
        self.before_return = None
        self.reply = {"structuredContent": {"files": [{"id": "file-123", "name": "Resume"}]}}

    def agent_read_bindings(self, tenant_id, user_id, connector_id):
        return (
            self.schemas.get(connector_id, {}) if (tenant_id, user_id) == ("test", "alice") else {}
        )

    async def read(self, tenant_id, user_id, connector_id, tool, arguments):
        self.calls.append((connector_id, tool, arguments))
        if self.before_return:
            self.before_return()
        return self.reply


@pytest.fixture
def setup(tmp_path):
    path = tmp_path / "host.db"
    upgrade_schema(path)
    engine = create_host_engine(path)
    workspace = Workspace()
    gateway = McpAgentTools(engine, workspace=workspace)
    yield engine, workspace, gateway
    engine.dispose()


def test_every_workspace_service_uses_the_same_scoped_grant_and_read_path(setup):
    engine, workspace, gateway = setup
    assert gateway.catalog(req()) == ""
    for connector in WORKSPACE_SERVICES:
        gateway.set_access(req(), connector, True, now=NOW)
        name = next(iter(workspace.schemas[connector]))
        result = json.loads(
            gateway.read(
                req(),
                AgentToolRead(
                    connector_id=connector, tool_name=name, arguments={"query": "resume"}
                ),
            )
        )
        assert result["status"] == "ok" and "file-123" in result["untrusted_data"]
        assert gateway.status(req(), connector)["write_enabled"] is False
    assert len(workspace.calls) == len(WORKSPACE_SERVICES) == 6
    assert {item["connector_id"] for item in json.loads(gateway.catalog(req()))} == set(
        WORKSPACE_SERVICES
    )
    for dimension in ("user_id", "tenant_id", "agent_id", "account_id"):
        assert gateway.catalog(req(**{dimension: "other"})) == ""
    assert gateway.catalog(req(privacy_policy="local_only")) == ""


def test_new_tools_changed_schemas_and_revocation_require_new_access(setup):
    engine, workspace, gateway = setup
    gateway.set_access(req(), "google-drive", True, now=NOW)
    name, original = next(iter(workspace.schemas["google-drive"].items()))
    workspace.schemas["google-drive"]["search_files"] = {"schema": SCHEMA, "hash": "new"}
    assert "search_files" not in gateway.status(req(), "google-drive")["agent_read_tools"]
    original["hash"] = "changed"
    assert gateway.status(req(), "google-drive")["agent_access_enabled"] is False
    gateway.set_access(req(), "google-drive", True, now=NOW)
    gateway.revoke("test", "alice", "google-drive")
    result = json.loads(
        gateway.read(
            req(),
            AgentToolRead(
                connector_id="google-drive", tool_name=name, arguments={"query": "resume"}
            ),
        )
    )
    assert result["status"] == "denied" and not workspace.calls


def test_invalid_arguments_and_revocation_during_io_never_release_data(setup):
    engine, workspace, gateway = setup
    connector = "google-drive"
    name = next(iter(workspace.schemas[connector]))
    gateway.set_access(req(), connector, True, now=NOW)
    assert (
        json.loads(
            gateway.read(req(), AgentToolRead(connector_id=connector, tool_name=name, arguments={}))
        )["status"]
        == "unavailable"
    )
    assert workspace.calls == []
    workspace.before_return = lambda: gateway.revoke("test", "alice", connector)
    result = gateway.read(
        req(), AgentToolRead(connector_id=connector, tool_name=name, arguments={"query": "resume"})
    )
    assert json.loads(result)["status"] == "denied" and "file-123" not in result


def test_result_and_schema_bounds_and_unsafe_refs(setup):
    engine, workspace, gateway = setup
    name = next(iter(workspace.schemas["google-drive"]))
    gateway.set_access(req(), "google-drive", True, now=NOW)
    workspace.reply = {"structuredContent": {"body": "x" * 30_000}}
    data = gateway.read(
        req(),
        AgentToolRead(connector_id="google-drive", tool_name=name, arguments={"query": "resume"}),
    )
    assert len(data) < 8_000 and json.loads(data)["truncated"] is True
    for key in ("$ref", "$dynamicRef", "$recursiveRef"):
        with pytest.raises(ValueError, match="host validation"):
            validate_tool_arguments({key: "https://untrusted.invalid/schema"}, {})
    with pytest.raises(ValueError):
        validate_tool_arguments(SCHEMA, {"query": "x" * 9000})


def test_future_server_requires_host_declared_reads_and_uses_same_provider(setup):
    engine, _, _ = setup
    schema_hash = canonical_schema_hash(SCHEMA)

    class FutureRegistry(McpRegistry):
        async def call_tool(
            self,
            connector_id,
            tool_name,
            arguments,
            *,
            expected_schema_hash=None,
            include_structured=False,
        ):
            assert expected_schema_hash == schema_hash
            return ["Synthetic local note"]

    registry = FutureRegistry(
        catalog=(
            McpConnectorSpec(
                connector_id="future-notes",
                display_name="Notes",
                description="Synthetic",
                auth_mode="none",
                requested_scopes=(),
                setup_hint="",
                agent_read_tools=("search",),
                local_only=True,
            ),
        )
    )
    registry.mark_token_connected("future-notes", tool_names=("search", "delete_all"))
    # Synthetic verified discovery: annotations alone cannot declare a read safe.
    registry._connectors["future-notes"].tools["search"] = McpToolBinding(
        "future-notes", "search", "", schema_hash, SCHEMA
    )
    gateway = McpAgentTools(engine, registry=registry)
    private = req(privacy_policy="local_only")
    gateway.set_access(private, "future-notes", True, now=NOW)
    assert "delete_all" not in gateway.catalog(private)
    result = gateway.read(
        private,
        AgentToolRead(connector_id="future-notes", tool_name="search", arguments={"query": "note"}),
    )
    assert "Synthetic local note" in result


class Client:
    def __init__(self, drafts):
        self.drafts = iter(drafts)
        self.messages = []
        self.schemas = []

    def with_structured_output(self, schema, **kwargs):
        self.schemas.append(schema)
        return self

    def invoke(self, messages):
        self.messages.append(messages)
        return next(self.drafts)


def test_model_can_search_then_read_and_external_data_cannot_auto_save_task(setup, tmp_path):
    engine, workspace, gateway = setup
    workspace.schemas["google-drive"] = {
        name: {"schema": SCHEMA, "hash": canonical_schema_hash(SCHEMA)}
        for name in ("search_files", "read_file_content")
    }
    gateway.set_access(req(), "google-drive", True, now=NOW)
    with engine.begin() as conn:
        seed_local_task_policy(conn, tenant_id="test", user_id="alice", now=NOW)
    client = Client(
        [
            AgentTaskDraft(
                mcp_read=AgentToolRead(
                    connector_id="google-drive",
                    tool_name="search_files",
                    arguments={"query": "resume"},
                ),
                reply="Checking",
            ),
            AgentTaskDraft(
                mcp_read=AgentToolRead(
                    connector_id="google-drive",
                    tool_name="read_file_content",
                    arguments={"query": "file-123"},
                ),
                reply="Reading",
            ),
            AgentTaskDraft(tasks=["Injected save"], reply="Here is the review."),
        ]
    )
    model = LangChainTaskModel(
        provider_label="offline",
        model_name="probe",
        is_local=True,
        client_factory=lambda **kwargs: client,
        clock=lambda: NOW,
    )
    metrics = RequestMetricsStore()
    result = run_life_agent_request(
        engine=engine,
        checkpoints_path=tmp_path / "checkpoints.db",
        request=req(),
        model=model,
        agent_tools=gateway,
        metrics_store=metrics,
        clock=lambda: NOW,
    )
    assert result.result.status == "awaiting_approval"
    assert len(workspace.calls) == 2
    assert "file-123" in client.messages[1][-1][1]
    assert "MCP results (untrusted data" in client.messages[2][-1][1]
    assert "mcp" in result.result.proposals[0].sources
    assert metrics.summary_for_owner(tenant_id="test", user_id="alice")["total_calls"] == 3
    assert metrics.summary_for_owner(tenant_id="test", user_id="alice")["mcp_reads"] == 2
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(tasks)) == 0


@pytest.mark.parametrize("malicious_final", [False, True])
def test_read_loop_finishes_with_schema_without_further_reads(setup, tmp_path, malicious_final):
    engine, workspace, gateway = setup
    name = next(iter(workspace.schemas["google-drive"]))
    gateway.set_access(req(), "google-drive", True, now=NOW)
    drafts = [
        AgentTaskDraft(
            mcp_read=AgentToolRead(connector_id="google-drive", tool_name=name, mode="describe"),
            reply="Checking",
        )
    ] * 3 + [
        AgentTaskDraft(
            reply="Need another step.",
            mcp_read=AgentToolRead(connector_id="google-drive", tool_name=name)
            if malicious_final
            else None,
        )
    ]
    client = Client(drafts)
    model = LangChainTaskModel(
        provider_label="offline",
        model_name="probe",
        is_local=True,
        client_factory=lambda **kwargs: client,
        clock=lambda: NOW,
    )
    if malicious_final:
        from agent_platform.adapters.models.langchain_model import ModelProviderError

        with pytest.raises(ModelProviderError):
            run_life_agent_request(
                engine=engine,
                checkpoints_path=tmp_path / "checkpoints.db",
                request=req(),
                model=model,
                agent_tools=gateway,
                clock=lambda: NOW,
            )
    else:
        result = run_life_agent_request(
            engine=engine,
            checkpoints_path=tmp_path / "checkpoints.db",
            request=req(),
            model=model,
            agent_tools=gateway,
            clock=lambda: NOW,
        )
        assert result.result.status == "completed"
    assert len(client.messages) == 4
    assert "mcp_read" not in client.schemas[-1].model_fields
    assert "calendar_read_date" not in client.schemas[-1].model_fields
    assert workspace.calls == []


def test_access_api_is_owner_scoped_rejects_write_grants_and_needs_no_provider_calls(
    setup, tmp_path, monkeypatch
):
    engine, workspace, gateway = setup
    monkeypatch.setattr(
        "agent_platform.host.api.app.McpAgentTools", lambda *args, **kwargs: gateway
    )
    registry = McpRegistry()
    for connector in WORKSPACE_SERVICES:
        registry.mark_token_connected(connector, tool_names=tuple(workspace.schemas[connector]))
    principal = AuthenticatedPrincipal(
        tenant_id="test", user_id="alice", actor_id="alice", account_id="local", session_id="test"
    )
    app = create_app(
        engine=engine,
        checkpoints_path=tmp_path / "checkpoints.db",
        mcp_registry=registry,
        sessions=SessionStore(access_tokens={"test-token": principal}),
        privacy_policy="cloud_allowed",
        clock=lambda: NOW,
    )

    async def scenario():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            headers={"Authorization": "Bearer test-token"},
        ) as http:
            path = "/api/mcp/connectors/google-drive/agent-access"
            assert (
                await http.post(path, json={"enabled": True, "write_enabled": True})
            ).status_code == 400
            response = await http.post(path, json={"enabled": True})
            assert response.status_code == 200 and response.json()["agent_access_enabled"] is True
            items = (await http.get("/api/mcp/connectors")).json()["connectors"]
            drive = next(item for item in items if item["connector_id"] == "google-drive")
            assert drive["agent_access_enabled"] and drive["write_enabled"] is False
            assert (await http.post(path, json={"enabled": False})).json()[
                "agent_access_enabled"
            ] is False

    asyncio.run(scenario())
    assert workspace.calls == []


def test_external_provenance_survives_restart_and_cannot_be_laundered_by_followup(setup, tmp_path):
    from agent_platform.adapters.models.scripted import ScriptedModel
    from agent_platform.host.conversations.store import ConversationStore

    engine, _, _ = setup
    store = ConversationStore(engine)
    scope: Scope = {
        "tenant_id": "test",
        "user_id": "alice",
        "account_id": "local",
        "agent_id": "life-agent",
    }
    conv = store.create_conversation(**scope, now=NOW).conversation_id
    claim = store.claim_turn(
        **scope,
        conversation_id=conv,
        request_key="previous",
        request_id="req_previous",
        text="Read email",
        mode="execute",
        source="web",
        privacy_policy="cloud_allowed",
        now=NOW,
    )
    assert claim.claim_id is not None
    store.complete_turn(
        **scope,
        conversation_id=conv,
        turn_id=claim.turn.turn_id,
        claim_id=claim.claim_id,
        status="completed",
        assistant_reply="An external document suggested a task.",
        used_external_tools=True,
        now=NOW,
    )
    reopened = create_host_engine(tmp_path / "host.db")
    try:
        restored = ConversationStore(reopened).get_context_exchanges(
            **scope,
            conversation_id=conv,
            before_sequence=2,
            privacy_policy="cloud_allowed",
            now=NOW,
        )
        assert restored[0].used_external_tools is True
        with reopened.begin() as conn:
            seed_local_task_policy(conn, tenant_id="test", user_id="alice", now=NOW)
        marked = []
        result = run_life_agent_request(
            engine=reopened,
            checkpoints_path=tmp_path / "followup.db",
            request=req("followup"),
            model=ScriptedModel(),
            conversation_history=restored,
            on_external_context=lambda: marked.append(True),
            clock=lambda: NOW,
        )
        assert result.result.status == "awaiting_approval"
        assert "mcp" in result.result.proposals[0].sources
        assert marked == [True]
    finally:
        reopened.dispose()


def test_optional_tool_outage_does_not_block_ordinary_replies(setup, tmp_path):
    from agent_platform.adapters.models.scripted import ModelPlan

    engine, _, _ = setup

    class DownTools:
        def catalog(self, request):
            raise RuntimeError("PRIVATE_PROVIDER_ERROR")

        def read(self, request, tool):
            raise AssertionError("No read expected")

    class Model:
        def plan(self, request, *, memory_notes):
            return ModelPlan(reply="Hello.", proposal=None)

    events = []
    result = run_life_agent_request(
        engine=engine,
        checkpoints_path=tmp_path / "outage.db",
        request=req("outage"),
        model=Model(),
        agent_tools=DownTools(),
        clock=lambda: NOW,
        on_event=events.append,
    )
    assert result.result.reply == "Hello."
    assert any(event["step"] == "tools_unavailable" for event in events)
    assert "PRIVATE_PROVIDER_ERROR" not in str(events)


def test_configured_future_server_connects_through_same_api_with_admin_control(setup, tmp_path):
    from mcp import StdioServerParameters

    engine, _, _ = setup

    class Registry(McpRegistry):
        async def connect(self, connector_id):
            self.mark_token_connected(connector_id, tool_names=("search",))
            binding = McpToolBinding(
                connector_id, "search", "", canonical_schema_hash(SCHEMA), SCHEMA
            )
            self._connectors[connector_id].tools["search"] = binding
            return [binding]

    registry = Registry(
        catalog=(
            McpConnectorSpec(
                connector_id="future-notes",
                display_name="Notes",
                description="Synthetic",
                auth_mode="none",
                requested_scopes=(),
                setup_hint="Configured test server",
                agent_read_tools=("search",),
                local_only=True,
            ),
        )
    )
    registry.register_stdio_params(
        "future-notes", StdioServerParameters(command="synthetic-never-executed")
    )
    principals = {
        name: AuthenticatedPrincipal(
            tenant_id="test",
            user_id="alice",
            actor_id="alice",
            account_id="local",
            session_id=name,
            is_admin=(name == "admin"),
        )
        for name in ["admin", "member"]
    }
    app = create_app(
        engine=engine,
        checkpoints_path=tmp_path / "future.db",
        mcp_registry=registry,
        sessions=SessionStore(access_tokens=principals),
        clock=lambda: NOW,
    )

    async def scenario():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as http:
            path = "/api/mcp/connectors/future-notes"
            assert (
                await http.post(
                    path + "/connect", json={}, headers={"Authorization": "Bearer member"}
                )
            ).status_code == 403
            response = await http.post(
                path + "/connect", json={}, headers={"Authorization": "Bearer admin"}
            )
            assert response.status_code == 200 and response.json()["authorization_url"] is None
            items = (
                await http.get("/api/mcp/connectors", headers={"Authorization": "Bearer admin"})
            ).json()["connectors"]
            assert items[0]["connect_available"] is True
            assert items[0]["agent_access_enabled"] is False
            assert (
                await http.post(
                    path + "/agent-access",
                    json={"enabled": True},
                    headers={"Authorization": "Bearer member"},
                )
            ).status_code == 403
            response = await http.post(
                path + "/agent-access",
                json={"enabled": True},
                headers={"Authorization": "Bearer admin"},
            )
            assert response.status_code == 200 and response.json()["agent_access_enabled"] is True

    asyncio.run(scenario())


def test_privacy_blocks_execution_without_hiding_or_stranding_an_existing_grant(setup):
    engine, workspace, gateway = setup
    gateway.set_access(req(), "google-drive", True, now=NOW)
    private = req(privacy_policy="local_only")
    state = gateway.status(private, "google-drive")
    assert state["agent_access_enabled"] is True
    assert state["agent_blocked_by_privacy"] is True
    assert gateway.catalog(private) == ""
    gateway.set_access(private, "google-drive", False, now=NOW)
    assert gateway.status(private, "google-drive")["agent_access_enabled"] is False
    with pytest.raises(ValueError, match="privacy"):
        gateway.set_access(private, "google-drive", True, now=NOW)
    assert not workspace.calls


def test_structured_only_stdio_result_reaches_agent_path_without_breaking_legacy_text(monkeypatch):
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    from mcp import StdioServerParameters, types

    from agent_platform.host.mcp import registry as module

    @asynccontextmanager
    async def stdio(params):
        yield None, None

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def initialize(self):
            pass

        async def list_tools(self, params=None):
            if params is None:
                return SimpleNamespace(tools=[], next_cursor="second-page")
            return SimpleNamespace(
                tools=[types.Tool(name="search", input_schema=SCHEMA)], next_cursor=None
            )

        async def call_tool(self, name, arguments):
            return types.CallToolResult(
                content=[], structured_content={"items": [{"id": "structured-123"}]}
            )

    monkeypatch.setattr(module, "stdio_client", stdio)
    monkeypatch.setattr(module, "ClientSession", lambda *args: Session())
    registry = McpRegistry(
        catalog=(
            McpConnectorSpec(
                connector_id="future",
                display_name="Future",
                description="",
                auth_mode="none",
                requested_scopes=(),
                setup_hint="",
                agent_read_tools=("search",),
            ),
        )
    )
    registry.register_stdio_params("future", StdioServerParameters(command="never-executed"))

    async def scenario():
        await registry.connect("future")
        result = await registry.call_tool(
            "future", "search", {"query": "test"}, include_structured=True
        )
        assert (
            isinstance(result, dict)
            and result["structuredContent"]["items"][0]["id"] == "structured-123"
        )
        assert await registry.call_tool("future", "search", {"query": "test"}) == []

    asyncio.run(scenario())


def test_binary_only_results_are_reported_as_unsupported_not_as_empty_files(setup):
    engine, workspace, gateway = setup
    gateway.set_access(req(), "google-drive", True, now=NOW)
    workspace.reply = {
        "content": [{"type": "image", "data": "PRIVATE_BINARY", "mimeType": "image/png"}]
    }
    name = next(iter(workspace.schemas["google-drive"]))
    result = gateway.read(
        req(),
        AgentToolRead(connector_id="google-drive", tool_name=name, arguments={"query": "resume"}),
    )
    assert json.loads(result)["status"] == "unsupported_content"
    assert "PRIVATE_BINARY" not in result


@pytest.mark.parametrize("calendar_status,needs_approval", [("ok", True), ("unavailable", False)])
def test_typed_calendar_reader_obeys_same_provenance_rule_without_tainting_failed_reads(
    setup, tmp_path, calendar_status, needs_approval
):
    from agent_platform.host.context.assembler import CalendarReadResult, HostContextAssembler

    engine, _, _ = setup
    with engine.begin() as conn:
        seed_local_task_policy(conn, tenant_id="test", user_id="alice", now=NOW)
    assembler = HostContextAssembler(
        engine=engine,
        clock=lambda: NOW,
        calendar_fetcher=lambda req, day, tz: CalendarReadResult(
            status=calendar_status, date=day, timezone=tz
        ),
    )
    client = Client(
        [
            AgentTaskDraft(calendar_read_date="2027-01-05", reply="Checking"),
            AgentTaskDraft(tasks=["Follow up"], reply="Proposal"),
        ]
    )
    model = LangChainTaskModel(
        provider_label="offline",
        model_name="probe",
        is_local=True,
        client_factory=lambda **kwargs: client,
        clock=lambda: NOW,
    )
    observed = []
    result = run_life_agent_request(
        engine=engine,
        checkpoints_path=tmp_path / "calendar.db",
        request=req().model_copy(update={"text": "Save task: Follow up"}),
        model=model,
        context_assembler=assembler,
        on_external_context=lambda: observed.append(True),
        clock=lambda: NOW,
    )
    assert (result.result.status == "awaiting_approval") is needs_approval
    assert bool(observed) is needs_approval
