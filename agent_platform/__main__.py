"""Minimal standalone CLI entry point for Agent Platform."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from agent_platform import __version__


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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    parser = build_parser()
    parser.parse_args(argv)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
