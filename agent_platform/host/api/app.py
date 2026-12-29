"""FastAPI application bound to loopback (`127.0.0.1`) with auth, CSRF, SSE, and UI shell."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Engine, and_, select
from starlette.concurrency import run_in_threadpool

from agent_platform.adapters.livekit.session import VoiceConsent
from agent_platform.adapters.livekit.token import (
    VoiceConfigError,
    is_voice_configured,
    mint_voice_token,
)
from agent_platform.adapters.models.gemini_decision import GeminiDecisionRouter
from agent_platform.adapters.models.google_genai import ModelProviderError
from agent_platform.adapters.models.policy_guard import ModelDisclosureError
from agent_platform.adapters.models.registry import ModelSettingsStore
from agent_platform.adapters.speech.service import LocalSpeechWorker, SpeechBackend
from agent_platform.agents.life_agent.agent import TaskModel
from agent_platform.host.api.auth import (
    SESSION_COOKIE_NAME,
    SessionStore,
    authenticate_request,
    is_allowed_origin,
    require_admin,
    require_json_and_origin,
    require_origin_only,
)
from agent_platform.host.api.events import EventLog, format_sse
from agent_platform.host.api.models_routes import models_router
from agent_platform.host.api.presets import CURATED_PRESETS, PresetId, PresetStore, ToneMode
from agent_platform.host.api.profile_routes import profile_router
from agent_platform.host.api.speech import speech_router
from agent_platform.host.approvals.service import ApprovalDecision, cancel_operation
from agent_platform.host.connections.contracts import ConnectionServiceError
from agent_platform.host.connections.service import OAuthConnectionService
from agent_platform.host.connections.workspace import WorkspaceConnections
from agent_platform.host.connections.workspace_catalog import WORKSPACE_SERVICES
from agent_platform.host.errors import HostError, NotFoundError, PermissionDeniedError
from agent_platform.host.mcp.registry import McpRegistry
from agent_platform.host.mcp.workspace import WorkspaceMcpClient, WorkspaceMcpError
from agent_platform.host.memory.fake import MemoryProvider
from agent_platform.host.memory.service import (
    DeletionJournal,
    FakeMemoryBackend,
    HostMemoryService,
    MemoryBackendError,
)
from agent_platform.host.permissions.policy import evaluate_policy
from agent_platform.host.profile.store import ProfileStore
from agent_platform.host.runtime import (
    LocalHostBridge,
    resume_life_agent_approval,
    run_life_agent_request,
)
from agent_platform.host.scheduler.reminders import (
    ReminderRecord,
    cancel_reminder,
    get_reminder,
    list_reminders,
    reminder_delivery_states,
)
from agent_platform.host.scheduler.service import ReminderDeliveryService
from agent_platform.host.skills.loader import SkillManager, SkillValidationError
from agent_platform.host.skills.store import SkillCatalogStore
from agent_platform.host.storage.schema import approvals, operations, receipts
from agent_platform.host.tools.life_records import (
    CheckinStatus,
    create_goal,
    create_routine,
    list_goals,
    list_habit_checkins,
    list_routines,
    record_habit_checkin,
)
from agent_platform.host.tools.tasks import (
    CompleteTaskArgs,
    DeleteTaskArgs,
    UpdateTaskArgs,
    complete_task_conn,
    delete_task_conn,
    list_tasks,
    update_task_conn,
)
from agent_platform.shared.contracts import (
    ClientInput,
    HostContext,
    ProposedAction,
    SafeError,
    bind_host_request,
)

_STATIC_DIR = Path(__file__).parent / "static"
_STATIC_INDEX = _STATIC_DIR / "index.html"
_STATIC_JS = _STATIC_DIR / "app.js"
_STATIC_CSS = _STATIC_DIR / "style.css"
_FRONTEND_DIST_DIR = Path(__file__).resolve().parents[3] / "frontend" / "dist"
_FRONTEND_INDEX = _FRONTEND_DIST_DIR / "index.html"
_FRONTEND_ASSETS = _FRONTEND_DIST_DIR / "assets"
_ASSET_MEDIA_TYPES = {
    ".js": "application/javascript",
    ".mjs": "application/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".woff2": "font/woff2",
}
_DEFAULT_ALLOWED_ORIGINS = frozenset(
    {
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://testserver",
    }
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class _StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class LoginBody(_StrictBody):
    token: str = Field(min_length=1, max_length=256)


class DecideApprovalBody(_StrictBody):
    expected_revision: int = Field(ge=1)
    decision: ApprovalDecision


class SkillInstallBody(_StrictBody):
    path: str = Field(min_length=1, max_length=1024)


class SkillAssignBody(_StrictBody):
    agent_id: str = Field(min_length=1, max_length=128)


class SkillUpdateBody(_StrictBody):
    path: str = Field(min_length=1, max_length=1024)


class PresetUpdateBody(_StrictBody):
    preset_id: PresetId
    tone: ToneMode = "default"


class MemoryCreateBody(_StrictBody):
    text: str = Field(min_length=1, max_length=1000)
    owner_locked: bool = True
    shared_with_agents: list[str] = Field(default_factory=list, max_length=16)


class MemoryReviseBody(_StrictBody):
    expected_revision: int = Field(ge=1)
    new_text: str = Field(min_length=1, max_length=1000)


class MemoryRevokeShareBody(_StrictBody):
    target_agent_id: str = Field(min_length=1, max_length=128)


class TaskUpdateBody(_StrictBody):
    expected_version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    priority: int | None = Field(default=None, ge=1, le=5)
    notes: str | None = Field(default=None, max_length=2000)
    next_action: str | None = Field(default=None, max_length=300)


class TaskCompleteBody(_StrictBody):
    expected_version: int = Field(ge=1)


class ReminderCreateBody(_StrictBody):
    request_key: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$")
    title: str = Field(min_length=1, max_length=200)
    message: str = Field(default="", max_length=1000)
    scheduled_for: str = Field(min_length=1, max_length=64)
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=128)
    recurrence: Literal["once", "daily"] = "once"


class GoalCreateBody(_StrictBody):
    title: str = Field(min_length=1, max_length=200)
    target_date: str | None = Field(default=None, max_length=32)


class RoutineCreateBody(_StrictBody):
    title: str = Field(min_length=1, max_length=200)
    cadence: str = Field(default="daily", min_length=1, max_length=64)


class HabitCheckinBody(_StrictBody):
    local_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    status: CheckinStatus
    note: str | None = Field(default=None, max_length=500)


class CalendarCreateBody(_StrictBody):
    summary: str = Field(min_length=1, max_length=200)
    start_iso: str = Field(min_length=1, max_length=64)
    end_iso: str = Field(min_length=1, max_length=64)
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=128)
    confirmed: bool


class CalendarMoveBody(_StrictBody):
    expected_etag: str = Field(min_length=1, max_length=256)
    new_start_iso: str = Field(min_length=1, max_length=64)
    new_end_iso: str = Field(min_length=1, max_length=64)
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=128)
    confirmed: bool


class VoiceTokenBody(_StrictBody):
    media_consent: bool
    raw_recording: bool = False
    store_transcript: bool = False


def create_app(
    *,
    engine: Engine,
    checkpoints_path: Path,
    sessions: SessionStore,
    skills: SkillManager | None = None,
    allowed_origins: frozenset[str] = _DEFAULT_ALLOWED_ORIGINS,
    clock: Callable[[], datetime] = _utc_now,
    event_log: EventLog | None = None,
    presets: PresetStore | None = None,
    secure_cookies: bool = False,
    model: TaskModel | None = None,
    memory: MemoryProvider | None = None,
    memory_service: HostMemoryService | None = None,
    mcp_registry: McpRegistry | None = None,
    privacy_policy: Literal["local_only", "cloud_allowed"] = "local_only",
    model_name: str = "scripted (offline)",
    memory_mode: str = "fake",
    notification_service: ReminderDeliveryService | None = None,
    voice_configured: bool | None = None,
    configured_providers: tuple[str, ...] = (),
    google_connections: OAuthConnectionService | None = None,
    workspace_mcp: WorkspaceMcpClient | None = None,
    speech_backend: SpeechBackend | None = None,
) -> FastAPI:
    """Create the local-first FastAPI host application."""
    speech = speech_backend or LocalSpeechWorker.from_environment()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        try:
            if notification_service is not None:
                await run_in_threadpool(notification_service.start)
            yield
        finally:
            try:
                if notification_service is not None:
                    await run_in_threadpool(notification_service.stop)
            finally:
                await speech.close()

    app = FastAPI(
        title="Agent Platform Host",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.include_router(speech_router(speech, sessions, allowed_origins))
    app.include_router(profile_router(ProfileStore(engine), sessions, allowed_origins, clock))
    model_store = ModelSettingsStore(checkpoints_path.parent / "model_settings.json")
    app.include_router(
        models_router(
            store=model_store,
            sessions=sessions,
            allowed_origins=allowed_origins,
            privacy_policy=privacy_policy,
            fallback_model_name=model_name,
        )
    )
    workspace = (
        WorkspaceConnections(engine, google_connections, workspace_mcp or WorkspaceMcpClient())
        if google_connections
        else None
    )
    skill_mgr = skills or SkillManager(allowlist={})
    skill_store = SkillCatalogStore(engine)
    decision_router = GeminiDecisionRouter() if privacy_policy == "cloud_allowed" else None
    mcp_mgr = mcp_registry or McpRegistry()
    mem_svc = memory_service or HostMemoryService(
        backend=FakeMemoryBackend(),
        journal=DeletionJournal(checkpoints_path.parent / "deletion_journal.json"),
        engine=engine,
    )
    events = event_log or EventLog()
    preset_store = presets or PresetStore()
    request_ops: dict[tuple[str, str, str], str] = {}

    @app.middleware("http")
    async def security_headers(request: Request, call_next: Any) -> Response:
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "connect-src 'self' wss://*.livekit.cloud https://*.livekit.cloud; "
            "media-src 'self' blob: mediastream:; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'",
        )
        return response

    @app.get("/", response_class=HTMLResponse)
    async def serve_ui() -> HTMLResponse:
        if _FRONTEND_INDEX.is_file():
            return HTMLResponse(_FRONTEND_INDEX.read_text(encoding="utf-8"))
        if not _STATIC_INDEX.exists():
            return HTMLResponse("<h1>Agent Platform</h1>", status_code=200)
        return HTMLResponse(_STATIC_INDEX.read_text(encoding="utf-8"))

    @app.get("/assets/{filename}")
    async def serve_frontend_asset(filename: str) -> Response:
        if not _FRONTEND_ASSETS.is_dir():
            raise HTTPException(status_code=404, detail="Asset not found.")
        assets_root = _FRONTEND_ASSETS.resolve()
        candidate = (assets_root / filename).resolve()
        if not candidate.is_relative_to(assets_root) or not candidate.is_file():
            raise HTTPException(status_code=404, detail="Asset not found.")
        media_type = _ASSET_MEDIA_TYPES.get(candidate.suffix.lower(), "application/octet-stream")
        return Response(content=candidate.read_bytes(), media_type=media_type)

    @app.get("/static/app.js")
    async def serve_app_js() -> Response:
        if not _STATIC_JS.exists():
            raise HTTPException(status_code=404, detail="Script not found.")
        return Response(
            content=_STATIC_JS.read_text(encoding="utf-8"),
            media_type="application/javascript",
        )

    @app.get("/static/style.css")
    async def serve_style_css() -> Response:
        if not _STATIC_CSS.exists():
            raise HTTPException(status_code=404, detail="Stylesheet not found.")
        return Response(
            content=_STATIC_CSS.read_text(encoding="utf-8"),
            media_type="text/css",
        )

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/meta")
    async def meta(request: Request) -> dict[str, Any]:
        principal = authenticate_request(request, sessions)
        overview = model_store.list_overview(
            principal.tenant_id,
            principal.user_id,
            fallback_model_name=model_name,
        )
        return {
            "model_name": overview["active"]["model_name"],
            "privacy_policy": privacy_policy,
            "memory_mode": memory_mode,
            "notifications_configured": bool(
                notification_service is not None
                and notification_service.running
                and notification_service.serves(
                    tenant_id=principal.tenant_id,
                    user_id=principal.user_id,
                    account_id=principal.account_id,
                )
            ),
            "voice_configured": (
                is_voice_configured() if voice_configured is None else voice_configured
            ),
            "configured_providers": [p["id"] for p in overview["providers"] if p["connected"]],
            "speech_configured": speech.configured,
        }

    @app.post("/api/voice/token")
    async def voice_token_route(request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            body = VoiceTokenBody.model_validate(await request.json())
        except (ValidationError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid voice consent payload.") from exc
        consent = VoiceConsent(
            media_consent=body.media_consent,
            raw_recording=False,
            store_transcript=False,
        )
        try:
            bundle = mint_voice_token(
                user_id=principal.user_id,
                tenant_id=principal.tenant_id,
                consent=consent,
                privacy_policy=privacy_policy,
            )
        except PermissionDeniedError as exc:
            raise HTTPException(status_code=403, detail=exc.message) from exc
        except VoiceConfigError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {
            "url": bundle.url,
            "room": bundle.room,
            "token": bundle.token,
            "expires_in_seconds": bundle.expires_in_seconds,
        }

    @app.get("/api/calendar/events")
    async def list_calendar_events_route(
        request: Request,
        date: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"),
        timezone: str = Query(default="Asia/Kolkata", min_length=1, max_length=128),
    ) -> dict[str, Any]:
        principal = authenticate_request(request, sessions)
        if google_connections is None:
            return {
                "connected": False,
                "write_enabled": False,
                "error": "not_configured",
                "date": date,
                "timezone": timezone,
                "events": [],
            }
        if (
            workspace is None
            or workspace.status(principal.tenant_id, principal.user_id, "google-calendar")["status"]
            == "disconnected"
        ):
            return {
                "connected": False,
                "write_enabled": False,
                "error": "not_connected",
                "date": date,
                "timezone": timezone,
                "events": [],
            }
        try:
            from agent_platform.adapters.calendar.workspace_calendar import read_calendar_day

            payload = await read_calendar_day(
                workspace, principal.tenant_id, principal.user_id, date, timezone
            )
            return {"connected": True, "write_enabled": False, "error": None, **payload}
        except WorkspaceMcpError, ValueError:
            return {
                "connected": True,
                "write_enabled": False,
                "error": "calendar_unavailable",
                "date": date,
                "timezone": timezone,
                "events": [],
            }

    @app.post("/api/mcp/connectors/{connector_id}/connect")
    async def start_google_connect(connector_id: str, request: Request) -> dict[str, Any]:
        if connector_id not in WORKSPACE_SERVICES:
            raise HTTPException(status_code=404, detail="Unknown Google service.")
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        session_token = request.cookies.get(SESSION_COOKIE_NAME)
        origin = request.headers.get("origin")
        if (
            not session_token
            or not origin
            or not is_allowed_origin(origin, allowed_origins=allowed_origins)
        ):
            raise HTTPException(status_code=403, detail="Connect Google from a signed-in browser.")
        if workspace is None:
            raise HTTPException(status_code=503, detail="Google sign-in is not configured.")
        account = workspace.oauth.status(tenant_id=principal.tenant_id, user_id=principal.user_id)
        if set(WORKSPACE_SERVICES[connector_id].scopes).issubset(account["granted_scopes"]):
            workspace.enable(principal.tenant_id, principal.user_id, connector_id)
            ready = await workspace.verify(principal.tenant_id, principal.user_id, connector_id)
            if not ready:
                raise HTTPException(
                    status_code=503,
                    detail=(
                        "Google sign-in is connected, but this MCP service is unavailable. "
                        "Enable its API and MCP service in Google Cloud, then retry."
                    ),
                )
            return {"authorization_url": None, "connected": True}
        try:
            authorization_url = workspace.start(
                connector_id=connector_id,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                session_token=session_token,
                return_origin=origin,
            )
        except ConnectionServiceError as exc:
            raise HTTPException(status_code=503, detail=exc.args[0]) from exc
        return {"authorization_url": authorization_url}

    @app.get("/api/connections/google/callback")
    async def finish_google_connect(request: Request) -> Response:
        if google_connections is None:
            raise HTTPException(
                status_code=503, detail="Google Calendar is not configured on this host."
            )
        principal = authenticate_request(request, sessions)
        session_token = request.cookies.get(SESSION_COOKIE_NAME)
        state = request.query_params.get("state", "")
        code = request.query_params.get("code", "")
        provider_error = request.query_params.get("error", "")
        if not session_token or not state or (not code and not provider_error):
            raise HTTPException(status_code=400, detail="Invalid Google sign-in response.")
        try:
            pending = google_connections.consume_state(
                state=state,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                session_token=session_token,
            )
        except ConnectionServiceError:
            raise HTTPException(
                status_code=400, detail="Google connection failed. Start again in Tools."
            ) from None
        if provider_error:
            outcome = "denied"
        else:
            try:
                assert workspace is not None
                ready = await workspace.finish(pending, state, code)
                outcome = "connected" if ready else "unavailable"
            except ConnectionServiceError as exc:
                logging.getLogger(__name__).warning("Google Calendar connect failed: %s", exc)
                outcome = "failed"
        return RedirectResponse(
            url=f"{pending.return_origin}/?calendar_connection={outcome}",
            status_code=303,
        )

    @app.post("/api/calendar/events")
    async def create_calendar_event_route(request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        authenticate_request(request, sessions)
        try:
            body = CalendarCreateBody.model_validate(await request.json())
        except (ValidationError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid calendar event payload.") from exc
        if not body.confirmed:
            raise HTTPException(
                status_code=400, detail="Explicit confirmation (confirmed=true) is required."
            )
        raise HTTPException(
            status_code=503,
            detail=(
                "Calendar writes are paused until host approval and retry protection are connected."
            ),
        )

    @app.put("/api/calendar/events/{event_id}")
    async def move_calendar_event_route(event_id: str, request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        authenticate_request(request, sessions)
        try:
            body = CalendarMoveBody.model_validate(await request.json())
        except (ValidationError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid calendar move payload.") from exc
        if not body.confirmed:
            raise HTTPException(
                status_code=400, detail="Explicit confirmation (confirmed=true) is required."
            )
        del event_id, body
        raise HTTPException(
            status_code=503,
            detail=(
                "Calendar writes are paused until host approval and retry protection are connected."
            ),
        )

    @app.post("/api/auth/login")
    async def login(request: Request, response: Response) -> dict[str, str]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        raw = await request.json()
        try:
            body = LoginBody.model_validate(raw)
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail="Invalid login payload.") from exc
        principal = sessions.verify_login_token(body.token)
        if principal is None:
            raise HTTPException(status_code=401, detail="Invalid access token.")
        session_token = sessions.create_session(principal)
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=session_token,
            httponly=True,
            # Google returns to this app through a top-level cross-site GET.
            # Lax sends the session cookie for that callback; state is one-use
            # and bound to this browser session.
            samesite="lax",
            secure=secure_cookies,
            path="/",
        )
        return {"user_id": principal.user_id, "tenant_id": principal.tenant_id}

    @app.post("/api/auth/logout")
    async def logout(request: Request, response: Response) -> dict[str, bool]:
        require_origin_only(request, allowed_origins=allowed_origins)
        sessions.revoke_session(request.cookies.get(SESSION_COOKIE_NAME))
        response.delete_cookie(SESSION_COOKIE_NAME, path="/")
        return {"ok": True}

    @app.post("/api/requests")
    async def submit_request_route(request: Request) -> JSONResponse:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        request_id = f"req_{uuid4().hex}"
        try:
            raw = await request.json()
            client_input = ClientInput.model_validate(raw)
        except ValidationError, ValueError, json.JSONDecodeError:
            err = SafeError(
                request_id=request_id,
                code="invalid_request",
                message="Invalid request. Check version, text, request_key, timezone, and mode.",
            )
            return JSONResponse(status_code=400, content=err.model_dump(mode="json"))

        context = HostContext(
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            actor_id=principal.actor_id,
            agent_id="life-agent",
            account_id=principal.account_id,
            session_id=principal.session_id,
            source="web",
            privacy_policy=privacy_policy,
        )
        host_req = bind_host_request(client_input, context, request_id=request_id)
        try:
            active_model = model_store.resolve_active_model(
                principal.tenant_id,
                principal.user_id,
                fallback_model=model,
                privacy_policy=privacy_policy,
            )
            outcome = run_life_agent_request(
                engine=engine,
                checkpoints_path=checkpoints_path,
                request=host_req,
                model=active_model,
                memory=memory,
                skill_store=skill_store,
                decision_router=decision_router,
                clock=clock,
            )
        except ModelDisclosureError as exc:
            return JSONResponse(
                status_code=403,
                content=SafeError(
                    request_id=request_id, code="privacy_policy_blocked", message=str(exc)
                ).model_dump(mode="json"),
            )
        except ModelProviderError as exc:
            return JSONResponse(
                status_code=502,
                content=SafeError(
                    request_id=request_id, code="model_provider_error", message=str(exc)
                ).model_dump(mode="json"),
            )
        except HostError as exc:
            return JSONResponse(
                status_code=409 if exc.code == "request_key_conflict" else 400,
                content=SafeError(
                    request_id=request_id, code=exc.code, message=exc.message
                ).model_dump(mode="json"),
            )

        if outcome.result.proposals:
            request_ops[(principal.tenant_id, principal.user_id, request_id)] = (
                outcome.result.proposals[0].operation_id
            )
        events.append(
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            request_id=request_id,
            event_type="activity",
            payload={"step": "processed", "replayed": outcome.replayed},
        )
        if outcome.result.status == "awaiting_approval" and outcome.approval_id:
            events.append(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                request_id=request_id,
                event_type="approval_required",
                payload={
                    "approval_id": outcome.approval_id,
                    "revision": outcome.revision or 1,
                },
            )
        for rcpt in outcome.result.receipts:
            events.append(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                request_id=request_id,
                event_type="receipt",
                payload={"operation_id": rcpt.operation_id, "state": rcpt.state},
            )
        events.append(
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            request_id=request_id,
            event_type="done",
            payload={"status": outcome.result.status},
        )

        return JSONResponse(
            status_code=200,
            content={
                "request_id": request_id,
                "approval_id": outcome.approval_id,
                "revision": outcome.revision,
                "replayed": outcome.replayed,
                "used_skill": outcome.used_skill,
                "suggested_tasks": list(outcome.suggested_tasks),
                "suggested_reminders": list(outcome.suggested_reminders),
                "result": outcome.result.model_dump(mode="json"),
            },
        )

    @app.post("/api/requests/stream")
    async def submit_request_stream_route(request: Request) -> StreamingResponse:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        request_id = f"req_{uuid4().hex}"
        try:
            raw = await request.json()
            client_input = ClientInput.model_validate(raw)
        except ValidationError, ValueError, json.JSONDecodeError:
            raise HTTPException(
                status_code=400,
                detail="Invalid request. Check version, text, request_key, timezone, and mode.",
            ) from None

        context = HostContext(
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            actor_id=principal.actor_id,
            agent_id="life-agent",
            account_id=principal.account_id,
            session_id=principal.session_id,
            source="web",
            privacy_policy=privacy_policy,
        )
        host_req = bind_host_request(client_input, context, request_id=request_id)
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[str | None] = asyncio.Queue()

        def _push_event(event_type: Literal["activity", "error", "done"], payload: dict[str, Any]):
            ev = events.append(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                request_id=request_id,
                event_type=event_type,
                payload=payload,
            )
            loop.call_soon_threadsafe(queue.put_nowait, format_sse(ev))

        def _worker() -> None:
            try:
                active_model = model_store.resolve_active_model(
                    principal.tenant_id,
                    principal.user_id,
                    fallback_model=model,
                    privacy_policy=privacy_policy,
                )
                outcome = run_life_agent_request(
                    engine=engine,
                    checkpoints_path=checkpoints_path,
                    request=host_req,
                    model=active_model,
                    memory=memory,
                    skill_store=skill_store,
                    decision_router=decision_router,
                    on_event=lambda data: _push_event("activity", dict(data)),
                    clock=clock,
                )
                if outcome.result.proposals:
                    request_ops[(principal.tenant_id, principal.user_id, request_id)] = (
                        outcome.result.proposals[0].operation_id
                    )
                _push_event(
                    "done",
                    {
                        "request_id": request_id,
                        "approval_id": outcome.approval_id,
                        "revision": outcome.revision,
                        "replayed": outcome.replayed,
                        "used_skill": outcome.used_skill,
                        "suggested_tasks": list(outcome.suggested_tasks),
                        "suggested_reminders": list(outcome.suggested_reminders),
                        "result": outcome.result.model_dump(mode="json"),
                    },
                )
            except ModelDisclosureError as exc:
                _push_event("error", {"code": "privacy_policy_blocked", "message": str(exc)})
            except ModelProviderError as exc:
                _push_event("error", {"code": "model_provider_error", "message": str(exc)})
            except HostError as exc:
                _push_event("error", {"code": exc.code, "message": exc.message})
            except Exception:
                logging.getLogger(__name__).exception("Streaming request failed")
                _push_event(
                    "error", {"code": "internal_error", "message": "Request failed unexpectedly."}
                )
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        threading.Thread(target=_worker, daemon=True).start()

        async def _gen() -> AsyncIterator[str]:
            while True:
                chunk = await queue.get()
                if chunk is None:
                    break
                yield chunk

        return StreamingResponse(_gen(), media_type="text/event-stream")

    @app.get("/api/requests/{request_id}/events")
    async def stream_request_events(
        request_id: str,
        request: Request,
        after_seq: int = Query(default=-1, ge=-1),
    ) -> StreamingResponse:
        principal = authenticate_request(request, sessions)
        last_id_header = request.headers.get("last-event-id")
        cursor = after_seq
        if last_id_header is not None:
            try:
                cursor = max(cursor, int(last_id_header))
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="Invalid Last-Event-ID.") from exc

        replayed = events.replay_since(
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            request_id=request_id,
            after_seq=cursor,
        )
        if replayed is None:
            raise HTTPException(status_code=404, detail="Request event stream not found.")

        def _gen() -> Any:
            for item in replayed:
                yield format_sse(item)

        return StreamingResponse(_gen(), media_type="text/event-stream")

    @app.get("/api/requests/{request_id}")
    async def get_request_status(request_id: str, request: Request) -> dict[str, Any]:
        principal = authenticate_request(request, sessions)
        replayed = events.replay_since(
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            request_id=request_id,
            after_seq=-1,
        )
        if replayed is None:
            raise HTTPException(status_code=404, detail="Request not found.")
        op_id = request_ops.get((principal.tenant_id, principal.user_id, request_id))
        return {
            "request_id": request_id,
            "operation_id": op_id,
            "events": [e.model_dump(mode="json") for e in replayed],
        }

    @app.get("/api/approvals/pending")
    async def pending_approvals(request: Request) -> dict[str, Any]:
        principal = authenticate_request(request, sessions)
        with engine.connect() as conn:
            rows = conn.execute(
                select(
                    approvals.c.approval_id,
                    approvals.c.operation_id,
                    approvals.c.revision,
                    approvals.c.expires_at,
                    operations.c.tool_name,
                    operations.c.account_id,
                    operations.c.sources_json,
                    operations.c.canonical_args_json,
                )
                .join(operations, operations.c.operation_id == approvals.c.operation_id)
                .where(
                    and_(
                        approvals.c.tenant_id == principal.tenant_id,
                        approvals.c.user_id == principal.user_id,
                        approvals.c.decision == "pending",
                    )
                )
                .order_by(approvals.c.created_at.asc())
            ).all()
        items = [
            {
                "approval_id": r[0],
                "operation_id": r[1],
                "revision": r[2],
                "expires_at": r[3],
                "tool_name": r[4],
                "account_id": r[5],
                "sources": json.loads(r[6]),
                "args": json.loads(r[7]),
            }
            for r in rows
        ]
        return {"pending": items}

    @app.post("/api/approvals/{approval_id}/decide")
    async def decide_approval_route(approval_id: str, request: Request) -> JSONResponse:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            body = DecideApprovalBody.model_validate(await request.json())
        except (ValidationError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=400, detail="Only expected_revision and decision are allowed."
            ) from exc

        try:
            active_model = model_store.resolve_active_model(
                principal.tenant_id,
                principal.user_id,
                fallback_model=model,
                privacy_policy=privacy_policy,
            )
            outcome = resume_life_agent_approval(
                engine=engine,
                checkpoints_path=checkpoints_path,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                actor_id=principal.actor_id,
                agent_id="life-agent",
                approval_id=approval_id,
                expected_revision=body.expected_revision,
                decision=body.decision,
                model=active_model,
                memory=memory,
                clock=clock,
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc
        except HostError as exc:
            raise HTTPException(status_code=409, detail=exc.message) from exc

        return JSONResponse(
            status_code=200,
            content={
                "approval_id": outcome.approval_id,
                "revision": outcome.revision,
                "result": outcome.result.model_dump(mode="json"),
            },
        )

    @app.post("/api/operations/{operation_id}/cancel")
    async def cancel_operation_route(operation_id: str, request: Request) -> dict[str, Any]:
        require_origin_only(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            op = cancel_operation(
                engine,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                operation_id=operation_id,
                now=clock(),
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc
        except HostError as exc:
            raise HTTPException(status_code=409, detail=exc.message) from exc
        return {"operation_id": op.operation_id, "state": op.state}

    @app.get("/api/tasks")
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

    @app.put("/api/tasks/{task_id}")
    async def update_task_route(task_id: str, request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            body = TaskUpdateBody.model_validate(await request.json())
            kwargs: dict[str, Any] = {
                "task_id": task_id,
                "expected_version": body.expected_version,
            }
            for fname in ("title", "priority", "notes", "next_action"):
                if fname in body.model_fields_set:
                    kwargs[fname] = getattr(body, fname)
            args = UpdateTaskArgs(**kwargs)
        except (ValidationError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid task update payload.") from exc
        with engine.begin() as conn:
            updated = update_task_conn(
                conn,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                args=args,
                now=clock(),
            )
        if updated is None:
            raise HTTPException(
                status_code=409, detail="Task missing or version changed. Refresh and retry."
            )
        return {
            "task_id": updated.task_id,
            "title": updated.title,
            "status": updated.status,
            "priority": updated.priority,
            "notes": updated.notes,
            "next_action": updated.next_action,
            "version": updated.version,
        }

    @app.post("/api/tasks/{task_id}/complete")
    async def complete_task_route(task_id: str, request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            body = TaskCompleteBody.model_validate(await request.json())
            args = CompleteTaskArgs(task_id=task_id, expected_version=body.expected_version)
        except (ValidationError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid complete payload.") from exc
        with engine.begin() as conn:
            done = complete_task_conn(
                conn,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                args=args,
                now=clock(),
            )
        if done is None:
            raise HTTPException(
                status_code=409, detail="Task missing or version changed. Refresh and retry."
            )
        return {"task_id": done.task_id, "status": done.status, "version": done.version}

    @app.delete("/api/tasks/{task_id}")
    async def delete_task_route(
        task_id: str,
        request: Request,
        expected_version: int = Query(..., ge=1),
        confirmed: bool = Query(default=False),
    ) -> dict[str, Any]:
        require_origin_only(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        if not confirmed:
            raise HTTPException(
                status_code=400, detail="Explicit confirmation (confirmed=true) is required."
            )
        args = DeleteTaskArgs(
            task_id=task_id,
            expected_version=expected_version,
            confirmed=True,
        )
        with engine.begin() as conn:
            deleted = delete_task_conn(
                conn,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                args=args,
                now=clock(),
            )
        if deleted is None:
            raise HTTPException(
                status_code=409, detail="Task missing or version changed. Refresh and retry."
            )
        return {"task_id": deleted.task_id, "deleted": True, "version": deleted.version}

    @app.get("/api/reminders")
    async def list_reminders_route(request: Request) -> dict[str, Any]:
        principal = authenticate_request(request, sessions)
        items = list_reminders(engine, tenant_id=principal.tenant_id, user_id=principal.user_id)
        delivery = reminder_delivery_states(
            engine,
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
        )
        configured = bool(
            notification_service is not None
            and notification_service.running
            and notification_service.serves(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                account_id=principal.account_id,
            )
        )

        def notification_status(reminder: ReminderRecord) -> str:
            state = delivery.get(reminder.reminder_id, {}).get("state") or "scheduled"
            if reminder.state in {"cancelled", "paused"}:
                return reminder.state
            if reminder.channel != "apprise":
                return "test_only"
            if not configured and state in {"scheduled", "claimed"}:
                return "not_configured"
            if (
                notification_service is not None
                and notification_service.last_error
                and state in {"scheduled", "claimed"}
            ):
                return "worker_error"
            return state

        return {
            "reminders": [
                {
                    "reminder_id": r.reminder_id,
                    "title": r.title,
                    "message": r.message,
                    "timezone": r.timezone,
                    "scheduled_for": r.scheduled_for,
                    "local_time": r.local_time,
                    "recurrence": r.recurrence,
                    "state": r.state,
                    "notification_status": notification_status(r),
                    "notification_reason": delivery.get(r.reminder_id, {}).get("reason"),
                    "duplicate_of": r.duplicate_of,
                }
                for r in items
            ]
        }

    @app.post("/api/reminders")
    async def create_reminder_route(request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            body = ReminderCreateBody.model_validate(await request.json())
            scheduled = datetime.fromisoformat(body.scheduled_for)
            if scheduled.tzinfo is None:
                raise ValueError("Time zone offset is required.")
            host_request = bind_host_request(
                ClientInput(
                    text=f"Create reminder: {body.title}",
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
            proposal = ProposedAction.from_args(
                operation_id="op_reminder_hint",
                revision=1,
                tool_name="reminders.create",
                provider="local",
                account_id=principal.account_id,
                sources=("user",),
                args={
                    "title": body.title,
                    "message": body.message.strip() or body.title.strip(),
                    "scheduled_for": scheduled.astimezone(UTC).isoformat(),
                    "timezone": body.timezone,
                    "recurrence": body.recurrence,
                },
            )
        except ValidationError, ValueError, json.JSONDecodeError:
            raise HTTPException(
                status_code=400, detail="Invalid reminder payload or request key."
            ) from None

        def save():
            with engine.connect() as conn:
                policy = evaluate_policy(
                    conn,
                    tenant_id=principal.tenant_id,
                    user_id=principal.user_id,
                    agent_id="life-agent",
                    account_id=principal.account_id,
                    tool_name="reminders.create",
                    sources=("user",),
                    request_source="web",
                )
            if policy != "allow_auto":
                raise HTTPException(
                    status_code=403,
                    detail=(
                        "Reminder creation requires permission or approval. Use chat for approval."
                    ),
                )
            bridge = LocalHostBridge(engine, clock=clock)
            registered = bridge.register_and_check(host_request, proposal)
            if registered.policy != "allow_auto":
                raise HTTPException(
                    status_code=403, detail="Permission changed. Review the action in Needs You."
                )
            receipt = bridge.execute(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                operation_id=registered.operation_id,
                expected_revision=registered.revision,
            )
            if receipt.state != "verified" or receipt.target is None:
                status = 403 if receipt.reason == "permission_denied" else 409
                raise HTTPException(status_code=status, detail=receipt.message)
            rem = get_reminder(
                engine,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                reminder_id=receipt.target,
            )
            return {
                "reminder_id": rem.reminder_id,
                "title": rem.title,
                "scheduled_for": rem.scheduled_for,
                "recurrence": rem.recurrence,
                "state": rem.state,
                "duplicate": receipt.reason == "reminder_already_exists",
                "replayed": registered.replayed,
                "message": (
                    "This request was already processed. No new reminder was created."
                    if registered.replayed
                    else receipt.message
                ),
                "operation_id": registered.operation_id,
            }

        try:
            return await run_in_threadpool(save)
        except HostError as error:
            raise HTTPException(status_code=409, detail=error.message) from None

    @app.post("/api/reminders/{reminder_id}/cancel")
    async def cancel_reminder_route(reminder_id: str, request: Request) -> dict[str, Any]:
        require_origin_only(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            rem = cancel_reminder(
                engine,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                reminder_id=reminder_id,
                now=clock(),
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc
        return {"reminder_id": rem.reminder_id, "state": rem.state}

    @app.get("/api/life-records")
    async def list_life_records_route(request: Request) -> dict[str, Any]:
        principal = authenticate_request(request, sessions)
        goal_items = list_goals(engine, tenant_id=principal.tenant_id, user_id=principal.user_id)
        routine_items = list_routines(
            engine, tenant_id=principal.tenant_id, user_id=principal.user_id
        )
        checkins = list_habit_checkins(
            engine, tenant_id=principal.tenant_id, user_id=principal.user_id
        )
        return {
            "goals": [
                {
                    "goal_id": g.goal_id,
                    "title": g.title,
                    "status": g.status,
                    "target_date": g.target_date,
                }
                for g in goal_items
            ],
            "routines": [
                {
                    "routine_id": r.routine_id,
                    "title": r.title,
                    "cadence": r.cadence,
                    "status": r.status,
                }
                for r in routine_items
            ],
            "checkins": [
                {
                    "checkin_id": c.checkin_id,
                    "routine_id": c.routine_id,
                    "local_date": c.local_date,
                    "status": c.status,
                }
                for c in checkins
            ],
        }

    @app.post("/api/goals")
    async def create_goal_route(request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            body = GoalCreateBody.model_validate(await request.json())
            goal = create_goal(
                engine,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                account_id=principal.account_id,
                title=body.title,
                target_date=body.target_date,
                now=clock(),
            )
        except (ValidationError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid goal payload.") from exc
        return {
            "goal_id": goal.goal_id,
            "title": goal.title,
            "status": goal.status,
            "target_date": goal.target_date,
        }

    @app.post("/api/routines")
    async def create_routine_route(request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            body = RoutineCreateBody.model_validate(await request.json())
            routine = create_routine(
                engine,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                account_id=principal.account_id,
                title=body.title,
                cadence=body.cadence,
                now=clock(),
            )
        except (ValidationError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid routine payload.") from exc
        return {
            "routine_id": routine.routine_id,
            "title": routine.title,
            "cadence": routine.cadence,
            "status": routine.status,
        }

    @app.post("/api/routines/{routine_id}/checkin")
    async def habit_checkin_route(routine_id: str, request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            body = HabitCheckinBody.model_validate(await request.json())
            chk = record_habit_checkin(
                engine,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                routine_id=routine_id,
                local_date=body.local_date,
                status=body.status,
                note=body.note,
                now=clock(),
            )
        except (ValidationError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "checkin_id": chk.checkin_id,
            "routine_id": chk.routine_id,
            "local_date": chk.local_date,
            "status": chk.status,
        }

    @app.get("/api/activity")
    async def list_activity(request: Request) -> dict[str, Any]:
        principal = authenticate_request(request, sessions)
        with engine.connect() as conn:
            rows = conn.execute(
                select(
                    receipts.c.operation_id,
                    receipts.c.state,
                    receipts.c.reason,
                    receipts.c.next_step,
                    receipts.c.evidence_type,
                    receipts.c.target,
                    receipts.c.resource_version,
                    receipts.c.message,
                    receipts.c.created_at,
                )
                .where(
                    and_(
                        receipts.c.tenant_id == principal.tenant_id,
                        receipts.c.user_id == principal.user_id,
                    )
                )
                .order_by(receipts.c.created_at.desc())
                .limit(100)
            ).all()
        return {
            "activity": [
                {
                    "operation_id": r[0],
                    "state": r[1],
                    "reason": r[2],
                    "next_step": r[3],
                    "evidence_type": r[4],
                    "target": r[5],
                    "resource_version": r[6],
                    "message": r[7],
                    "created_at": r[8],
                }
                for r in rows
            ]
        }

    @app.get("/api/skills")
    async def list_skills(request: Request) -> dict[str, Any]:
        principal = authenticate_request(request, sessions)
        catalog_items = skill_store.list_for_user(
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            agent_id="life-agent",
        )
        seen_ids = {item["id"] for item in catalog_items}
        admin_items = [
            {
                "id": s.manifest.id,
                "name": s.manifest.name or s.manifest.id.replace("-", " ").title(),
                "description": s.manifest.description,
                "version": s.manifest.version,
                "enabled_for_agents": sorted(s.enabled_for_agents),
                "helpers_enabled": s.helpers_enabled,
                "permissions_granted": 0,
                "workflows": list(s.capabilities.workflows.keys()),
            }
            for s in skill_mgr.list_installed()
            if s.manifest.id not in seen_ids
        ]
        return {"skills": [*catalog_items, *admin_items]}

    @app.post("/api/skills/{skill_id}/enable")
    async def enable_catalog_skill(skill_id: str, request: Request) -> dict[str, Any]:
        require_origin_only(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            item = skill_store.set_enabled(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                agent_id="life-agent",
                skill_id=skill_id,
                enabled=True,
                now=clock(),
            )
        except (ValueError, SkillValidationError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return item

    @app.post("/api/skills/install")
    async def install_skill(request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        require_admin(principal)
        try:
            body = SkillInstallBody.model_validate(await request.json())
            installed = skill_mgr.install(Path(body.path))
        except (ValidationError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid install payload.") from exc
        except PermissionDeniedError as exc:
            raise HTTPException(status_code=403, detail=exc.message) from exc
        except SkillValidationError as exc:
            raise HTTPException(status_code=400, detail=exc.message) from exc
        return {
            "id": installed.manifest.id,
            "version": installed.manifest.version,
            "helpers_enabled": installed.helpers_enabled,
            "permissions_granted": 0,
        }

    @app.post("/api/skills/{skill_id}/assign")
    async def assign_skill(skill_id: str, request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        require_admin(principal)
        try:
            body = SkillAssignBody.model_validate(await request.json())
            updated = skill_mgr.enable_for_agent(skill_id, body.agent_id)
        except (ValidationError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid assign payload.") from exc
        except SkillValidationError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc
        return {
            "id": updated.manifest.id,
            "enabled_for_agents": sorted(updated.enabled_for_agents),
            "permissions_granted": 0,
        }

    @app.post("/api/skills/{skill_id}/disable")
    async def disable_skill(skill_id: str, request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        if skill_store.has_skill(skill_id):
            return skill_store.set_enabled(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                agent_id="life-agent",
                skill_id=skill_id,
                enabled=False,
                now=clock(),
            )
        require_admin(principal)
        try:
            body = SkillAssignBody.model_validate(await request.json())
        except (ValidationError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid disable payload.") from exc
        updated = skill_mgr.disable_for_agent(skill_id, body.agent_id)
        return {
            "id": skill_id,
            "enabled_for_agents": sorted(updated.enabled_for_agents) if updated else [],
        }

    @app.post("/api/skills/{skill_id}/update")
    async def update_skill(skill_id: str, request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        require_admin(principal)
        try:
            body = SkillUpdateBody.model_validate(await request.json())
            swapped = skill_mgr.stage_update(skill_id, Path(body.path))
        except (ValidationError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid update payload.") from exc
        except PermissionDeniedError as exc:
            raise HTTPException(status_code=403, detail=exc.message) from exc
        except SkillValidationError as exc:
            raise HTTPException(status_code=400, detail=exc.message) from exc
        return {"id": swapped.manifest.id, "version": swapped.manifest.version}

    @app.delete("/api/skills/{skill_id}")
    async def remove_skill(skill_id: str, request: Request) -> dict[str, Any]:
        require_origin_only(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        require_admin(principal)
        removed = skill_mgr.remove(skill_id)
        return {"id": skill_id, "removed": removed, "user_records_preserved": True}

    @app.get("/api/memory")
    async def list_memory_route(request: Request) -> dict[str, Any]:
        principal = authenticate_request(request, sessions)
        records = mem_svc.list_records(tenant_id=principal.tenant_id, user_id=principal.user_id)
        pending = mem_svc.list_pending(tenant_id=principal.tenant_id, user_id=principal.user_id)
        return {
            "memory_mode": memory_mode,
            "records": [
                {
                    "record_id": r.record_id,
                    "owner_agent_id": r.owner_agent_id,
                    "shared_with_agents": sorted(r.shared_with_agents),
                    "text": r.text,
                    "revision": r.revision,
                    "source": r.source,
                    "owner_locked": r.owner_locked,
                    "updated_at": r.updated_at,
                }
                for r in records
            ],
            "pending": [
                {
                    "suggestion_id": s.suggestion_id,
                    "owner_agent_id": s.owner_agent_id,
                    "proposed_shared_with": sorted(s.proposed_shared_with),
                    "text": s.text,
                    "source": s.source,
                    "expires_at": s.expires_at,
                }
                for s in pending
            ],
        }

    @app.post("/api/memory")
    async def create_memory_route(request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            body = MemoryCreateBody.model_validate(await request.json())
            now = clock()
            sug = mem_svc.propose(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                owner_agent_id="life-agent",
                text=body.text,
                source="user",
                now=now,
                shared_with_agents=frozenset(
                    a.strip() for a in body.shared_with_agents if a.strip()
                ),
            )
            rec = mem_svc.confirm(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                suggestion_id=sug.suggestion_id,
                now=now,
                owner_locked=body.owner_locked,
            )
        except (ValidationError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid memory payload.") from exc
        except PermissionDeniedError as exc:
            raise HTTPException(status_code=400, detail=exc.message) from exc
        except MemoryBackendError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {
            "record_id": rec.record_id,
            "revision": rec.revision,
            "text": rec.text,
            "owner_locked": rec.owner_locked,
        }

    @app.post("/api/memory/suggestions/{suggestion_id}/confirm")
    async def confirm_memory_suggestion_route(
        suggestion_id: str, request: Request
    ) -> dict[str, Any]:
        require_origin_only(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            rec = mem_svc.confirm(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                suggestion_id=suggestion_id,
                now=clock(),
                owner_locked=True,
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc
        except HostError as exc:
            raise HTTPException(status_code=409, detail=exc.message) from exc
        except MemoryBackendError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {"record_id": rec.record_id, "revision": rec.revision}

    @app.post("/api/memory/suggestions/{suggestion_id}/discard")
    async def discard_memory_suggestion_route(
        suggestion_id: str, request: Request
    ) -> dict[str, Any]:
        require_origin_only(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            mem_svc.discard(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                suggestion_id=suggestion_id,
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc
        except HostError as exc:
            raise HTTPException(status_code=409, detail=exc.message) from exc
        return {"suggestion_id": suggestion_id, "status": "discarded"}

    @app.put("/api/memory/{record_id}")
    async def revise_memory_route(record_id: str, request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            body = MemoryReviseBody.model_validate(await request.json())
            updated = mem_svc.revise(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                record_id=record_id,
                expected_revision=body.expected_revision,
                new_text=body.new_text,
                actor="user",
                now=clock(),
            )
        except (ValidationError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid memory revision.") from exc
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc
        except PermissionDeniedError as exc:
            raise HTTPException(status_code=400, detail=exc.message) from exc
        except HostError as exc:
            raise HTTPException(status_code=409, detail=exc.message) from exc
        except MemoryBackendError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {"record_id": updated.record_id, "revision": updated.revision, "text": updated.text}

    @app.post("/api/memory/{record_id}/grant-share")
    async def grant_memory_share_route(record_id: str, request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            body = MemoryRevokeShareBody.model_validate(await request.json())
            updated = mem_svc.grant_share(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                record_id=record_id,
                target_agent_id=body.target_agent_id,
                now=clock(),
            )
        except (ValidationError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid share payload.") from exc
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc
        except MemoryBackendError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {
            "record_id": updated.record_id,
            "shared_with_agents": sorted(updated.shared_with_agents),
        }

    @app.post("/api/memory/{record_id}/revoke-share")
    async def revoke_memory_share_route(record_id: str, request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            body = MemoryRevokeShareBody.model_validate(await request.json())
            updated = mem_svc.revoke_share(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                record_id=record_id,
                target_agent_id=body.target_agent_id,
                now=clock(),
            )
        except (ValidationError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid revoke payload.") from exc
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc
        except MemoryBackendError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {
            "record_id": updated.record_id,
            "shared_with_agents": sorted(updated.shared_with_agents),
        }

    @app.delete("/api/memory/{record_id}")
    async def delete_memory_route(record_id: str, request: Request) -> dict[str, Any]:
        require_origin_only(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            mem_svc.forget(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                record_id=record_id,
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc
        except MemoryBackendError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {"record_id": record_id, "deleted": True}

    @app.get("/api/mcp/connectors")
    async def list_mcp_connectors(request: Request) -> dict[str, Any]:
        principal = authenticate_request(request, sessions)
        connectors = mcp_mgr.list_catalog()
        for item in connectors:
            spec = WORKSPACE_SERVICES.get(item["connector_id"])
            if spec is None:
                continue
            item.update(
                {
                    "auth_mode": "oauth_web",
                    "requested_scopes": list(spec.scopes),
                    "connect_available": workspace is not None,
                    "setup_hint": "Connect with Google. Read access only. "
                    "Approval-protected data may be omitted. Disconnect disables this service "
                    "in Agent Platform; Google account consent stays active."
                    if workspace
                    else "Google sign-in is not configured on this host yet.",
                }
            )
            if workspace:
                item.update(
                    workspace.status(principal.tenant_id, principal.user_id, spec.connector_id)
                )
        return {"connectors": connectors}

    @app.post("/api/mcp/connectors/{connector_id}/disconnect")
    async def disconnect_mcp_connector(connector_id: str, request: Request) -> dict[str, Any]:
        require_origin_only(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        if connector_id in WORKSPACE_SERVICES:
            if workspace is None:
                raise HTTPException(status_code=503, detail="Google sign-in is not configured.")
            if not workspace.disable(principal.tenant_id, principal.user_id, connector_id):
                raise HTTPException(status_code=404, detail="Service is not enabled.")
            return {"connector_id": connector_id, "status": "disconnected"}
        require_admin(principal)
        removed = mcp_mgr.disconnect(connector_id)
        if not removed:
            raise HTTPException(status_code=404, detail="MCP connector not found.")
        return {"connector_id": connector_id, "status": "disconnected"}

    @app.post("/api/mcp/connectors/{connector_id}/read/{tool_name}")
    async def read_workspace_tool(
        connector_id: str, tool_name: str, request: Request
    ) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        if workspace is None or connector_id not in WORKSPACE_SERVICES:
            raise HTTPException(status_code=404, detail="Google service is unavailable.")
        if tool_name not in WORKSPACE_SERVICES[connector_id].read_tools:
            raise HTTPException(status_code=403, detail="This action is not enabled.")
        try:
            arguments = await request.json()
            if not isinstance(arguments, dict) or len(json.dumps(arguments)) > 32000:
                raise ValueError
        except ValueError, json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid tool arguments.") from None
        try:
            return await workspace.read(
                principal.tenant_id, principal.user_id, connector_id, tool_name, arguments
            )
        except WorkspaceMcpError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None

    @app.post("/api/connections/google/disconnect")
    async def disconnect_google_account(request: Request) -> dict[str, bool]:
        require_origin_only(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        if workspace is None or google_connections is None:
            raise HTTPException(status_code=503, detail="Google sign-in is not configured.")
        try:
            await run_in_threadpool(
                google_connections.disconnect,
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
            )
        except ConnectionServiceError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        for connector_id in WORKSPACE_SERVICES:
            workspace.disable(principal.tenant_id, principal.user_id, connector_id)
        return {"disconnected": True}

    @app.get("/api/presets")
    async def list_presets(request: Request) -> dict[str, Any]:
        principal = authenticate_request(request, sessions)
        active = preset_store.get(
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            agent_id="life-agent",
        )
        return {
            "active": {"preset_id": active.preset_id, "tone": active.tone},
            "available": [
                {
                    "preset_id": p.preset_id,
                    "label": p.label,
                    "description": p.description,
                    "allowed_tones": list(p.allowed_tones),
                }
                for p in CURATED_PRESETS.values()
            ],
        }

    @app.put("/api/presets/{agent_id}")
    async def update_preset(agent_id: str, request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            body = PresetUpdateBody.model_validate(await request.json())
            saved = preset_store.set(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                agent_id=agent_id,
                preset_id=body.preset_id,
                tone=body.tone,
            )
        except (ValidationError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=400, detail="Only curated preset_id and allowed tone accepted."
            ) from exc
        return {
            "agent_id": agent_id,
            "preset_id": saved.preset_id,
            "tone": saved.tone,
            "permissions_changed": False,
        }

    return app


def assert_loopback_host(host: str) -> str:
    """Enforce default loopback-only binding (`127.0.0.1` or `::1`)."""
    if host not in {"127.0.0.1", "::1"}:
        raise ValueError(f"Refusing non-loopback bind host by default: {host!r}")
    return host
