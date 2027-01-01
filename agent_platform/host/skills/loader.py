"""Validated, trust-checked, zero-permission skill loader (helpers disabled in Step 2)."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from agent_platform.host.errors import HostError, PermissionDeniedError
from agent_platform.host.skills.manifest import (
    WINDOWS_RESERVED_RE,
    SkillCapabilities,
    SkillManifest,
    TrustEntry,
    validate_skill_slug,
)

MAX_DEPTH = 8
MAX_FILES_PER_SKILL = 50
MAX_FILE_BYTES = 512 * 1024
MAX_SKILL_BYTES = 2 * 1024 * 1024
UNSAFE_CHARS = set('<>:"|?*\x00')

ProjectionStatus = Literal["synced", "pending", "unmanaged", "modified", "symlink"]


class SkillValidationError(HostError):
    code = "skill_validation_failed"


@dataclass(frozen=True, slots=True)
class InstalledSkill:
    """Loaded skill metadata. Always grants zero tool permissions and disables scripts."""

    manifest: SkillManifest
    capabilities: SkillCapabilities
    package_sha256: str
    root: Path
    guidance_text: str
    helpers_enabled: bool = False
    enabled_for_agents: frozenset[str] = frozenset()


def _check_segment(segment: str) -> None:
    if not segment or segment in {".", ".."}:
        raise SkillValidationError(f"Unsafe path segment: {segment!r}")
    if segment.startswith(".") or segment.lower().endswith(".tmp") or segment == "node_modules":
        raise SkillValidationError(f"Disallowed file or directory: {segment!r}")
    if segment.endswith(".") or segment.endswith(" "):
        raise SkillValidationError(f"Trailing dot or space rejected: {segment!r}")
    if WINDOWS_RESERVED_RE.match(segment):
        raise SkillValidationError(f"Windows-reserved name rejected: {segment!r}")
    if any(ch in UNSAFE_CHARS or ord(ch) < 32 or ord(ch) == 127 for ch in segment):
        raise SkillValidationError(f"Unsafe character in segment: {segment!r}")


def _collect_safe_files(package_dir: Path) -> list[tuple[str, Path, bytes]]:
    """Walk a skill folder rejecting symlinks, special files, collisions, and oversized input."""
    if not package_dir.exists():
        raise SkillValidationError("Skill directory does not exist.")
    if package_dir.is_symlink() or not package_dir.is_dir():
        raise SkillValidationError("Skill root must be a real directory, not a symlink.")

    root_resolved = package_dir.resolve()
    files: list[tuple[str, Path, bytes]] = []
    seen_folded: set[str] = set()
    total_bytes = 0

    for dirpath, dirnames, filenames in os.walk(package_dir, followlinks=False):
        current = Path(dirpath)
        rel_dir = current.relative_to(package_dir)
        depth = 0 if str(rel_dir) == "." else len(rel_dir.parts)
        if depth > MAX_DEPTH:
            raise SkillValidationError("Skill directory exceeds maximum allowed depth.")

        for name in sorted(dirnames):
            _check_segment(name)
            candidate_dir = current / name
            st = candidate_dir.lstat()
            if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
                raise SkillValidationError(f"Symlink or special directory rejected: {name}")

        for name in sorted(filenames):
            _check_segment(name)
            candidate = current / name
            st = candidate.lstat()
            if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
                raise SkillValidationError(f"Symlink or non-regular file rejected: {name}")
            if st.st_size > MAX_FILE_BYTES:
                raise SkillValidationError(f"Skill file exceeds {MAX_FILE_BYTES} bytes: {name}")
            total_bytes += st.st_size
            if total_bytes > MAX_SKILL_BYTES:
                raise SkillValidationError(f"Skill exceeds {MAX_SKILL_BYTES} bytes total.")
            if len(files) >= MAX_FILES_PER_SKILL:
                raise SkillValidationError(f"Skill exceeds {MAX_FILES_PER_SKILL} files.")

            resolved = candidate.resolve()
            try:
                resolved.relative_to(root_resolved)
            except ValueError as exc:
                raise SkillValidationError(f"File escapes skill root: {name}") from exc

            rel_posix = candidate.relative_to(package_dir).as_posix()
            folded = rel_posix.casefold()
            if folded in seen_folded:
                raise SkillValidationError(f"Case-insensitive path collision: {rel_posix}")
            seen_folded.add(folded)

            # Re-check (st_ino, st_dev) after opening to narrow TOCTOU window.
            fd = os.open(candidate, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            try:
                opened_stat = os.fstat(fd)
                if (opened_stat.st_ino, opened_stat.st_dev) != (st.st_ino, st.st_dev):
                    raise SkillValidationError(f"File changed while opening: {rel_posix}")
                with os.fdopen(fd, "rb", closefd=False) as handle:
                    data = handle.read(MAX_FILE_BYTES + 1)
            finally:
                os.close(fd)
            if len(data) > MAX_FILE_BYTES:
                raise SkillValidationError(f"Skill file grew past limit: {rel_posix}")
            files.append((rel_posix, resolved, data))

    files.sort(key=lambda item: item[0])
    return files


def compute_package_sha256(files: list[tuple[str, Path, bytes]]) -> str:
    """Compute a deterministic digest over all relative file paths and contents."""
    hasher = hashlib.sha256()
    for rel_path, _, data in sorted(files, key=lambda item: item[0]):
        file_digest = hashlib.sha256(data).hexdigest()
        hasher.update(f"{rel_path}\0{file_digest}\n".encode())
    return hasher.hexdigest()


def inspect_projected_file(
    *,
    target_path: Path,
    canonical_sha256: str,
    manifest_sha256: str | None,
) -> ProjectionStatus:
    """Classify a projected copy without overwriting unmanaged or user-edited files."""
    if target_path.is_symlink():
        return "symlink"
    if not target_path.exists():
        return "pending"
    if manifest_sha256 is None:
        return "unmanaged"
    actual = hashlib.sha256(target_path.read_bytes()).hexdigest()
    if actual != manifest_sha256:
        return "modified"
    if actual != canonical_sha256:
        return "pending"
    return "synced"


class SkillManager:
    """Trust-checked skill registry. Installing never grants permissions or runs scripts."""

    def __init__(self, *, allowlist: Mapping[str, TrustEntry]) -> None:
        self._allowlist = dict(allowlist)
        self._installed: dict[str, InstalledSkill] = {}

    @classmethod
    def from_environment(cls) -> SkillManager:
        """Load administrator-pinned packages; clients cannot grant their own trust."""
        raw = os.environ.get("AGENT_PLATFORM_SKILL_ALLOWLIST_JSON", "[]")
        try:
            if len(raw) > 64_000:
                raise ValueError
            values = json.loads(raw)
            if not isinstance(values, list) or len(values) > 100:
                raise ValueError
            entries = [TrustEntry.model_validate(item) for item in values]
            if len({entry.skill_id for entry in entries}) != len(entries):
                raise ValueError
        except ValueError, TypeError:
            raise SkillValidationError(
                "Invalid administrator skill allowlist configuration."
            ) from None
        return cls(allowlist={entry.skill_id: entry for entry in entries})

    def install(self, package_dir: Path, *, host_name: str = "agent-platform") -> InstalledSkill:
        """Validate structure, schema, compatibility, and pinned trust digest."""
        files = _collect_safe_files(package_dir)
        by_path = {rel: data for rel, _, data in files}

        for required in ("skill.json", "capabilities.json"):
            if required not in by_path:
                raise SkillValidationError(f"Missing required manifest file: {required}")

        try:
            manifest = SkillManifest.model_validate_json(by_path["skill.json"].decode("utf-8"))
            capabilities = SkillCapabilities.model_validate_json(
                by_path["capabilities.json"].decode("utf-8")
            )
        except (UnicodeDecodeError, ValidationError) as exc:
            raise SkillValidationError("Skill manifest failed validation.") from exc

        if host_name not in manifest.supported_hosts:
            raise SkillValidationError(f"Skill does not declare support for host {host_name!r}.")
        if manifest.entry_point not in by_path:
            raise SkillValidationError(f"Missing entry point: {manifest.entry_point}")

        digest = compute_package_sha256(files)
        trust = self._allowlist.get(manifest.id)
        if trust is None or trust.version != manifest.version or trust.package_sha256 != digest:
            raise PermissionDeniedError(
                "Skill package does not match a pinned local trust allowlist entry."
            )

        guidance = by_path[manifest.entry_point].decode("utf-8", errors="strict")
        installed = InstalledSkill(
            manifest=manifest,
            capabilities=capabilities,
            package_sha256=digest,
            root=package_dir.resolve(),
            guidance_text=guidance,
            # Executable helper scripts remain strictly disabled in Step 2.
            helpers_enabled=False,
            enabled_for_agents=frozenset(),
        )
        self._installed[manifest.id] = installed
        return installed

    def enable_for_agent(self, skill_id: str, agent_id: str) -> InstalledSkill:
        """Enable an installed skill for one agent (grants zero tool permissions)."""
        validate_skill_slug(skill_id)
        skill = self._installed.get(skill_id)
        if skill is None:
            raise SkillValidationError(f"Skill not installed: {skill_id}")
        updated = InstalledSkill(
            manifest=skill.manifest,
            capabilities=skill.capabilities,
            package_sha256=skill.package_sha256,
            root=skill.root,
            guidance_text=skill.guidance_text,
            helpers_enabled=False,
            enabled_for_agents=skill.enabled_for_agents | {agent_id},
        )
        self._installed[skill_id] = updated
        return updated

    def disable_for_agent(self, skill_id: str, agent_id: str) -> InstalledSkill | None:
        """Disable a skill for one agent without deleting any user records."""
        skill = self._installed.get(skill_id)
        if skill is None:
            return None
        updated = InstalledSkill(
            manifest=skill.manifest,
            capabilities=skill.capabilities,
            package_sha256=skill.package_sha256,
            root=skill.root,
            guidance_text=skill.guidance_text,
            helpers_enabled=False,
            enabled_for_agents=skill.enabled_for_agents - {agent_id},
        )
        self._installed[skill_id] = updated
        return updated

    def remove(self, skill_id: str) -> bool:
        """Remove a skill from the registry without affecting host operational data."""
        return self._installed.pop(skill_id, None) is not None

    def list_installed(self) -> list[InstalledSkill]:
        """Return currently installed skills."""
        return list(self._installed.values())

    def stage_update(
        self,
        skill_id: str,
        new_package_dir: Path,
        *,
        host_name: str = "agent-platform",
    ) -> InstalledSkill:
        """Validate a replacement package before swapping; keep previous version on any error."""
        previous = self._installed.get(skill_id)
        if previous is None:
            raise SkillValidationError(f"Skill not installed: {skill_id}")

        staged = SkillManager(allowlist=self._allowlist).install(
            new_package_dir, host_name=host_name
        )
        if staged.manifest.id != skill_id:
            raise SkillValidationError(
                f"Staged skill ID {staged.manifest.id!r} does not match {skill_id!r}."
            )
        # Preserve existing per-agent enablement; zero tool permissions granted.
        swapped = InstalledSkill(
            manifest=staged.manifest,
            capabilities=staged.capabilities,
            package_sha256=staged.package_sha256,
            root=staged.root,
            guidance_text=staged.guidance_text,
            helpers_enabled=False,
            enabled_for_agents=previous.enabled_for_agents,
        )
        self._installed[skill_id] = swapped
        return swapped

    def get_for_agent(self, skill_id: str, agent_id: str) -> InstalledSkill | None:
        """Return the skill only when installed and enabled for `agent_id`."""
        skill = self._installed.get(skill_id)
        if skill is None or agent_id not in skill.enabled_for_agents:
            return None
        return skill
