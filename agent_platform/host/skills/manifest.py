"""Strict Pydantic schemas for skill manifests, trust allowlists, and compatibility."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
WINDOWS_RESERVED_RE = re.compile(r"^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)", re.IGNORECASE)


def validate_skill_slug(value: str) -> str:
    """Validate a portable, Windows-safe skill slug."""
    if not SLUG_RE.match(value) or WINDOWS_RESERVED_RE.match(value):
        raise ValueError(f"invalid skill slug: {value!r}")
    return value


class _SkillModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class SkillManifest(_SkillModel):
    """Schema for `skill.json` inside an optional skill package."""

    id: str
    version: str = Field(min_length=1, max_length=64)
    entry_point: str = Field(min_length=1, max_length=128)
    contract_version: Literal["1.0"] = "1.0"
    supported_hosts: tuple[str, ...] = ("agent-platform",)
    has_scripts: bool = False
    name: str = Field(default="", max_length=80)
    description: str = Field(default="", max_length=240)

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        return validate_skill_slug(value)


class WorkflowSpec(_SkillModel):
    """One declared workflow inside `capabilities.json`."""

    required_capabilities: tuple[str, ...] = ()
    optional_capabilities: tuple[str, ...] = ()
    fallback: str = Field(min_length=1, max_length=128)


class SkillCapabilities(_SkillModel):
    """Schema for `capabilities.json` declaring workflow requirements."""

    contract_version: Literal["1.0"] = "1.0"
    planning_schema_version: str = Field(default="0.1", min_length=1, max_length=32)
    workflows: dict[str, WorkflowSpec]


class TrustEntry(_SkillModel):
    """Pinned local allowlist entry required before enabling any skill package."""

    skill_id: str
    version: str = Field(min_length=1, max_length=64)
    package_sha256: str
    source: str = Field(min_length=1, max_length=256)

    @field_validator("skill_id")
    @classmethod
    def _check_skill_id(cls, value: str) -> str:
        return validate_skill_slug(value)

    @field_validator("package_sha256")
    @classmethod
    def _check_sha256(cls, value: str) -> str:
        if not SHA256_RE.match(value):
            raise ValueError("package_sha256 must be 64 lowercase hex characters")
        return value
