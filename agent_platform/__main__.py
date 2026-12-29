"""Standalone CLI entry point for Agent Platform (Phase 1A–1D)."""

from __future__ import annotations

import argparse
import json
import os
import secrets
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError

from agent_platform import __version__
from agent_platform.adapters.cli.app import build_local_context, submit_request
from agent_platform.host.connections.contracts import ConnectionServiceError
from agent_platform.host.errors import HostError
from agent_platform.host.permissions.policy import seed_local_task_policy
from agent_platform.host.runtime import resume_life_agent_approval, run_life_agent_request
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.tools.tasks import list_tasks
from agent_platform.shared.contracts import (
    ClientInput,
    SafeError,
    bind_host_request,
    build_validation_error,
)


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level CLI parser."""
    parser = argparse.ArgumentParser(
        prog="agent_platform",
        description="Agent Platform standalone CLI (Life Agent MVP).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command")

    # Phase 1B stateless preview command (kept intact for contract tests).
    request_parser = subparsers.add_parser(
        "request",
        help="Validate a request and return a stateless preview proposal.",
    )
    request_parser.add_argument("--text", required=True, help="User request text.")
    request_parser.add_argument("--request-key", required=True, help="Client idempotency key.")
    request_parser.add_argument("--timezone", required=True, help="IANA timezone name.")
    request_parser.add_argument("--mode", default="preview", help="preview (default) or execute.")

    # Phase 1D persistent demo commands using local host.db + checkpoints.db.
    run_parser = subparsers.add_parser(
        "run",
        help="Run Life Agent via LangGraph against a local data directory.",
    )
    run_parser.add_argument("--data-dir", required=True, type=Path, help="Local state directory.")
    run_parser.add_argument("--text", required=True, help="User request text.")
    run_parser.add_argument("--request-key", required=True, help="Client idempotency key.")
    run_parser.add_argument("--timezone", required=True, help="IANA timezone name.")
    run_parser.add_argument("--mode", default="execute", help="execute (default) or preview.")

    approve_parser = subparsers.add_parser(
        "approve",
        help="Approve or decline a pending operation and resume its workflow.",
    )
    approve_parser.add_argument(
        "--data-dir", required=True, type=Path, help="Local state directory."
    )
    approve_parser.add_argument("--approval-id", required=True, help="Pending approval ticket ID.")
    approve_parser.add_argument("--revision", required=True, type=int, help="Expected revision.")
    approve_parser.add_argument(
        "--decision",
        required=True,
        choices=["approve", "decline"],
        help="Explicit user decision.",
    )

    tasks_parser = subparsers.add_parser(
        "tasks",
        help="List saved local tasks for the standalone user.",
    )
    tasks_parser.add_argument("--data-dir", required=True, type=Path, help="Local state directory.")

    serve_parser = subparsers.add_parser(
        "serve",
        help="Start the local loopback-only FastAPI host and web UI.",
    )
    serve_parser.add_argument("--data-dir", required=True, type=Path, help="Local state directory.")
    serve_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Loopback host to bind (default: 127.0.0.1).",
    )
    serve_parser.add_argument(
        "--port",
        default=8000,
        type=int,
        help="Port to bind (default: 8000).",
    )
    serve_parser.add_argument(
        "--token-env",
        default="AGENT_PLATFORM_ACCESS_TOKEN",
        help="Environment variable containing the login token (generated if unset).",
    )
    serve_parser.add_argument(
        "--provider",
        choices=["auto", "scripted", "google"],
        default="auto",
        help="Task model provider (default: auto).",
    )
    serve_parser.add_argument(
        "--model",
        default=None,
        help="Optional model name override (defaults to GEMINI_MODEL or gemini-3.5-flash-lite).",
    )
    serve_parser.add_argument(
        "--allow-cloud",
        action="store_true",
        help="Explicitly allow sending web requests to a configured cloud LLM provider.",
    )
    serve_parser.add_argument(
        "--memory",
        choices=["fake", "mem0"],
        default=None,
        help="Memory backend (default: AGENT_PLATFORM_MEMORY or fake).",
    )
    serve_parser.add_argument(
        "--allowed-origin",
        action="append",
        default=[],
        help="Extra exact origin allowed for CSRF checks (e.g. https://laptop.ts.net).",
    )
    return parser


def _prepare_local_storage(data_dir: Path) -> tuple[Path, Path]:
    host_db = data_dir / "host.db"
    checkpoints_db = data_dir / "checkpoints.db"
    upgrade_schema(host_db)
    return host_db, checkpoints_db


def _handle_run(args: argparse.Namespace) -> int:
    request_id = f"req_{uuid4().hex}"
    context = build_local_context()
    try:
        client_input = ClientInput(
            text=args.text,
            request_key=args.request_key,
            timezone=args.timezone,
            mode=args.mode,
        )
        host_request = bind_host_request(client_input, context, request_id=request_id)
    except (ValidationError, ValueError) as exc:
        print(build_validation_error(request_id, exc).model_dump_json())
        return 1

    is_new_db = not (args.data_dir / "host.db").exists()
    host_db, checkpoints_db = _prepare_local_storage(args.data_dir)
    engine = create_host_engine(host_db)
    try:
        if is_new_db:
            with engine.begin() as conn:
                seed_local_task_policy(
                    conn,
                    tenant_id=context.tenant_id,
                    user_id=context.user_id,
                    agent_id=context.agent_id,
                    account_id=context.account_id,
                    now=datetime.now(UTC),
                )
        outcome = run_life_agent_request(
            engine=engine,
            checkpoints_path=checkpoints_db,
            request=host_request,
        )
        payload = {
            "approval_id": outcome.approval_id,
            "revision": outcome.revision,
            "replayed": outcome.replayed,
            "result": outcome.result.model_dump(mode="json"),
        }
        print(json.dumps(payload))
        return 0
    except HostError as exc:
        print(
            SafeError(request_id=request_id, code=exc.code, message=exc.message).model_dump_json()
        )
        return 1
    finally:
        engine.dispose()


def _handle_approve(args: argparse.Namespace) -> int:
    request_id = f"req_{uuid4().hex}"
    context = build_local_context()
    host_db, checkpoints_db = _prepare_local_storage(args.data_dir)
    engine = create_host_engine(host_db)
    try:
        outcome = resume_life_agent_approval(
            engine=engine,
            checkpoints_path=checkpoints_db,
            tenant_id=context.tenant_id,
            user_id=context.user_id,
            actor_id=context.actor_id,
            agent_id=context.agent_id,
            approval_id=args.approval_id,
            expected_revision=args.revision,
            decision=args.decision,
        )
        print(
            json.dumps(
                {
                    "approval_id": outcome.approval_id,
                    "revision": outcome.revision,
                    "result": outcome.result.model_dump(mode="json"),
                }
            )
        )
        return 0
    except HostError as exc:
        print(
            SafeError(request_id=request_id, code=exc.code, message=exc.message).model_dump_json()
        )
        return 1
    finally:
        engine.dispose()


def _handle_tasks(args: argparse.Namespace) -> int:
    context = build_local_context()
    host_db, _ = _prepare_local_storage(args.data_dir)
    engine = create_host_engine(host_db)
    try:
        saved = list_tasks(
            engine,
            tenant_id=context.tenant_id,
            user_id=context.user_id,
            account_id=context.account_id,
        )
        print(
            json.dumps(
                {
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
            )
        )
        return 0
    finally:
        engine.dispose()


def _handle_serve(args: argparse.Namespace) -> int:
    from typing import Literal

    import uvicorn

    from agent_platform.adapters.models.google_genai import (
        DEFAULT_GEMINI_MODEL,
        GoogleGenAIModel,
        ModelProviderError,
    )
    from agent_platform.agents.life_agent.agent import TaskModel
    from agent_platform.host.api.app import assert_loopback_host, create_app
    from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
    from agent_platform.host.config import load_dotenv_file
    from agent_platform.host.memory.fake import MemoryProvider
    from agent_platform.host.memory.mem0_backend import (
        HostMemoryRecallAdapter,
        Mem0QdrantBackend,
    )
    from agent_platform.host.memory.service import (
        DeletionJournal,
        FakeMemoryBackend,
        HostMemoryService,
        MemoryBackendError,
    )

    load_dotenv_file(Path(".env"))

    try:
        host = assert_loopback_host(args.host)
    except ValueError as exc:
        print(str(exc))
        return 1

    allow_cloud = bool(
        args.allow_cloud
        or os.environ.get("AGENT_PLATFORM_ALLOW_CLOUD", "").strip().lower() in {"1", "true", "yes"}
    )
    has_google_key = bool(os.environ.get("GOOGLE_API_KEY", "").strip())
    model_name = args.model or os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
    selected_model: TaskModel | None = None
    privacy_policy: Literal["local_only", "cloud_allowed"] = "local_only"

    if args.provider == "google" or (args.provider == "auto" and has_google_key and allow_cloud):
        if not allow_cloud:
            print("Refusing cloud provider without --allow-cloud or AGENT_PLATFORM_ALLOW_CLOUD=1.")
            return 1
        try:
            selected_model = GoogleGenAIModel(model_name=model_name)
        except ModelProviderError as exc:
            print(str(exc))
            return 1
        privacy_policy = "cloud_allowed"
        print(f"Task model: Google Gemini ({model_name}) [cloud_allowed]", flush=True)
    elif args.provider == "auto" and has_google_key and not allow_cloud:
        print(
            "GOOGLE_API_KEY detected, staying offline (local_only). "
            "Pass --allow-cloud or set AGENT_PLATFORM_ALLOW_CLOUD=1 to enable Gemini.",
            flush=True,
        )
    else:
        print("Task model: scripted offline mode [local_only]", flush=True)

    env_token = (
        os.environ.get(args.token_env, "").strip()
        or os.environ.get("AGENT_PLATFORM_TOKEN", "").strip()
    )
    token = env_token or secrets.token_urlsafe(24)

    host_db, checkpoints_db = _prepare_local_storage(args.data_dir)
    engine = create_host_engine(host_db)
    context = build_local_context()
    try:
        # Insert missing defaults after upgrades; never overwrite saved choices.
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id=context.tenant_id,
                user_id=context.user_id,
                agent_id=context.agent_id,
                account_id=context.account_id,
                now=datetime.now(UTC),
            )
        sessions = SessionStore(
            access_tokens={
                token: AuthenticatedPrincipal(
                    tenant_id=context.tenant_id,
                    user_id=context.user_id,
                    actor_id=context.actor_id,
                    account_id=context.account_id,
                    session_id="web-local",
                    is_admin=True,
                )
            }
        )
        allowed = {
            f"http://127.0.0.1:{args.port}",
            f"http://localhost:{args.port}",
        }
        for raw_origin in args.allowed_origin:
            origin = raw_origin.strip().rstrip("/")
            if not origin:
                continue
            if not origin.startswith("https://") and not origin.startswith(
                ("http://127.0.0.1", "http://localhost")
            ):
                print(f"Refusing insecure non-loopback origin (use https://): {origin!r}")
                return 1
            allowed.add(origin)
        allowed_origins = frozenset(allowed)
        memory_mode = (
            args.memory or os.environ.get("AGENT_PLATFORM_MEMORY", "").strip().lower() or "fake"
        )
        selected_memory: MemoryProvider | None = None
        journal = DeletionJournal(args.data_dir / "deletion_journal.json")
        if memory_mode == "mem0":
            try:
                mem0_backend = Mem0QdrantBackend(
                    data_dir=args.data_dir,
                    allow_cloud_embeddings=allow_cloud,
                )
                mem_service = HostMemoryService(
                    backend=mem0_backend,
                    journal=journal,
                    engine=engine,
                )
                selected_memory = HostMemoryRecallAdapter(mem_service)
                print(
                    f"Memory backend: Mem0 + Qdrant ({args.data_dir / 'qdrant'})",
                    flush=True,
                )
            except MemoryBackendError as exc:
                print(f"Memory backend degraded (continuing without Mem0): {exc}", flush=True)
                mem_service = HostMemoryService(
                    backend=FakeMemoryBackend(),
                    journal=journal,
                    engine=engine,
                )
                selected_memory = HostMemoryRecallAdapter(mem_service)
        else:
            mem_service = HostMemoryService(
                backend=FakeMemoryBackend(),
                journal=journal,
                engine=engine,
            )
            selected_memory = HostMemoryRecallAdapter(mem_service)

        active_model_label = (
            f"Google Gemini ({model_name})" if selected_model is not None else "scripted (offline)"
        )
        from agent_platform.adapters.notifications.apprise_adapter import (
            AppriseNotificationProvider,
        )
        from agent_platform.host.permissions.policy import seed_notification_policy
        from agent_platform.host.scheduler.service import NotificationOwner, ReminderDeliveryService

        # A configured local destination is the owner's opt-in to reminder delivery.
        # It is never reused for another authenticated user or agent.
        notifier = AppriseNotificationProvider(
            url=os.environ.get("APPRISE_URL", "").strip() or None
        )
        notification_status = notifier.configuration_status()
        notification_service = None
        if notification_status == "configured":
            with engine.begin() as conn:
                seed_notification_policy(
                    conn,
                    tenant_id=context.tenant_id,
                    user_id=context.user_id,
                    account_id=context.account_id,
                    agent_id=context.agent_id,
                    now=datetime.now(UTC),
                )
            notification_service = ReminderDeliveryService(
                engine=engine,
                scheduler_path=args.data_dir / "scheduler.db",
                owner=NotificationOwner(
                    context.tenant_id,
                    context.user_id,
                    context.account_id,
                    context.agent_id,
                ),
                notifier=notifier,
            )
        print(f"Notifications: {notification_status}", flush=True)
        configured_providers = tuple(
            name
            for name, env_var in (
                ("google", "GOOGLE_API_KEY"),
                ("openai", "OPENAI_API_KEY"),
                ("anthropic", "ANTHROPIC_API_KEY"),
                ("ollama", "OLLAMA_BASE_URL"),
            )
            if os.environ.get(env_var, "").strip()
        )
        from agent_platform.host.connections.google_oauth import (
            build_google_connection_service,
        )
        from agent_platform.host.mcp.registry import McpRegistry

        mcp_registry = McpRegistry()
        try:
            google_connections = build_google_connection_service(engine)
        except ConnectionServiceError as exc:
            google_connections = None
            print(f"Google Calendar connection disabled: {exc}", flush=True)

        app = create_app(
            engine=engine,
            checkpoints_path=checkpoints_db,
            sessions=sessions,
            allowed_origins=allowed_origins,
            model=selected_model,
            memory=selected_memory,
            memory_service=mem_service,
            mcp_registry=mcp_registry,
            privacy_policy=privacy_policy,
            model_name=active_model_label,
            memory_mode=memory_mode if memory_mode == "mem0" else "fake",
            notification_service=notification_service,
            configured_providers=configured_providers,
            google_connections=google_connections,
        )
        url_host = f"[{host}]" if ":" in host else host
        print(f"Life Agent UI: http://{url_host}:{args.port}", flush=True)
        if not env_token:
            print(f"Access token (paste in UI login box): {token}", flush=True)
        # OAuth callback URLs carry short-lived code/state query parameters.
        # Keep them out of the CLI's access logs.
        uvicorn.run(app, host=host, port=args.port, access_log=False)
        return 0
    finally:
        engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "request":
        payload = {
            "version": "1",
            "text": args.text,
            "request_key": args.request_key,
            "timezone": args.timezone,
            "mode": args.mode,
        }
        outcome = submit_request(payload, build_local_context())
        print(outcome.model_dump_json())
        if isinstance(outcome, SafeError) or outcome.status == "failed":
            return 1
        return 0
    if args.command == "run":
        return _handle_run(args)
    if args.command == "approve":
        return _handle_approve(args)
    if args.command == "tasks":
        return _handle_tasks(args)
    if args.command == "serve":
        return _handle_serve(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
