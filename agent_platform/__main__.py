"""Minimal standalone CLI entry point for Agent Platform."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from agent_platform import __version__
from agent_platform.adapters.cli.app import build_local_context, submit_request
from agent_platform.shared.contracts import SafeError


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
    request_parser = subparsers.add_parser(
        "request",
        help="Validate a request and return a preview proposal (no writes).",
    )
    request_parser.add_argument("--text", required=True, help="User request text.")
    request_parser.add_argument("--request-key", required=True, help="Client idempotency key.")
    request_parser.add_argument("--timezone", required=True, help="IANA timezone name.")
    request_parser.add_argument(
        "--mode",
        default="preview",
        help="Requested mode: preview (default) or execute.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command != "request":
        parser.print_help()
        return 0

    payload = {
        "version": "1",
        "text": args.text,
        "request_key": args.request_key,
        "timezone": args.timezone,
        "mode": args.mode,
    }
    outcome = submit_request(payload, build_local_context())
    print(outcome.model_dump_json())
    if isinstance(outcome, SafeError) or outcome.status != "completed":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
