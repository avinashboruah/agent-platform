"""Authenticated local audio endpoints; transcription never runs agent actions."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent_platform.adapters.speech.service import (
    MAX_AUDIO_BYTES,
    MAX_TEXT_CHARS,
    SpeechBackend,
    SpeechError,
)
from agent_platform.host.api.auth import (
    SessionStore,
    authenticate_request,
    require_json_and_origin,
    require_origin_only,
)

_AUDIO_TYPES = {"audio/webm", "audio/ogg", "audio/mp4", "audio/wav", "audio/x-wav"}


class PlaybackBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)


async def _connected[T](request: Request, work: Awaitable[T]) -> T:
    async def watch_disconnect() -> None:
        while not await request.is_disconnected():
            await asyncio.sleep(0.2)

    job = asyncio.ensure_future(work)
    watcher = asyncio.create_task(watch_disconnect())
    try:
        done, _ = await asyncio.wait((job, watcher), return_when=asyncio.FIRST_COMPLETED)
        if job not in done:
            raise HTTPException(status_code=499, detail="Speech request cancelled.")
        return await job
    finally:
        for task in (job, watcher):
            if not task.done():
                task.cancel()
        await asyncio.gather(job, watcher, return_exceptions=True)


def speech_router(
    backend: SpeechBackend, sessions: SessionStore, allowed_origins: frozenset[str]
) -> APIRouter:
    router = APIRouter(prefix="/api/speech")

    @router.post("/transcribe")
    async def transcribe(request: Request) -> dict[str, str]:
        require_origin_only(request, allowed_origins=allowed_origins)
        authenticate_request(request, sessions)
        if request.headers.get("content-type", "").split(";", 1)[0].lower() not in _AUDIO_TYPES:
            raise HTTPException(status_code=415, detail="Send a WebM, Ogg, MP4 or WAV recording.")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_AUDIO_BYTES:
                raise HTTPException(status_code=413, detail="Voice message exceeds 5 MB.")
            body.extend(chunk)
        if not body:
            raise HTTPException(status_code=400, detail="The recording is empty.")
        try:
            text = await _connected(request, backend.transcribe(bytes(body)))
        except SpeechError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        return {"text": text, "language": "en"}

    @router.post("/playback")
    async def playback(request: Request) -> Response:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        authenticate_request(request, sessions)
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 16000:
                raise HTTPException(status_code=413, detail="Playback text is too large.")
            raw.extend(chunk)
        try:
            body = PlaybackBody.model_validate_json(raw)
        except ValidationError:
            raise HTTPException(
                status_code=400, detail="Playback requires 1 to 2000 characters."
            ) from None
        try:
            wav = await _connected(request, backend.synthesize(body.text))
        except SpeechError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        return Response(wav, media_type="audio/wav", headers={"Cache-Control": "no-store"})

    return router
