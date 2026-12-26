"""One remote MCP transport for all configured Workspace services."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx2
from jsonschema import Draft202012Validator
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client

from agent_platform.host.connections.workspace_catalog import WORKSPACE_SERVICES
from agent_platform.host.mcp.registry import canonical_schema_hash


class WorkspaceMcpError(RuntimeError):
    """Safe failure at the remote Workspace boundary."""


class WorkspaceMcpClient:
    """Request-scoped sessions and credentials; no shared user authentication state."""

    async def request(
        self,
        connector_id: str,
        token: str,
        *,
        tool: str | None = None,
        arguments: dict[str, Any] | None = None,
        expected_hash: str | None = None,
    ) -> Any:
        spec = WORKSPACE_SERVICES[connector_id]
        try:
            async with (
                asyncio.timeout(30),
                httpx2.AsyncClient(
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=20,
                    follow_redirects=False,
                ) as http,
                streamable_http_client(spec.endpoint, http_client=http) as (read, write),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                tools = []
                cursor = None
                for _ in range(10):
                    page = await session.list_tools(
                        params=types.PaginatedRequestParams(cursor=cursor)
                    )
                    tools.extend(page.tools)
                    cursor = page.next_cursor
                    if not cursor:
                        break
                else:
                    raise WorkspaceMcpError("Tool discovery exceeded its page limit.")
                if tool is None:
                    return {
                        t.name: {
                            "schema": t.input_schema,
                            "hash": canonical_schema_hash(t.input_schema),
                        }
                        for t in tools
                        if t.name in spec.read_tools
                    }
                if tool not in spec.read_tools:
                    raise WorkspaceMcpError("This action is not enabled by the host.")
                live = next((t for t in tools if t.name == tool), None)
                if live is None or canonical_schema_hash(live.input_schema) != expected_hash:
                    raise WorkspaceMcpError("Tool definition changed. Reconnect this service.")
                # Remote schemas are untrusted; refuse network/file references.
                if '"$ref"' in json.dumps(live.input_schema):
                    raise WorkspaceMcpError("Tool schema uses unsupported references.")
                Draft202012Validator(live.input_schema).validate(arguments or {})
                result = await session.call_tool(tool, arguments or {})
                if result.is_error:
                    raise WorkspaceMcpError(
                        "Google could not complete this read. Approval or setup may be required."
                    )
                return result.model_dump(mode="json", by_alias=True)
        except WorkspaceMcpError:
            raise
        except Exception:
            raise WorkspaceMcpError(
                "Google Workspace MCP is unavailable. "
                "Check enabled services, permissions and account policies."
            ) from None
