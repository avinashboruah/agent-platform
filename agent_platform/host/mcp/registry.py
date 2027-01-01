"""Host-managed MCP connector registry with schema-hash pinning and instant invalidation."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client

from agent_platform.host.mcp.catalog import (
    BUILTIN_CONNECTOR_CATALOG,
    ConnectorStatus,
    McpConnectorSpec,
)
from agent_platform.host.mcp.validation import validate_tool_arguments


class McpError(RuntimeError):
    """Base error for MCP connector boundary failures."""


class McpDisconnectedError(McpError):
    """Raised when a tool call targets a disconnected or revoked connector."""


class McpSchemaChangedError(McpError):
    """Raised when an MCP server alters a tool schema after approval/binding."""


class McpArgumentsError(McpError):
    """Arguments failed local validation before dispatch."""


def canonical_schema_hash(input_schema: dict[str, Any] | None) -> str:
    """Compute a deterministic SHA-256 hash of a tool's input JSON schema."""
    payload = json.dumps(input_schema or {}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


async def _list_tools(session: ClientSession) -> list[Any]:
    tools: list[Any] = []
    cursor = None
    for _ in range(10):
        page = (
            await session.list_tools(params=types.PaginatedRequestParams(cursor=cursor))
            if cursor
            else await session.list_tools()
        )
        tools.extend(page.tools)
        if len(tools) > 512:
            raise McpError("MCP tool discovery exceeded the host limit.")
        cursor = getattr(page, "next_cursor", None)
        if not cursor:
            return tools
    raise McpError("MCP tool discovery exceeded the page limit.")


@dataclass(frozen=True, slots=True)
class McpToolBinding:
    """Discovered tool pinned to its schema hash at connection time (grants zero permissions)."""

    connector_id: str
    tool_name: str
    description: str
    schema_hash: str
    input_schema: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ConnectorState:
    spec: McpConnectorSpec
    status: ConnectorStatus = "available"
    tools: dict[str, McpToolBinding] = field(default_factory=dict)
    last_error: str | None = None


class McpRegistry:
    """On-demand MCP connector catalog and binding validator.

    All connectors start `available` (disconnected, zero tools bound, zero permissions granted).
    """

    def __init__(self, catalog: tuple[McpConnectorSpec, ...] = BUILTIN_CONNECTOR_CATALOG) -> None:
        self._connectors: dict[str, ConnectorState] = {
            spec.connector_id: ConnectorState(spec=spec) for spec in catalog
        }
        self._params: dict[str, StdioServerParameters] = {}

    def list_catalog(self) -> list[dict[str, Any]]:
        """Return safe catalog metadata and live connection state for the UI."""
        items: list[dict[str, Any]] = []
        for state in self._connectors.values():
            items.append(
                {
                    "connector_id": state.spec.connector_id,
                    "display_name": state.spec.display_name,
                    "description": state.spec.description,
                    "auth_mode": state.spec.auth_mode,
                    "requested_scopes": list(state.spec.requested_scopes),
                    "setup_hint": state.spec.setup_hint,
                    "status": state.status,
                    "tool_count": len(state.tools),
                    "tools": sorted(state.tools.keys()),
                    "permissions_granted": 0,
                    "last_error": state.last_error,
                    "connect_available": state.spec.connector_id in self._params,
                }
            )
        return items

    def register_stdio_params(self, connector_id: str, params: StdioServerParameters) -> None:
        """Register how to spawn a connector when the user explicitly connects it."""
        if connector_id not in self._connectors:
            raise McpError(f"Unknown MCP connector: {connector_id}")
        self._params[connector_id] = params

    def mark_token_connected(self, connector_id: str, *, tool_names: tuple[str, ...]) -> None:
        """Mark a pre-authorized connector as connected using host-verified token presence."""
        state = self._connectors.get(connector_id)
        if state is None:
            return
        state.tools = {
            name: McpToolBinding(
                connector_id=connector_id,
                tool_name=name,
                description="",
                schema_hash="",
            )
            for name in tool_names
        }
        state.status = "connected"
        state.last_error = None

    async def connect(self, connector_id: str) -> list[McpToolBinding]:
        """Connect over real MCP stdio, discover tools, and pin each tool's schema hash."""
        state = self._connectors.get(connector_id)
        if state is None:
            raise McpError(f"Unknown MCP connector: {connector_id}")
        params = self._params.get(connector_id)
        if params is None:
            state.status = "disconnected"
            state.last_error = "connector_not_configured"
            raise McpDisconnectedError(f"Connector '{connector_id}' is not configured yet.")

        try:
            async with (
                stdio_client(params) as (read, write),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                listed = await _list_tools(session)
        except Exception:
            state.tools.clear()
            state.status = "disconnected"
            state.last_error = "connection_failed"
            raise McpDisconnectedError(f"Could not connect to '{connector_id}'.") from None

        bindings: dict[str, McpToolBinding] = {}
        for tool in listed:
            schema = getattr(tool, "input_schema", None) or getattr(tool, "inputSchema", None)
            bindings[tool.name] = McpToolBinding(
                connector_id=connector_id,
                tool_name=tool.name,
                description=(tool.description or "")[:240],
                schema_hash=canonical_schema_hash(schema if isinstance(schema, dict) else {}),
                input_schema=schema if isinstance(schema, dict) else {},
            )

        state.tools = bindings
        state.status = "connected"
        state.last_error = None
        return list(bindings.values())

    def get_binding(self, connector_id: str, tool_name: str) -> McpToolBinding | None:
        state = self._connectors.get(connector_id)
        if state is None or state.status != "connected":
            return None
        return state.tools.get(tool_name)

    def agent_read_bindings(self, connector_id: str) -> dict[str, McpToolBinding]:
        """Only host-declared reads qualify; remote annotations never grant access."""
        state = self._connectors.get(connector_id)
        if state is None or state.status != "connected":
            return {}
        return {
            name: binding
            for name, binding in state.tools.items()
            if name in state.spec.agent_read_tools and binding.schema_hash
        }

    def is_local_only(self, connector_id: str) -> bool:
        state = self._connectors.get(connector_id)
        return bool(state and state.spec.local_only)

    def invalidate(self, connector_id: str, *, reason: str = "schema_changed") -> None:
        """Invalidate all pinned bindings for a connector immediately."""
        state = self._connectors.get(connector_id)
        if state is None:
            return
        state.tools.clear()
        state.status = "invalidated"
        state.last_error = reason

    def disconnect(self, connector_id: str) -> bool:
        """Disconnect and drop all bindings for a connector."""
        state = self._connectors.get(connector_id)
        if state is None:
            return False
        state.tools.clear()
        state.status = "disconnected"
        state.last_error = None
        return True

    async def call_tool(
        self,
        connector_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        expected_schema_hash: str | None = None,
        include_structured: bool = False,
    ) -> list[str] | dict[str, Any]:
        """Revalidate connector status and live schema hash before invoking an MCP tool."""
        state = self._connectors.get(connector_id)
        if state is None or state.status != "connected":
            raise McpDisconnectedError(f"Connector '{connector_id}' is not connected.")
        binding = state.tools.get(tool_name)
        if binding is None:
            raise McpDisconnectedError(f"Tool '{tool_name}' is not bound on '{connector_id}'.")

        pinned_hash = expected_schema_hash or binding.schema_hash
        params = self._params.get(connector_id)
        if params is None:
            self.disconnect(connector_id)
            raise McpDisconnectedError(f"Connector '{connector_id}' lost its configuration.")

        schema_error: McpSchemaChangedError | None = None
        result: Any = None
        try:
            async with (
                stdio_client(params) as (read, write),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                listed = await _list_tools(session)
                live_tool = next((t for t in listed if t.name == tool_name), None)
                if live_tool is None:
                    self.invalidate(connector_id, reason="tool_removed")
                    schema_error = McpSchemaChangedError(
                        f"Tool '{tool_name}' disappeared from '{connector_id}'; bindings cleared."
                    )
                else:
                    live_schema = getattr(live_tool, "input_schema", None) or getattr(
                        live_tool, "inputSchema", None
                    )
                    live_hash = canonical_schema_hash(
                        live_schema if isinstance(live_schema, dict) else {}
                    )
                    if live_hash != pinned_hash:
                        self.invalidate(connector_id, reason="schema_changed")
                        schema_error = McpSchemaChangedError(
                            f"Schema changed for '{tool_name}' on '{connector_id}'; "
                            "bindings cleared."
                        )
                    else:
                        try:
                            validate_tool_arguments(live_schema or {}, arguments)
                        except ValueError:
                            raise McpArgumentsError(
                                "MCP arguments failed host validation."
                            ) from None
                        result = await session.call_tool(tool_name, arguments)
        except McpSchemaChangedError, McpDisconnectedError, McpArgumentsError:
            raise
        except Exception:
            self.disconnect(connector_id)
            raise McpDisconnectedError(
                f"Disconnected while calling '{tool_name}' on '{connector_id}'."
            ) from None

        if schema_error is not None:
            raise schema_error

        texts: list[str] = []
        for item in getattr(result, "content", []) or []:
            text = getattr(item, "text", None)
            if isinstance(text, str):
                texts.append(text)
        if getattr(result, "isError", False) or getattr(result, "is_error", False):
            raise McpError(f"MCP tool '{tool_name}' on '{connector_id}' reported an error.")
        if include_structured:
            return {
                "structuredContent": getattr(result, "structured_content", None),
                "content": [{"type": "text", "text": text} for text in texts],
                "unsupported_content": any(
                    getattr(item, "type", "text") != "text"
                    for item in getattr(result, "content", [])
                ),
            }
        return texts
