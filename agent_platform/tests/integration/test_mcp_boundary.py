"""Integration tests for Step 4/G6 MCP connector registry over real MCP 2.x stdio."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest
from mcp import StdioServerParameters

from agent_platform.host.mcp.catalog import McpConnectorSpec
from agent_platform.host.mcp.registry import (
    McpDisconnectedError,
    McpRegistry,
    McpSchemaChangedError,
)

_SYNTHETIC_CALENDAR_SERVER = """
from mcp.server.mcpserver import MCPServer

server = MCPServer("synthetic-google-calendar")

@server.tool()
def list_events(local_date: str) -> str:
    \"\"\"Return synthetic events for the given date.\"\"\"
    return f"{local_date}: 18:00-19:00 Workout (fixed)"

server.run(transport="stdio")
"""


def test_mcp_catalog_starts_disconnected_and_connects_over_real_stdio(tmp_path: Path) -> None:
    """Real MCP 2.x stdio server connects, pins schema hash, invalidates on drift & revoke."""
    server_script = tmp_path / "cal_server.py"
    server_script.write_text(_SYNTHETIC_CALENDAR_SERVER, encoding="utf-8")

    spec = McpConnectorSpec(
        connector_id="google-calendar",
        display_name="Google Calendar",
        description="Synthetic test calendar MCP server.",
        auth_mode="oauth_desktop",
        requested_scopes=("calendar.readonly",),
        setup_hint="Synthetic test only.",
    )
    registry = McpRegistry(catalog=(spec,))

    # Starts available (disconnected) with zero tools and zero permissions granted.
    initial = registry.list_catalog()
    assert initial[0]["status"] == "available"
    assert initial[0]["tool_count"] == 0
    assert initial[0]["permissions_granted"] == 0

    registry.register_stdio_params(
        "google-calendar",
        StdioServerParameters(command=sys.executable, args=[str(server_script)]),
    )

    async def _exercise() -> None:
        from agent_platform.tests.async_support import require_worker_wakeups

        require_worker_wakeups()
        bindings = await registry.connect("google-calendar")
        assert len(bindings) == 1
        b = bindings[0]
        assert b.tool_name == "list_events"

        # Real stdio MCP call succeeds when schema hash matches.
        out = await registry.call_tool(
            "google-calendar",
            "list_events",
            {"local_date": "2026-12-26"},
        )
        assert any("Workout (fixed)" in chunk for chunk in out)

        # Simulated schema drift invalidates all bindings and blocks execution.
        with pytest.raises(McpSchemaChangedError):
            await registry.call_tool(
                "google-calendar",
                "list_events",
                {"local_date": "2026-12-26"},
                expected_schema_hash="stale-hash-mismatch",
            )
        assert registry.list_catalog()[0]["status"] == "invalidated"
        assert registry.list_catalog()[0]["tool_count"] == 0

        # Reconnect, then disconnect/revoke -> immediate block.
        await registry.connect("google-calendar")
        assert registry.disconnect("google-calendar") is True
        with pytest.raises(McpDisconnectedError):
            await registry.call_tool(
                "google-calendar",
                "list_events",
                {"local_date": "2026-12-26"},
            )

    asyncio.run(_exercise())
