"""FastAPI application bound to loopback (`127.0.0.1`) with auth, CSRF, SSE, and UI shell."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Engine, and_, select

from agent_platform.adapters.livekit.session import VoiceConsent
from agent_platform.adapters.livekit.token import (
    VoiceConfigError,
    is_voice_configured,
    mint_voice_token,
)
from agent_platform.adapters.models.google_genai import ModelProviderError
from agent_platform.adapters.models.policy_guard import ModelDisclosureError
from agent_platform.agents.life_agent.agent import TaskModel
from agent_platform.host.api.auth import (
    SESSION_COOKIE_NAME,
    SessionStore,
    authenticate_request,
    require_admin,
    require_json_and_origin,
    require_origin_only,
)
from agent_platform.host.api.events import EventLog, format_sse
from agent_platform.host.api.presets import CURATED_PRESETS, PresetId, PresetStore, ToneMode
from agent_platform.host.approvals.service import ApprovalDecision, cancel_operation
from agent_platform.host.errors import HostError, NotFoundError, PermissionDeniedError
from agent_platform.host.mcp.registry import McpRegistry
from agent_platform.host.memory.fake import MemoryProvider
from agent_platform.host.memory.service import (
    DeletionJournal,
    FakeMemoryBackend,
    HostMemoryService,
    MemoryBackendError,
)
from agent_platform.host.runtime import resume_life_agent_approval, run_life_agent_request
from agent_platform.host.skills.loader import SkillManager, SkillValidationError
from agent_platform.host.storage.schema import approvals, operations, receipts
from agent_platform.host.tools.tasks import list_tasks
from agent_platform.shared.contracts import ClientInput, HostContext, SafeError, bind_host_request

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
    notifications_configured: bool = False,
    voice_configured: bool | None = None,
    configured_providers: tuple[str, ...] = (),
) -> FastAPI:
    """Create the local-first FastAPI host application."""
    app = FastAPI(title="Agent Platform Host", version="0.1.0", docs_url=None, redoc_url=None)
    skill_mgr = skills or SkillManager(allowlist={})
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
        authenticate_request(request, sessions)
        return {
            "model_name": model_name,
            "privacy_policy": privacy_policy,
            "memory_mode": memory_mode,
            "notifications_configured": notifications_configured,
            "voice_configured": (
                is_voice_configured() if voice_configured is None else voice_configured
            ),
            "configured_providers": list(configured_providers),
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
        authenticate_request(request, sessions)
        try:
            from googleapiclient.discovery import build

            from agent_platform.adapters.calendar.google_calendar_auth import (
                load_google_calendar_credentials,
            )
            from agent_platform.adapters.calendar.google_calendar_mcp import list_events_impl

            creds = load_google_calendar_credentials()
        except Exception:
            return {"connected": False, "date": date, "timezone": timezone, "events": []}
        try:
            service = build("calendar", "v3", credentials=creds, cache_discovery=False)
            payload = json.loads(list_events_impl(service, local_date=date, timezone=timezone))
            return {
                "connected": True,
                "date": payload["date"],
                "timezone": payload["timezone"],
                "events": payload["events"],
            }
        except Exception:
            return {"connected": True, "date": date, "timezone": timezone, "events": []}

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
            samesite="strict",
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
            outcome = run_life_agent_request(
                engine=engine,
                checkpoints_path=checkpoints_path,
                request=host_req,
                model=model,
                memory=memory,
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
                "result": outcome.result.model_dump(mode="json"),
            },
        )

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
                model=model,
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
                    "version": t.version,
                }
                for t in saved
            ]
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
        authenticate_request(request, sessions)
        return {
            "skills": [
                {
                    "id": s.manifest.id,
                    "version": s.manifest.version,
                    "enabled_for_agents": sorted(s.enabled_for_agents),
                    "helpers_enabled": s.helpers_enabled,
                    "workflows": list(s.capabilities.workflows.keys()),
                }
                for s in skill_mgr.list_installed()
            ]
        }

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
        authenticate_request(request, sessions)
        return {"connectors": mcp_mgr.list_catalog()}

    @app.post("/api/mcp/connectors/{connector_id}/disconnect")
    async def disconnect_mcp_connector(connector_id: str, request: Request) -> dict[str, Any]:
        require_origin_only(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        require_admin(principal)
        removed = mcp_mgr.disconnect(connector_id)
        if not removed:
            raise HTTPException(status_code=404, detail="MCP connector not found.")
        return {"connector_id": connector_id, "status": "disconnected"}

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
