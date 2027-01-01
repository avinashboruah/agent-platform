"""Host-owned MCP connector catalog (available tools start disconnected with zero permissions)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from agent_platform.host.connections.workspace_catalog import WORKSPACE_SERVICES

ConnectorStatus = Literal["available", "connected", "disconnected", "invalidated"]


@dataclass(frozen=True, slots=True)
class McpConnectorSpec:
    """Catalog metadata for an optional MCP server users can connect on demand."""

    connector_id: str
    display_name: str
    description: str
    auth_mode: Literal["none", "oauth_desktop", "oauth_web", "api_key_keyring"]
    requested_scopes: tuple[str, ...]
    setup_hint: str
    agent_read_tools: tuple[str, ...] = ()
    local_only: bool = False


BUILTIN_CONNECTOR_CATALOG: tuple[McpConnectorSpec, ...] = (
    *(
        McpConnectorSpec(
            connector_id=spec.connector_id,
            display_name=spec.name,
            description=f"Read {spec.name} through Google Workspace MCP",
            auth_mode="oauth_web",
            requested_scopes=spec.scopes,
            setup_hint="Enable this service in Google Cloud and connect your Google account.",
        )
        for spec in WORKSPACE_SERVICES.values()
    ),
    McpConnectorSpec(
        connector_id="local-notes",
        display_name="Local Notes",
        description="Read and draft Markdown notes",
        auth_mode="none",
        requested_scopes=("notes.read", "notes.write"),
        setup_hint="Point to a single empty/notes folder such as .local/notes/.",
    ),
)


def get_connector_spec(connector_id: str) -> McpConnectorSpec | None:
    for spec in BUILTIN_CONNECTOR_CATALOG:
        if spec.connector_id == connector_id:
            return spec
    return None
