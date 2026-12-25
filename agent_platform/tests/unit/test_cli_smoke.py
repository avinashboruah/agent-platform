"""Offline smoke tests for the CLI entry point."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from agent_platform import __version__
from agent_platform.__main__ import main


def test_cli_help_exits_cleanly() -> None:
    """Running with --help prints usage and exits with code 0."""
    result = subprocess.run(
        [sys.executable, "-m", "agent_platform", "--help"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "Agent Platform standalone CLI" in result.stdout


def test_cli_version_matches_package() -> None:
    """Running with --version outputs the package version."""
    result = subprocess.run(
        [sys.executable, "-m", "agent_platform", "--version"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert __version__ in result.stdout


def test_cli_default_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    """Invoking main with no arguments prints help instead of failing."""
    assert main([]) == 0
    captured = capsys.readouterr()
    assert "usage:" in captured.out


def test_cli_request_preview_returns_proposal() -> None:
    """The CLI request command returns a valid preview proposal with no receipts."""
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "agent_platform",
            "request",
            "--text",
            "Start the job application",
            "--request-key",
            "cli-req-1",
            "--timezone",
            "Asia/Kolkata",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["status"] == "completed"
    assert payload["receipts"] == []
    assert len(payload["proposals"]) == 1


def test_cli_request_invalid_timezone_returns_safe_error() -> None:
    """Invalid input exits with code 1 and prints a sanitized error with request_id."""
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "agent_platform",
            "request",
            "--text",
            "Start the job application",
            "--request-key",
            "cli-req-2",
            "--timezone",
            "Invalid/Zone",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["code"] == "invalid_request"
    assert payload["request_id"].startswith("req_")
    assert "Traceback" not in result.stdout
    assert "Traceback" not in result.stderr


def test_cli_blocked_execution_signals_failure() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "agent_platform",
            "request",
            "--text",
            "Write a draft",
            "--timezone",
            "UTC",
            "--request-key",
            "blocked-1",
            "--mode",
            "execute",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["status"] == "failed"
    assert payload["receipts"][0]["state"] == "blocked"


def test_cli_oversized_serialized_proposal_is_a_safe_error() -> None:
    # Short enough for ClientInput, but JSON escapes each control character.
    text = "synthetic-private-title" + "\x01" * 11_000
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "agent_platform",
            "request",
            "--text",
            text,
            "--timezone",
            "UTC",
            "--request-key",
            "size-1",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["code"] == "invalid_request"
    assert payload["request_id"].startswith("req_")
    assert "synthetic-private-title" not in result.stdout
