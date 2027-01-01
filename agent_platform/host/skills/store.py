"""Shared read-only skill catalog with per-user enablement stored in `host.db` (ADR-006)."""

from __future__ import annotations

import inspect
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import Engine, and_, delete, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from agent_platform.host.skills.loader import (
    InstalledSkill,
    SkillValidationError,
    _collect_safe_files,
    compute_package_sha256,
)
from agent_platform.host.skills.manifest import (
    SkillCapabilities,
    SkillManifest,
    validate_skill_slug,
)
from agent_platform.host.skills.router import SkillRouter, SkillSummary, format_skill_guidance
from agent_platform.host.storage.schema import skill_packages, user_skills

DEFAULT_CATALOG_DIR = Path(__file__).resolve().parents[2] / "skills_catalog"
logger = logging.getLogger(__name__)


class CatalogSkillEntry:
    """Verified read-only skill package loaded from the platform catalog directory."""

    __slots__ = ("manifest", "capabilities", "package_sha256", "guidance_text")

    def __init__(
        self,
        *,
        manifest: SkillManifest,
        capabilities: SkillCapabilities,
        package_sha256: str,
        guidance_text: str,
    ) -> None:
        self.manifest = manifest
        self.capabilities = capabilities
        self.package_sha256 = package_sha256
        self.guidance_text = guidance_text

    @property
    def summary(self) -> SkillSummary:
        return SkillSummary(
            skill_id=self.manifest.id,
            name=self.manifest.name or self.manifest.id.replace("-", " ").title(),
            description=self.manifest.description,
            version=self.manifest.version,
        )


def _load_catalog_entry(
    package_dir: Path, *, host_name: str = "agent-platform"
) -> CatalogSkillEntry:
    """Validate one skill package directory using the existing hardened `loader.py` checks."""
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
        raise SkillValidationError(f"Skill does not support host {host_name!r}.")
    if manifest.entry_point not in by_path:
        raise SkillValidationError(f"Missing entry point: {manifest.entry_point}")
    digest = compute_package_sha256(files)
    guidance = by_path[manifest.entry_point].decode("utf-8", errors="strict")
    return CatalogSkillEntry(
        manifest=manifest,
        capabilities=capabilities,
        package_sha256=digest,
        guidance_text=guidance,
    )


