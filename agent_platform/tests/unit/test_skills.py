"""Unit tests for Step 2 skill validation, trust pinning, zero permissions, and projection."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from agent_platform.host.errors import PermissionDeniedError
from agent_platform.host.permissions.policy import evaluate_policy
from agent_platform.host.skills.loader import (
    SkillManager,
    SkillValidationError,
    _collect_safe_files,
    compute_package_sha256,
    inspect_projected_file,
)
from agent_platform.host.skills.manifest import TrustEntry, validate_skill_slug
from agent_platform.host.storage.db import create_host_engine, upgrade_schema


def _write_synthetic_skill(
    root: Path,
    *,
    skill_id: str = "life-management",
    version: str = "1.0.0-beta.1",
    supported_hosts: list[str] | None = None,
    has_scripts: bool = False,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    manifest = {
        "id": skill_id,
        "version": version,
        "entry_point": "SKILL.md",
        "contract_version": "1.0",
        "supported_hosts": supported_hosts or ["agent-platform"],
        "has_scripts": has_scripts,
    }
    capabilities = {
        "contract_version": "1.0",
        "planning_schema_version": "0.1",
        "workflows": {
            "daily_planning": {
                "required_capabilities": [],
                "optional_capabilities": ["calendar.free_busy"],
                "fallback": "draft_from_supplied_context",
            }
        },
    }
    (root / "skill.json").write_text(json.dumps(manifest), encoding="utf-8")
    (root / "capabilities.json").write_text(json.dumps(capabilities), encoding="utf-8")
    (root / "SKILL.md").write_text(
        "# Synthetic Life Management\nPlan realistically.\n", encoding="utf-8"
    )
    if has_scripts:
        scripts = root / "scripts"
        scripts.mkdir()
        (scripts / "helper.py").write_text("raise SystemExit('must never run')\n", encoding="utf-8")
    return root


def test_trusted_skill_installs_with_zero_permissions_and_disabled_helpers(tmp_path: Path) -> None:
    """Installing and enabling a pinned skill grants zero permissions and disables scripts."""
    pkg = _write_synthetic_skill(tmp_path / "life-management", has_scripts=True)
    digest = compute_package_sha256(_collect_safe_files(pkg))
    manager = SkillManager(
        allowlist={
            "life-management": TrustEntry(
                skill_id="life-management",
                version="1.0.0-beta.1",
                package_sha256=digest,
                source="synthetic-test",
            )
        }
    )
    installed = manager.install(pkg)
    assert installed.helpers_enabled is False
    enabled = manager.enable_for_agent("life-management", "life-agent")
    assert enabled.helpers_enabled is False
    assert manager.get_for_agent("life-management", "life-agent") is not None

    # Confirm host.db policy stays default-deny after install + enable.
    db_path = tmp_path / "host.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    try:
        with engine.connect() as conn:
            assert (
                evaluate_policy(
                    conn,
                    tenant_id="local",
                    user_id="user-a",
                    agent_id="life-agent",
                    account_id="local",
                    tool_name="calendar.event.move",
                )
                == "deny"
            )
    finally:
        engine.dispose()

    manager.disable_for_agent("life-management", "life-agent")
    assert manager.get_for_agent("life-management", "life-agent") is None
    assert manager.remove("life-management") is True


def test_untrusted_or_tampered_skill_is_rejected(tmp_path: Path) -> None:
    """Integrity mismatch or missing allowlist entry prevents installation."""
    pkg = _write_synthetic_skill(tmp_path / "life-management")
    wrong_hash = "0" * 64
    manager = SkillManager(
        allowlist={
            "life-management": TrustEntry(
                skill_id="life-management",
                version="1.0.0-beta.1",
                package_sha256=wrong_hash,
                source="synthetic-test",
            )
        }
    )
    with pytest.raises(PermissionDeniedError):
        manager.install(pkg)


def test_symlink_dotfile_and_reserved_names_are_rejected(tmp_path: Path) -> None:
    """Unsafe files, symlinks, unsupported hosts, and Windows-reserved slugs are rejected."""
    pkg = _write_synthetic_skill(tmp_path / "life-management")
    outside = tmp_path / "secret.txt"
    outside.write_text("top-secret", encoding="utf-8")
    (pkg / "leak.txt").symlink_to(outside)

    manager = SkillManager(allowlist={})
    with pytest.raises(SkillValidationError, match="Symlink"):
        manager.install(pkg)

    pkg_dot = _write_synthetic_skill(tmp_path / "dot-skill")
    (pkg_dot / ".hidden").write_text("nope", encoding="utf-8")
    with pytest.raises(SkillValidationError, match="Disallowed"):
        manager.install(pkg_dot)

    pkg_host = _write_synthetic_skill(tmp_path / "other-host", supported_hosts=["other-host"])
    with pytest.raises(SkillValidationError, match="support for host"):
        manager.install(pkg_host)

    for bad_slug in ("nul", "CON", "com1", "../escape", "Bad_Slug"):
        with pytest.raises(ValueError):
            validate_skill_slug(bad_slug)


def test_projected_file_status_protects_user_edits(tmp_path: Path) -> None:
    """Canonical projection check distinguishes unmanaged, modified, pending, synced, symlink."""
    target = tmp_path / "SKILL.md"
    canonical_bytes = b"# v1\n"
    canonical_hash = hashlib.sha256(canonical_bytes).hexdigest()

    assert (
        inspect_projected_file(
            target_path=target,
            canonical_sha256=canonical_hash,
            manifest_sha256=None,
        )
        == "pending"
    )

    target.write_bytes(b"user-owned")
    assert (
        inspect_projected_file(
            target_path=target,
            canonical_sha256=canonical_hash,
            manifest_sha256=None,
        )
        == "unmanaged"
    )

    assert (
        inspect_projected_file(
            target_path=target,
            canonical_sha256=canonical_hash,
            manifest_sha256=canonical_hash,
        )
        == "modified"
    )

    target.write_bytes(canonical_bytes)
    assert (
        inspect_projected_file(
            target_path=target,
            canonical_sha256=canonical_hash,
            manifest_sha256=canonical_hash,
        )
        == "synced"
    )

    link = tmp_path / "link.md"
    link.symlink_to(target)
    assert (
        inspect_projected_file(
            target_path=link,
            canonical_sha256=canonical_hash,
            manifest_sha256=canonical_hash,
        )
        == "symlink"
    )
