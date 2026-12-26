"""Trusted Google Workspace service configuration; no URLs come from clients."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class WorkspaceService:
    connector_id: str
    name: str
    host: str
    scopes: tuple[str, ...]
    read_tools: frozenset[str]

    @property
    def endpoint(self) -> str:
        # Initial read-only rollout: Google's limited self-mode toolset.
        return f"https://{self.host}/mcp/v1self"


def _service(connector_id: str, name: str, host: str, scope: str, *tools: str) -> WorkspaceService:
    return WorkspaceService(
        connector_id, name, host, (f"https://www.googleapis.com/auth/{scope}",), frozenset(tools)
    )


WORKSPACE_SERVICES = {
    s.connector_id: s
    for s in (
        _service(
            "google-calendar",
            "Google Calendar",
            "calendarmcp.googleapis.com",
            "calendar.readonly",
            "get_event",
            "list_calendars",
            "list_events",
            "search_events",
            "suggest_time",
        ),
        _service(
            "gmail",
            "Gmail",
            "gmailmcp.googleapis.com",
            "gmail.readonly",
            "get_draft",
            "get_message",
            "get_thread",
            "list_drafts",
            "list_labels",
            "search_threads",
        ),
        _service(
            "google-drive",
            "Google Drive",
            "drivemcp.googleapis.com",
            "drive.readonly",
            "download_file_content",
            "get_file_metadata",
            "get_file_permissions",
            "get_shared_drive_metadata",
            "list_file_revisions",
            "list_recent_files",
            "read_file_content",
            "search_files",
        ),
        _service(
            "google-docs", "Google Docs", "docsmcp.googleapis.com", "documents.readonly", "read_doc"
        ),
        _service(
            "google-sheets",
            "Google Sheets",
            "sheetsmcp.googleapis.com",
            "spreadsheets.readonly",
            "get_spreadsheet",
            "get_values",
        ),
        _service(
            "google-tasks",
            "Google Tasks",
            "tasksmcp.googleapis.com",
            "tasks.readonly",
            "get_task",
            "list_tasks",
            "list_task_lists",
        ),
    )
}
IDENTITY_SCOPES = ("openid", "https://www.googleapis.com/auth/userinfo.email")
