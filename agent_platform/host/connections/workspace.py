"""Google account consent shared across independently enabled services."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import Engine, select, update
from sqlalchemy.dialects.sqlite import insert
from starlette.concurrency import run_in_threadpool

from agent_platform.host.connections.contracts import ConnectionServiceError, PendingOAuth
from agent_platform.host.connections.service import OAuthConnectionService
from agent_platform.host.connections.workspace_catalog import IDENTITY_SCOPES, WORKSPACE_SERVICES
from agent_platform.host.mcp.workspace import (
    WorkspaceBindingChangedError,
    WorkspaceMcpClient,
    WorkspaceMcpError,
)
from agent_platform.host.storage.schema import workspace_services


class WorkspaceConnections:
    def __init__(
        self, engine: Engine, oauth: OAuthConnectionService, mcp: WorkspaceMcpClient
    ) -> None:
        self.engine, self.oauth, self.mcp = engine, oauth, mcp

    def _row(self, tenant_id: str, user_id: str, connector_id: str) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = (
                conn.execute(
                    select(workspace_services).where(
                        workspace_services.c.tenant_id == tenant_id,
                        workspace_services.c.user_id == user_id,
                        workspace_services.c.connector_id == connector_id,
                    )
                )
                .mappings()
                .first()
            )
        return dict(row) if row else None

    def _save(self, tenant_id: str, user_id: str, connector_id: str, **values: Any) -> None:
        stmt = (
            insert(workspace_services)
            .values(
                tenant_id=tenant_id,
                user_id=user_id,
                connector_id=connector_id,
                enabled=True,
                bindings_json="{}",
                last_error=None,
            )
            .on_conflict_do_nothing()
        )
        with self.engine.begin() as conn:
            conn.execute(stmt)
            conn.execute(
                update(workspace_services)
                .where(
                    workspace_services.c.tenant_id == tenant_id,
                    workspace_services.c.user_id == user_id,
                    workspace_services.c.connector_id == connector_id,
                )
                .values(**values)
            )

    def start(
        self,
        *,
        connector_id: str,
        tenant_id: str,
        user_id: str,
        session_token: str,
        return_origin: str,
    ) -> str:
        spec = WORKSPACE_SERVICES[connector_id]
        account = self.oauth.status(tenant_id=tenant_id, user_id=user_id)
        # Explicit union preserves consent already granted; adding one card enables only that card.
        scopes = tuple(
            sorted(set(IDENTITY_SCOPES + spec.scopes + tuple(account["granted_scopes"])))
        )
        return self.oauth.start(
            tenant_id=tenant_id,
            user_id=user_id,
            session_token=session_token,
            return_origin=return_origin,
            scopes=scopes,
            connector_id=connector_id,
        )

    def status(self, tenant_id: str, user_id: str, connector_id: str) -> dict[str, Any]:
        account = self.oauth.status(tenant_id=tenant_id, user_id=user_id)
        row = self._row(tenant_id, user_id, connector_id)
        authorized = set(WORKSPACE_SERVICES[connector_id].scopes).issubset(
            account["granted_scopes"]
        )
        enabled = bool(row and row["enabled"])
        ready = bool(enabled and authorized and row and not row["last_error"])
        bindings = json.loads(row["bindings_json"]) if ready and row else {}
        return {
            "status": "connected" if ready else "invalidated" if enabled else "disconnected",
            "connected_account": account["connected_account"] if enabled else None,
            "tools": sorted(bindings),
            "tool_count": len(bindings),
            "permissions_granted": len(WORKSPACE_SERVICES[connector_id].scopes)
            if enabled and authorized
            else 0,
            "last_error": row["last_error"] if row else None,
        }

    async def finish(self, pending: PendingOAuth, state: str, code: str) -> bool:
        connector_id = pending.connector_id or "google-calendar"
        if connector_id not in WORKSPACE_SERVICES:
            raise ConnectionServiceError("Unknown Google service.")
        await run_in_threadpool(self.oauth.finish, pending=pending, state=state, code=code)
        self._save(
            pending.tenant_id,
            pending.user_id,
            connector_id,
            enabled=True,
            bindings_json="{}",
            last_error="verification_required",
        )
        return await self.verify(pending.tenant_id, pending.user_id, connector_id)

    async def _token(self, tenant_id: str, user_id: str, connector_id: str) -> str:
        account = self.oauth.status(tenant_id=tenant_id, user_id=user_id)
        row = self._row(tenant_id, user_id, connector_id)
        if (
            not row
            or not row["enabled"]
            or not set(WORKSPACE_SERVICES[connector_id].scopes).issubset(account["granted_scopes"])
        ):
            raise WorkspaceMcpError("Connect this Google service in Tools first.")
        try:
            credentials = await run_in_threadpool(
                self.oauth.credentials, tenant_id=tenant_id, user_id=user_id
            )
            if credentials is None or not isinstance(credentials.token, str):
                raise WorkspaceMcpError("Reconnect your Google account in Tools.")
            return credentials.token
        except WorkspaceMcpError:
            raise
        except Exception:
            raise WorkspaceMcpError("Reconnect your Google account in Tools.") from None

    async def verify(self, tenant_id: str, user_id: str, connector_id: str) -> bool:
        try:
            token = await self._token(tenant_id, user_id, connector_id)
            bindings = await self.mcp.request(connector_id, token)
            if not bindings:
                raise WorkspaceMcpError("No supported read tools were discovered.")
        except Exception:
            self._save(
                tenant_id, user_id, connector_id, bindings_json="{}", last_error="mcp_unavailable"
            )
            return False
        # A disconnect during network IO wins; never re-enable it from an old probe.
        row = self._row(tenant_id, user_id, connector_id)
        if not row or not row["enabled"]:
            return False
        self._save(
            tenant_id, user_id, connector_id, bindings_json=json.dumps(bindings), last_error=None
        )
        return True

    async def read(
        self, tenant_id: str, user_id: str, connector_id: str, tool: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        token = await self._token(tenant_id, user_id, connector_id)
        row = self._row(tenant_id, user_id, connector_id)
        bindings = json.loads(row["bindings_json"]) if row else {}
        binding = bindings.get(tool)
        if not binding:
            raise WorkspaceMcpError("Verify this tool's connection in Tools first.")
        try:
            return await self.mcp.request(
                connector_id, token, tool=tool, arguments=arguments, expected_hash=binding["hash"]
            )
        except WorkspaceBindingChangedError:
            self._save(
                tenant_id, user_id, connector_id, bindings_json="{}", last_error="read_failed"
            )
            raise

    def agent_read_bindings(
        self, tenant_id: str, user_id: str, connector_id: str
    ) -> dict[str, Any]:
        """Return pinned read schemas only for this owner's verified enabled service."""
        if self.status(tenant_id, user_id, connector_id)["status"] != "connected":
            return {}
        row = self._row(tenant_id, user_id, connector_id)
        bindings = json.loads(row["bindings_json"]) if row else {}
        return {
            name: value
            for name, value in bindings.items()
            if name in WORKSPACE_SERVICES[connector_id].read_tools
        }

    def enable(self, tenant_id: str, user_id: str, connector_id: str) -> None:
        self._save(
            tenant_id,
            user_id,
            connector_id,
            enabled=True,
            bindings_json="{}",
            last_error="verification_required",
        )

    def disable(self, tenant_id: str, user_id: str, connector_id: str) -> bool:
        row = self._row(tenant_id, user_id, connector_id)
        if not row or not row["enabled"]:
            return False
        self._save(
            tenant_id, user_id, connector_id, enabled=False, bindings_json="{}", last_error=None
        )
        return True
