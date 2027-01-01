"""Authenticated task CRUD and structured creation router extracted from `app.py`."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Engine
from starlette.concurrency import run_in_threadpool

from agent_platform.host.api.auth import (
    AuthenticatedPrincipal,
    SessionStore,
    authenticate_request,
    read_bounded_json,
    require_json_and_origin,
    require_origin_only,
)
from agent_platform.host.errors import HostError
from agent_platform.host.runtime import LocalHostBridge
from agent_platform.host.tools.tasks import (
    CompleteTaskArgs,
    DeleteTaskArgs,
    UpdateTaskArgs,
    get_task_by_id_conn,
    list_tasks,
)
from agent_platform.shared.contracts import (
    ClientInput,
    HostContext,
    ProposedAction,
    bind_host_request,
    canonical_json,
)


class _StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class TaskCreateBody(_StrictBody):
    title: str = Field(min_length=1, max_length=200)
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=128)
    request_key: str = Field(min_length=1, max_length=128)
    priority: int = Field(default=1, ge=1, le=5)
    notes: str | None = Field(default=None, max_length=2000)
    next_action: str | None = Field(default=None, max_length=300)


class TaskUpdateBody(_StrictBody):
    expected_version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    priority: int | None = Field(default=None, ge=1, le=5)
    notes: str | None = Field(default=None, max_length=2000)
    next_action: str | None = Field(default=None, max_length=300)


class TaskCompleteBody(_StrictBody):
    expected_version: int = Field(ge=1)


def tasks_router(
    *,
    engine: Engine,
    sessions: SessionStore,
    allowed_origins: frozenset[str],
    clock: Callable[[], datetime],
    privacy_policy: Literal["local_only", "cloud_allowed"],
) -> APIRouter:
    """Create the `/api/tasks` router using the host's single executor boundary."""
    router = APIRouter(prefix="/api/tasks")

    @router.get("")
    async def list_tasks_route(request: Request) -> dict[str, Any]:
        principal = authenticate_request(request, sessions)
        saved = list_tasks(
            engine,
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            account_id=principal.account_id,
        )
        return {
            "tasks": [
                {
                    "task_id": t.task_id,
                    "title": t.title,
                    "timezone": t.timezone,
                    "status": t.status,
                    "priority": t.priority,
                    "notes": t.notes,
                    "next_action": t.next_action,
                    "version": t.version,
                }
                for t in saved
            ]
        }

    @router.post("")
    async def create_task_route(request: Request) -> JSONResponse:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        raw_task = await read_bounded_json(request, max_bytes=16 * 1024)
        try:
            body = TaskCreateBody.model_validate(raw_task)
            host_request = bind_host_request(
                ClientInput(
                    text=f"Create task: {body.title}",
                    request_key=body.request_key,
                    timezone=body.timezone,
                    mode="execute",
                ),
                HostContext(
                    tenant_id=principal.tenant_id,
                    user_id=principal.user_id,
                    actor_id=principal.actor_id,
                    agent_id="life-agent",
                    account_id=principal.account_id,
                    session_id=principal.session_id,
                    source="web",
                    privacy_policy=privacy_policy,
                ),
                request_id=f"req_{uuid4().hex}",
            )
            task_args: dict[str, Any] = {
                "title": body.title.strip(),
                "timezone": body.timezone,
                "priority": body.priority,
            }
            if body.notes is not None:
                task_args["notes"] = body.notes
            if body.next_action is not None:
                task_args["next_action"] = body.next_action
            proposal = ProposedAction.from_args(
                operation_id="op_task_hint",
                revision=1,
                tool_name="tasks.create",
                provider="local",
                account_id=principal.account_id,
                sources=("user",),
                args=task_args,
            )
        except ValidationError, ValueError, json.JSONDecodeError:
            raise HTTPException(
                status_code=400, detail="Invalid task payload or request key."
            ) from None

        def _save_task() -> JSONResponse:
            bridge = LocalHostBridge(engine, clock=clock)
            registered = bridge.register_and_check(host_request, proposal)
            if registered.policy == "deny":
                return JSONResponse(
                    status_code=403,
                    content={
                        "status": "denied",
                        "operation_id": registered.operation_id,
                        "replayed": registered.replayed,
                        "detail": "Task creation is denied by permission policy.",
                    },
                )
            if registered.existing_receipt is not None:
                rcpt = registered.existing_receipt
                return JSONResponse(
                    status_code=200 if rcpt.state == "verified" else 409,
                    content={
                        "status": rcpt.state,
                        "task_id": rcpt.target,
                        "title": body.title.strip(),
                        "operation_id": registered.operation_id,
                        "replayed": True,
                        "message": rcpt.message,
                    },
                )
            if registered.policy == "needs_approval" or registered.state == "needs_approval":
                return JSONResponse(
                    status_code=202,
                    content={
                        "status": "awaiting_approval",
                        "approval_id": registered.approval_id,
                        "revision": registered.revision,
                        "operation_id": registered.operation_id,
                        "replayed": registered.replayed,
                        "message": (
                            "Approval required before saving this task. Review it in Notifications."
                        ),
                    },
                )
            receipt = bridge.execute(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                operation_id=registered.operation_id,
                expected_revision=registered.revision,
            )
            if receipt.state == "verified":
                return JSONResponse(
                    status_code=200,
                    content={
                        "status": "verified",
                        "task_id": receipt.target,
                        "title": body.title.strip(),
                        "operation_id": registered.operation_id,
                        "replayed": registered.replayed,
                        "message": receipt.message,
                    },
                )
            status_code = 403 if receipt.reason == "permission_denied" else 409
            return JSONResponse(
                status_code=status_code,
                content={
                    "status": receipt.state,
                    "operation_id": registered.operation_id,
                    "replayed": registered.replayed,
                    "detail": receipt.message,
                },
            )

        try:
            return await run_in_threadpool(_save_task)
        except HostError as error:
            raise HTTPException(
                status_code=409 if error.code == "request_key_conflict" else 400,
                detail=error.message,
            ) from None

    def mutate(principal: AuthenticatedPrincipal, tool: str, args: dict[str, Any]) -> JSONResponse:
        # Bind retries to the selected resource version and exact intended change.
        with engine.connect() as conn:
            task = get_task_by_id_conn(
                conn,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                task_id=args["task_id"],
                include_deleted=True,
            )
        if task is None or task.account_id != principal.account_id:
            raise HTTPException(404, "Task not found.")
        material = canonical_json({"tool": tool, "account": principal.account_id, "args": args})
        key = "task-edit-" + hashlib.sha256(material.encode()).hexdigest()
        host_request = bind_host_request(
            ClientInput(text=material, request_key=key, timezone=task.timezone, mode="execute"),
            HostContext(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                actor_id=principal.actor_id,
                agent_id="life-agent",
                account_id=principal.account_id,
                session_id=principal.session_id,
                source="web",
                privacy_policy=privacy_policy,
            ),
        )
        proposal = ProposedAction.from_args(
            operation_id="op_task_edit_hint",
            revision=1,
            tool_name=tool,
            provider="local",
            account_id=principal.account_id,
            sources=("user",),
            args=args,
        )
        bridge = LocalHostBridge(engine, clock=clock)
        registered = bridge.register_and_check(host_request, proposal)
        if registered.policy == "deny":
            raise HTTPException(403, "This task action is denied by permission policy.")
        receipt = registered.existing_receipt
        if receipt is None and registered.state == "needs_approval":
            return JSONResponse(
                status_code=202,
                content={
                    "status": "awaiting_approval",
                    "operation_id": registered.operation_id,
                    "approval_id": registered.approval_id,
                    "revision": registered.revision,
                    "message": "Approval required. Review this action in Notifications.",
                },
            )
        if receipt is None:
            receipt = bridge.execute(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                operation_id=registered.operation_id,
                expected_revision=registered.revision,
            )
        if receipt.state != "verified":
            raise HTTPException(
                403 if receipt.reason == "permission_denied" else 409, receipt.message
            )
        with engine.connect() as conn:
            updated = get_task_by_id_conn(
                conn,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                task_id=task.task_id,
                include_deleted=True,
            )
        if updated is None:
            raise HTTPException(409, "Task read-back unavailable. Check Activity before retrying.")
        return JSONResponse(
            content={
                "task_id": updated.task_id,
                "title": updated.title,
                "status": updated.status,
                "version": updated.version,
                "deleted": tool == "tasks.delete",
                "priority": updated.priority,
                "notes": updated.notes,
                "next_action": updated.next_action,
                "operation_id": registered.operation_id,
                "replayed": registered.replayed,
            }
        )

    async def apply_mutation(principal: AuthenticatedPrincipal, tool: str, args: dict[str, Any]):
        try:
            return await run_in_threadpool(mutate, principal, tool, args)
        except HostError as error:
            raise HTTPException(409, error.message) from None

    @router.put("/{task_id}")
    async def update_task_route(task_id: str, request: Request):
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        raw = await read_bounded_json(request, max_bytes=16 * 1024)
        try:
            body = TaskUpdateBody.model_validate(raw)
            args = UpdateTaskArgs(task_id=task_id, **body.model_dump(exclude_unset=True))
        except ValidationError, ValueError:
            raise HTTPException(400, "Invalid task update payload.") from None
        return await apply_mutation(principal, "tasks.update", args.model_dump(exclude_unset=True))

    @router.post("/{task_id}/complete")
    async def complete_task_route(task_id: str, request: Request):
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        raw = await read_bounded_json(request, max_bytes=4 * 1024)
        try:
            body = TaskCompleteBody.model_validate(raw)
            args = CompleteTaskArgs(task_id=task_id, expected_version=body.expected_version)
        except ValidationError, ValueError:
            raise HTTPException(400, "Invalid complete payload.") from None
        return await apply_mutation(principal, "tasks.complete", args.model_dump())

    @router.delete("/{task_id}")
    async def delete_task_route(
        task_id: str,
        request: Request,
        expected_version: int = Query(..., ge=1),
        confirmed: bool = Query(default=False),
    ):
        require_origin_only(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        if not confirmed:
            raise HTTPException(400, "Explicit confirmation (confirmed=true) is required.")
        args = DeleteTaskArgs(task_id=task_id, expected_version=expected_version, confirmed=True)
        return await apply_mutation(principal, "tasks.delete", args.model_dump())

    return router
