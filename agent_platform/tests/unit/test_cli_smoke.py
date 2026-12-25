"""Offline smoke tests for the Phase 1A CLI entry point."""

from __future__ import annotations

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
