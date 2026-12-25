"""Curated personality presets per `(user, agent)` — never grants or alters permissions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

PresetId = Literal["direct_supervisor", "calm_planner"]
ToneMode = Literal["default", "brief", "gentle", "firm"]


@dataclass(frozen=True, slots=True)
class PresetDefinition:
    """Product-curated personality preset metadata."""

    preset_id: PresetId
    label: str
    description: str
    allowed_tones: tuple[ToneMode, ...]


CURATED_PRESETS: dict[PresetId, PresetDefinition] = {
    "direct_supervisor": PresetDefinition(
        preset_id="direct_supervisor",
        label="Direct Supervisor",
        description="Tracks commitments directly, highlights drift, and asks for a clear choice.",
        allowed_tones=("default", "brief", "firm"),
    ),
    "calm_planner": PresetDefinition(
        preset_id="calm_planner",
        label="Calm Planner",
        description="Breaks work into small calm steps and adapts smoothly when plans shift.",
        allowed_tones=("default", "brief", "gentle"),
    ),
}


@dataclass(frozen=True, slots=True)
class PresetSelection:
    """Active preset and optional temporary tone for one user and agent."""

    preset_id: PresetId
    tone: ToneMode = "default"


class PresetStore:
    """Per `(tenant_id, user_id, agent_id)` curated preset store (no custom prompts)."""

    def __init__(self) -> None:
        self._selections: dict[tuple[str, str, str], PresetSelection] = {}

    def get(self, *, tenant_id: str, user_id: str, agent_id: str) -> PresetSelection:
        return self._selections.get(
            (tenant_id, user_id, agent_id),
            PresetSelection(preset_id="calm_planner", tone="default"),
        )

    def set(
        self,
        *,
        tenant_id: str,
        user_id: str,
        agent_id: str,
        preset_id: PresetId,
        tone: ToneMode = "default",
    ) -> PresetSelection:
        definition = CURATED_PRESETS.get(preset_id)
        if definition is None:
            raise ValueError(f"Unsupported preset: {preset_id!r}")
        if tone not in definition.allowed_tones:
            raise ValueError(f"Tone {tone!r} is not allowed for preset {preset_id!r}")
        selection = PresetSelection(preset_id=preset_id, tone=tone)
        self._selections[(tenant_id, user_id, agent_id)] = selection
        return selection
