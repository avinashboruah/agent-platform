"""One scoped agent read path for Workspace and explicitly configured future MCP servers."""

import asyncio
import hashlib
import json
from datetime import datetime
from typing import Any

from sqlalchemy import Engine, update

from agent_platform.host.connections.workspace import WorkspaceConnections
from agent_platform.host.connections.workspace_catalog import WORKSPACE_SERVICES
from agent_platform.host.mcp.registry import McpRegistry
from agent_platform.host.mcp.validation import validate_tool_arguments
from agent_platform.host.permissions.policy import evaluate_policy, set_permission
from agent_platform.host.storage.schema import permissions
from agent_platform.shared.agent_tools import AgentToolRead
from agent_platform.shared.contracts import HostRequest

MAX_TOOL_RESULT_CHARS = 2_500
MAX_TOOL_CATALOG_CHARS = 6_000


def _permission_prefix(connector_id: str) -> str:
    return "mcp.read." + hashlib.sha256(connector_id.encode()).hexdigest()[:16] + "."


def permission_key(connector_id: str, tool: str, schema_hash: str) -> str:
    return (
        _permission_prefix(connector_id)
        + hashlib.sha256((tool + "\n" + schema_hash).encode()).hexdigest()[:32]
    )


class McpAgentTools:
    def __init__(
        self,
        engine: Engine,
        *,
        workspace: WorkspaceConnections | None = None,
        registry: McpRegistry | None = None,
    ):
        self.engine, self.workspace = engine, workspace
        self.registry = registry or McpRegistry()

    def bindings(self, tenant: str, user: str, connector: str) -> dict[str, Any]:
        if connector in WORKSPACE_SERVICES:
            return (
                self.workspace.agent_read_bindings(tenant, user, connector)
                if self.workspace
                else {}
            )
        return {
            name: {"hash": value.schema_hash, "schema": value.input_schema}
            for name, value in self.registry.agent_read_bindings(connector).items()
        }

    def allowed(
        self, request: HostRequest, connector: str, name: str, binding: dict[str, Any]
    ) -> bool:
        if request.privacy_policy != "cloud_allowed" and (
            connector in WORKSPACE_SERVICES or not self.registry.is_local_only(connector)
        ):
            return False
        return self.granted(request, connector, name, binding)

    def granted(
        self, request: HostRequest, connector: str, name: str, binding: dict[str, Any]
    ) -> bool:
        with self.engine.connect() as conn:
            return (
                evaluate_policy(
                    conn,
                    tenant_id=request.tenant_id,
                    user_id=request.user_id,
                    agent_id=request.agent_id,
                    account_id=request.account_id,
                    tool_name=permission_key(connector, name, binding["hash"]),
                )
                == "allow_auto"
            )

    def set_access(
        self, request: HostRequest, connector: str, enabled: bool, *, now: datetime
    ) -> None:
        bindings = self.bindings(request.tenant_id, request.user_id, connector) if enabled else {}
        if enabled and not bindings:
            raise ValueError("No verified host-declared read tools are available.")
        if (
            enabled
            and request.privacy_policy != "cloud_allowed"
            and (connector in WORKSPACE_SERVICES or not self.registry.is_local_only(connector))
        ):
            raise ValueError("Current privacy mode blocks this remote tool.")
        with self.engine.begin() as conn:
            conn.execute(
                update(permissions)
                .where(
                    permissions.c.tenant_id == request.tenant_id,
                    permissions.c.user_id == request.user_id,
                    permissions.c.agent_id == request.agent_id,
                    permissions.c.account_id == request.account_id,
                    permissions.c.tool_name.like(_permission_prefix(connector) + "%"),
                )
                .values(effect="deny", updated_at=now.isoformat())
            )
            if enabled:
                for name, binding in bindings.items():
                    set_permission(
                        conn,
                        tenant_id=request.tenant_id,
                        user_id=request.user_id,
                        agent_id=request.agent_id,
                        account_id=request.account_id,
                        tool_name=permission_key(connector, name, binding["hash"]),
                        effect="allow_auto",
                        now=now,
                    )

    def revoke(
        self,
        tenant: str,
        user: str,
        connector: str,
        *,
        agent: str | None = None,
        account: str | None = None,
    ) -> None:
        filters = [
            permissions.c.tenant_id == tenant,
            permissions.c.user_id == user,
            permissions.c.tool_name.like(_permission_prefix(connector) + "%"),
        ]
        if agent is not None:
            filters.append(permissions.c.agent_id == agent)
        if account is not None:
            filters.append(permissions.c.account_id == account)
        with self.engine.begin() as conn:
            conn.execute(update(permissions).where(*filters).values(effect="deny"))

    def status(self, request: HostRequest, connector: str) -> dict[str, Any]:
        bindings = self.bindings(request.tenant_id, request.user_id, connector)
        granted = [
            name
            for name, binding in bindings.items()
            if self.granted(request, connector, name, binding)
        ]
        return {
            "agent_access_enabled": bool(granted),
            "agent_read_tools": sorted(granted),
            "agent_available_read_tools": len(bindings),
            "agent_blocked_by_privacy": request.privacy_policy != "cloud_allowed"
            and (connector in WORKSPACE_SERVICES or not self.registry.is_local_only(connector)),
            "write_enabled": False,
        }

    def catalog(self, request: HostRequest) -> str:
        entries = []
        size = 2
        for connector in [item["connector_id"] for item in self.registry.list_catalog()]:
            bindings = self.bindings(request.tenant_id, request.user_id, connector)
            for name, binding in sorted(bindings.items()):
                if self.allowed(request, connector, name, binding):
                    entry = {"connector_id": connector, "tool_name": name}
                    encoded = json.dumps(entry)
                    if size + len(encoded) + 1 > MAX_TOOL_CATALOG_CHARS:
                        raise ValueError("Agent tool catalog exceeds the host size limit.")
                    entries.append(entry)
                    size += len(encoded) + 1
        # Include small schemas when they fit; names remain visible for every allowed tool.
        for entry in entries:
            binding = self.bindings(request.tenant_id, request.user_id, entry["connector_id"])[
                entry["tool_name"]
            ]
            schema = binding["schema"]
            encoded = json.dumps(schema)
            if len(encoded) <= 2_000 and size + len(encoded) + 20 <= MAX_TOOL_CATALOG_CHARS:
                entry["input_schema"] = schema
                size += len(encoded) + 20
        return json.dumps(entries, separators=(",", ":")) if entries else ""

    def read(self, request: HostRequest, tool: AgentToolRead) -> str:
        status = "unavailable"
        try:
            bindings = self.bindings(request.tenant_id, request.user_id, tool.connector_id)
            binding = bindings.get(tool.tool_name)
            if binding is None or not self.allowed(
                request, tool.connector_id, tool.tool_name, binding
            ):
                status = "denied"
                return json.dumps(
                    {"status": status, "message": "Tool access is unavailable or revoked."}
                )
            schema = binding["schema"]
            if tool.mode == "describe":
                # Validate the schema without requiring complete invocation arguments yet.
                encoded = json.dumps(schema, allow_nan=False)
                if len(encoded) > 6_000 or any(
                    f'"{key}"' in encoded for key in ("$ref", "$dynamicRef", "$recursiveRef")
                ):
                    raise ValueError
                status = "described"
                return json.dumps({"status": status, "input_schema": schema})
            validate_tool_arguments(schema, tool.arguments)

            async def call():
                async with asyncio.timeout(12):
                    if tool.connector_id in WORKSPACE_SERVICES:
                        if self.workspace is None:
                            raise ValueError
                        return await self.workspace.read(
                            request.tenant_id,
                            request.user_id,
                            tool.connector_id,
                            tool.tool_name,
                            tool.arguments,
                        )
                    return await self.registry.call_tool(
                        tool.connector_id,
                        tool.tool_name,
                        tool.arguments,
                        expected_schema_hash=binding["hash"],
                        include_structured=True,
                    )

            result = asyncio.run(call())
            # Recheck revocation/schema after IO before exposing returned data to a model.
            current = self.bindings(request.tenant_id, request.user_id, tool.connector_id).get(
                tool.tool_name
            )
            if (
                current is None
                or current["hash"] != binding["hash"]
                or not self.allowed(request, tool.connector_id, tool.tool_name, current)
            ):
                status = "denied"
                return json.dumps(
                    {"status": status, "message": "Tool access changed during the read."}
                )
            if isinstance(result, dict):
                value = result.get("structuredContent")
                if value is None:
                    value = [
                        item.get("text", "")
                        for item in result.get("content", [])
                        if isinstance(item, dict) and item.get("type") == "text"
                    ]
                    if not value and (result.get("content") or result.get("unsupported_content")):
                        return json.dumps(
                            {
                                "status": "unsupported_content",
                                "message": "Tool returned no readable text or structured data.",
                            }
                        )
            else:
                value = result
            encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
            status = "ok"
            return json.dumps(
                {
                    "status": status,
                    "untrusted_data": encoded[:MAX_TOOL_RESULT_CHARS],
                    "truncated": len(encoded) > MAX_TOOL_RESULT_CHARS,
                },
                ensure_ascii=False,
            )
        except Exception:
            status = "unavailable"
            return json.dumps(
                {"status": status, "message": "Tool read failed host validation or is unavailable."}
            )
