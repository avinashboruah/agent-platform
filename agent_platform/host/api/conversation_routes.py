"""Authenticated conversation CRUD, pagination, and persistence opt-out routes."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from agent_platform.host.api.auth import (
    SessionStore,
    authenticate_request,
    require_json_and_origin,
    require_origin_only,
)
from agent_platform.host.conversations.store import RETAINED_SEPARATELY, ConversationStore
from agent_platform.host.errors import NotFoundError

_AGENT_ID = "life-agent"
_MAX_BODY_BYTES = 16 * 1024


class _StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class ConversationSettingsBody(_StrictBody):
    persistence_enabled: bool


class CreateConversationBody(_StrictBody):
    title: str | None = Field(default=None, max_length=200)


async def _read_body(request: Request, model: type[Any]) -> Any:
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > _MAX_BODY_BYTES:
            raise HTTPException(413, "Request payload is too large.")
        raw.extend(chunk)
    try:
        return model.model_validate_json(raw)
    except ValidationError:
        raise HTTPException(400, "Invalid conversation payload.") from None


def conversation_router(
    store: ConversationStore,
    sessions: SessionStore,
    allowed_origins: frozenset[str],
    clock: Callable[[], datetime],
) -> APIRouter:
    router = APIRouter(prefix="/api/conversations")

    def _scope(request: Request) -> dict[str, str]:
        principal = authenticate_request(request, sessions)
        return {
            "tenant_id": principal.tenant_id,
            "user_id": principal.user_id,
            "account_id": principal.account_id,
        }

    @router.get("/settings")
    async def get_settings(request: Request) -> JSONResponse:
        scope = _scope(request)
        data = await run_in_threadpool(store.get_settings, **scope)
        return JSONResponse(data, headers={"Cache-Control": "no-store"})

    @router.put("/settings")
    async def update_settings(request: Request) -> JSONResponse:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        scope = _scope(request)
        body = await _read_body(request, ConversationSettingsBody)
        data = await run_in_threadpool(
            store.set_persistence,
            **scope,
            enabled=body.persistence_enabled,
            now=clock(),
        )
        return JSONResponse(data, headers={"Cache-Control": "no-store"})

    @router.get("")
    async def list_conversations(
        request: Request,
        limit: int = Query(default=20, ge=1, le=50),
        cursor: str | None = Query(default=None, max_length=256),
    ) -> JSONResponse:
        scope = _scope(request)
        try:
            items, next_cursor = await run_in_threadpool(
                store.list_conversations,
                **scope,
                agent_id=_AGENT_ID,
                now=clock(),
                limit=limit,
                cursor=cursor,
            )
        except ValueError:
            raise HTTPException(400, "Invalid pagination cursor.") from None
        return JSONResponse(
            {
                "conversations": [c.to_dict() for c in items],
                "next_cursor": next_cursor,
                "retention_days": store.retention_days,
            },
            headers={"Cache-Control": "no-store"},
        )

    @router.post("")
    async def create_conversation(request: Request) -> JSONResponse:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        scope = _scope(request)
        body = await _read_body(request, CreateConversationBody)
        settings = await run_in_threadpool(store.get_settings, **scope)
        if not settings["persistence_enabled"]:
            raise HTTPException(
                409,
                "Chat saving is turned off. Turn saving on or use a temporary chat.",
            )
        summary, created = await run_in_threadpool(
            store.get_or_create_active_conversation,
            **scope,
            agent_id=_AGENT_ID,
            title=body.title,
            now=clock(),
        )
        return JSONResponse(
            summary.to_dict(),
            status_code=201 if created else 200,
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/{conversation_id}")
    async def get_conversation(
        conversation_id: str,
        request: Request,
        limit: int = Query(default=50, ge=1, le=100),
        before_sequence: int | None = Query(default=None, ge=1),
    ) -> JSONResponse:
        scope = _scope(request)
        try:
            summary, turns, next_before = await run_in_threadpool(
                store.get_conversation,
                **scope,
                agent_id=_AGENT_ID,
                conversation_id=conversation_id,
                now=clock(),
                limit=limit,
                before_sequence=before_sequence,
            )
        except NotFoundError:
            raise HTTPException(404, "Conversation not found.") from None
        return JSONResponse(
            {
                "conversation": summary.to_dict(),
                "turns": [t.to_dict() for t in turns],
                "next_before_sequence": next_before,
            },
            headers={"Cache-Control": "no-store"},
        )

    @router.delete("/{conversation_id}")
    async def delete_conversation(conversation_id: str, request: Request) -> JSONResponse:
        require_origin_only(request, allowed_origins=allowed_origins)
        scope = _scope(request)
        try:
            await run_in_threadpool(
                store.delete_conversation,
                **scope,
                agent_id=_AGENT_ID,
                conversation_id=conversation_id,
                now=clock(),
            )
        except NotFoundError:
            raise HTTPException(404, "Conversation not found.") from None
        return JSONResponse(
            {
                "deleted": True,
                "conversation_id": conversation_id,
                "retained_separately": list(RETAINED_SEPARATELY),
            },
            headers={"Cache-Control": "no-store"},
        )

    return router
