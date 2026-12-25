"""Host-owned MCP connector catalog (available tools start disconnected with zero permissions)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ConnectorStatus = Literal["available", "connected", "disconnected", "invalidated"]


@dataclass(frozen=True, slots=True)
class McpConnectorSpec:
    """Catalog metadata for an optional MCP server users can connect on demand."""

    connector_id: str
    display_name: str
    description: str
    auth_mode: Literal["none", "oauth_desktop", "api_key_keyring"]
    requested_scopes: tuple[str, ...]
    setup_hint: str


BUILTIN_CONNECTOR_CATALOG: tuple[McpConnectorSpec, ...] = (
    McpConnectorSpec(
        connector_id="google-calendar",
        display_name="Google Calendar",
        description="Read free/busy slots and create or move calendar events after approval.",
        auth_mode="oauth_desktop",
        requested_scopes=("calendar.readonly", "calendar.events"),
        setup_hint=(
            "Create a Google Cloud Desktop OAuth client with Calendar API enabled, "
            "save credentials.json outside git (e.g. .local/google_credentials.json), "
            "and store the refresh token in your OS keyring."
        ),
    ),
    McpConnectorSpec(
        connector_id="local-notes",
        display_name="Local Notes (Folder)",
        description="Read and draft Markdown notes inside one authorized local folder.",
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
