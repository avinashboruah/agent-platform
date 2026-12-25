"""Standalone CLI entry point for Agent Platform (Phase 1A–1D)."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError

from agent_platform import __version__
from agent_platform.adapters.cli.app import build_local_context, submit_request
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
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
