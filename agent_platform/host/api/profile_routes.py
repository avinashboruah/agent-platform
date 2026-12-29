"""Authenticated profile setup/editing; no model calls or notification effects."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from agent_platform.host.api.auth import SessionStore, authenticate_request, require_json_and_origin
from agent_platform.host.errors import NotFoundError, RecordConflictError
from agent_platform.host.profile.models import ProfileClear, ProfileWrite
from agent_platform.host.profile.store import ProfileStore


async def _body(request: Request, model):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 32768:
            raise HTTPException(413, "Profile is too large. Keep answers short.")
        raw.extend(chunk)
    try:
        return model.model_validate_json(raw)
    except ValidationError as error:
        raise HTTPException(400, error.errors()[0]["msg"]) from None


async def _call(fn, **kwargs):
    try:
        data = await run_in_threadpool(fn, **kwargs)
    except NotFoundError:
        raise HTTPException(404, "A linked record is unavailable for this account.") from None
    except RecordConflictError as error:
        raise HTTPException(409, error.message) from None
    except SQLAlchemyError:
        raise HTTPException(
            503, "Profile storage is unavailable. Check setup and restart the backend."
        ) from None
    except ValueError, KeyError, TypeError:
        raise HTTPException(
            400, "Profile could not be read or saved. Check the answers and reload."
        ) from None
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


def profile_router(
    store: ProfileStore,
    sessions: SessionStore,
    allowed_origins: frozenset[str],
    clock: Callable[[], datetime],
) -> APIRouter:
    router = APIRouter(prefix="/api/profile")

    def owner(request: Request):
        principal = authenticate_request(request, sessions)
        return dict(
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            account_id=principal.account_id,
        )

    @router.get("")
    async def read(request: Request):
        return await _call(store.read, **owner(request))

    @router.put("")
    async def write(request: Request):
        require_json_and_origin(request, allowed_origins=allowed_origins)
        scope = owner(request)
        change = await _body(request, ProfileWrite)
        return await _call(store.write, **scope, change=change, now=clock())

    @router.delete("")
    async def clear(request: Request):
        require_json_and_origin(request, allowed_origins=allowed_origins)
        scope = owner(request)
        change = await _body(request, ProfileClear)
        return await _call(
            store.clear, **scope, expected_revision=change.expected_revision, now=clock()
        )

    return router