class SkillCatalogStore:
    """Serves shared verified skills while isolating enablement strictly per user in `host.db`."""

    def __init__(self, engine: Engine, *, catalog_dir: Path = DEFAULT_CATALOG_DIR) -> None:
        self._engine = engine
        self._catalog: dict[str, CatalogSkillEntry] = {}
        if catalog_dir.is_dir():
            for child in sorted(catalog_dir.iterdir()):
                if not child.is_dir() or child.is_symlink() or child.name.startswith("."):
                    continue
                try:
                    entry = _load_catalog_entry(child)
                    self._catalog[entry.manifest.id] = entry
                except SkillValidationError as exc:
                    logger.warning("Skipping invalid catalog skill %s: %s", child.name, exc)
        self._bundled_ids = frozenset(self._catalog)
        with self._engine.connect() as conn:
            rows = conn.execute(select(skill_packages)).mappings().all()
        for row in rows:
            manifest = SkillManifest.model_validate_json(row["manifest_json"])
            if manifest.id in self._bundled_ids:
                continue
            self._catalog[manifest.id] = CatalogSkillEntry(
                manifest=manifest,
                capabilities=SkillCapabilities.model_validate_json(row["capabilities_json"]),
                package_sha256=row["package_sha256"],
                guidance_text=row["guidance_text"],
            )

    def register(self, installed: InstalledSkill) -> None:
        """Persist a trust-verified, non-executable snapshot; never auto-enable it."""
        sid = installed.manifest.id
        if sid in self._bundled_ids:
            raise SkillValidationError("Bundled skills are updated with the application.")
        values = dict(
            manifest_json=installed.manifest.model_dump_json(),
            capabilities_json=installed.capabilities.model_dump_json(),
            guidance_text=installed.guidance_text,
            package_sha256=installed.package_sha256,
        )
        stmt = sqlite_insert(skill_packages).values(skill_id=sid, **values)
        with self._engine.begin() as conn:
            conn.execute(stmt.on_conflict_do_update(index_elements=["skill_id"], set_=values))
        entry = CatalogSkillEntry(
            manifest=installed.manifest,
            capabilities=installed.capabilities,
            guidance_text=installed.guidance_text,
            package_sha256=installed.package_sha256,
        )
        self._catalog = {**self._catalog, sid: entry}

    def remove(self, skill_id: str) -> bool:
        if skill_id in self._bundled_ids:
            raise SkillValidationError("Bundled skills can be disabled but not removed.")
        with self._engine.begin() as conn:
            removed = conn.execute(
                delete(skill_packages).where(skill_packages.c.skill_id == skill_id)
            )
            conn.execute(
                update(user_skills).where(user_skills.c.skill_id == skill_id).values(enabled=False)
            )
        self._catalog = {k: v for k, v in self._catalog.items() if k != skill_id}
        return bool(removed.rowcount)

    def _enabled_ids(self, *, tenant_id: str, user_id: str, agent_id: str) -> set[str]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                select(user_skills.c.skill_id).where(
                    and_(
                        user_skills.c.tenant_id == tenant_id,
                        user_skills.c.user_id == user_id,
                        user_skills.c.agent_id == agent_id,
                        user_skills.c.enabled.is_(True),
                    )
                )
            ).scalars()
            return {sid for sid in rows if sid in self._catalog}

    def list_for_user(
        self,
        *,
        tenant_id: str,
        user_id: str,
        agent_id: str = "life-agent",
    ) -> list[dict[str, Any]]:
        enabled = self._enabled_ids(tenant_id=tenant_id, user_id=user_id, agent_id=agent_id)
        items: list[dict[str, Any]] = []
        for entry in self._catalog.values():
            summary = entry.summary
            items.append(
                {
                    "id": summary.skill_id,
                    "name": summary.name,
                    "description": summary.description,
                    "version": summary.version,
                    "enabled_for_agents": [agent_id] if summary.skill_id in enabled else [],
                    "helpers_enabled": False,
                    "permissions_granted": 0,
                    "workflows": list(entry.capabilities.workflows.keys()),
                }
            )
        return items

    def set_enabled(
        self,
        *,
        tenant_id: str,
        user_id: str,
        agent_id: str,
        skill_id: str,
        enabled: bool,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        validate_skill_slug(skill_id)
        entry = self._catalog.get(skill_id)
        if entry is None:
            raise SkillValidationError(f"Skill not found in catalog: {skill_id}")
        stamp = (now or datetime.now(UTC)).astimezone(UTC).isoformat()
        stmt = sqlite_insert(user_skills).values(
            tenant_id=tenant_id,
            user_id=user_id,
            agent_id=agent_id,
            skill_id=skill_id,
            enabled=enabled,
            updated_at=stamp,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["tenant_id", "user_id", "agent_id", "skill_id"],
            set_={"enabled": enabled, "updated_at": stamp},
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)
        summary = entry.summary
        return {
            "id": summary.skill_id,
            "name": summary.name,
            "description": summary.description,
            "version": summary.version,
            "enabled_for_agents": [agent_id] if enabled else [],
            "helpers_enabled": False,
            "permissions_granted": 0,
            "workflows": list(entry.capabilities.workflows.keys()),
        }

    def enabled_summaries(
        self,
        *,
        tenant_id: str,
        user_id: str,
        agent_id: str = "life-agent",
    ) -> list[SkillSummary]:
        """Step 1: return only compact menu entries enabled for this user and agent."""
        enabled = self._enabled_ids(tenant_id=tenant_id, user_id=user_id, agent_id=agent_id)
        return [entry.summary for sid, entry in self._catalog.items() if sid in enabled]

    def load_verified_guidance(
        self,
        *,
        tenant_id: str,
        user_id: str,
        agent_id: str,
        skill_id: str | None,
    ) -> str | None:
        """Step 3 & 4: re-check live DB enablement before returning fenced `SKILL.md`."""
        if not skill_id or not isinstance(skill_id, str):
            return None
        try:
            validate_skill_slug(skill_id)
        except ValueError:
            return None
        entry = self._catalog.get(skill_id)
        if entry is None:
            return None
        enabled = self._enabled_ids(tenant_id=tenant_id, user_id=user_id, agent_id=agent_id)
        if skill_id not in enabled:
            return None
        return format_skill_guidance(skill_id, entry.guidance_text)

    def has_skill(self, skill_id: str) -> bool:
        return skill_id in self._catalog

    def resolve_skill_and_guidance(
        self,
        request: Any,
        model: Any,
        *,
        router: SkillRouter | None = None,
        history_context: str | None = None,
        metric_sink: Callable[[dict[str, Any]], None] | None = None,
    ) -> tuple[str | None, str | None]:
        """Execute ADR-006 Steps 1-4 and return `(skill_display_name, fenced_guidance)`."""
        enabled = self.enabled_summaries(
            tenant_id=request.tenant_id,
            user_id=request.user_id,
            agent_id=request.agent_id,
        )
        if not enabled:
            return None, None
        picked: str | None = None
        if router is not None:
            picked = router.select_skill(request.text, enabled)
        elif hasattr(model, "select_skill"):
            params = inspect.signature(model.select_skill).parameters
            options: dict[str, Any] = {}
            if "history_context" in params:
                options["history_context"] = history_context
            if "metric_sink" in params:
                options["metric_sink"] = metric_sink
            picked = model.select_skill(request, enabled, **options)
        guidance = self.load_verified_guidance(
            tenant_id=request.tenant_id,
            user_id=request.user_id,
            agent_id=request.agent_id,
            skill_id=picked,
        )
        if guidance is None or picked is None:
            return None, None
        entry = self._catalog.get(picked)
        return (entry.summary.name if entry is not None else picked), guidance

    def resolve_guidance(
        self,
        request: Any,
        model: Any,
        *,
        router: SkillRouter | None = None,
    ) -> str | None:
        """Execute ADR-006 Steps 1-4: menu -> route -> re-verify in DB -> fenced SKILL.md."""
        _, guidance = self.resolve_skill_and_guidance(request, model, router=router)
        return guidance
