"""Curated personality presets per `(user, agent)` — never grants or alters permissions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import Engine, select
from sqlalchemy.dialects.sqlite import insert

from agent_platform.host.storage.schema import personality_settings

PresetId = Literal["direct_supervisor", "calm_planner"]
ToneMode = Literal["default", "brief", "gentle", "firm"]


@dataclass(frozen=True, slots=True)
class PresetDefinition:
    """Product-curated personality preset metadata."""

    preset_id: PresetId
    label: str
    description: str
    allowed_tones: tuple[ToneMode, ...]
    guidance: str


CURATED_PRESETS: dict[PresetId, PresetDefinition] = {
    "direct_supervisor": PresetDefinition(
        preset_id="direct_supervisor",
        label="Direct Supervisor",
        description="Tracks commitments directly, highlights drift, and asks for a clear choice.",
        allowed_tones=("default", "brief", "firm"),
        guidance=(
            "Be direct and practical. Help choose a concrete next step and notice drift "
            "from confirmed commitments without shaming or inventing progress."
        ),
    ),
    "calm_planner": PresetDefinition(
        preset_id="calm_planner",
        label="Calm Planner",
        description="Breaks work into small calm steps and adapts smoothly when plans shift.",
        allowed_tones=("default", "brief", "gentle"),
        guidance=(
            "Be calm and practical. Reduce decision effort with manageable next steps, "
            "adapting to fatigue and changed plans without assuming feelings."
        ),
    ),
}


@dataclass(frozen=True, slots=True)
class PresetSelection:
    """Active preset and tone, retained until changed, for one user and agent."""

    preset_id: PresetId
    tone: ToneMode = "default"

    def guidance(self) -> str:
        tones = {
            "default": "",
            "brief": "Keep the reply concise while preserving needed facts and questions.",
            "gentle": "Use a patient, low-pressure tone; preserve the person's choice.",
            "firm": "Be candid about choices and trade-offs; avoid pressure, guilt or commands.",
        }
        return " ".join(filter(None, (CURATED_PRESETS[self.preset_id].guidance, tones[self.tone])))


class PresetStore:
    """Per `(tenant_id, user_id, agent_id)` curated preset store (no custom prompts)."""

    def __init__(self, engine: Engine | None = None) -> None:
        self._engine = engine
        self._selections: dict[tuple[str, str, str], PresetSelection] = {}

    def get(self, *, tenant_id: str, user_id: str, agent_id: str) -> PresetSelection:
        if self._engine is not None:
            with self._engine.connect() as conn:
                row = (
                    conn.execute(
                        select(personality_settings).where(
                            personality_settings.c.tenant_id == tenant_id,
                            personality_settings.c.user_id == user_id,
                            personality_settings.c.agent_id == agent_id,
                        )
                    )
                    .mappings()
                    .first()
                )
            if row is None:
                return PresetSelection("calm_planner")
            preset_id, tone = row["preset_id"], row["tone"]
            definition = CURATED_PRESETS.get(preset_id)
            if definition is None or tone not in definition.allowed_tones:
                raise ValueError("Stored personality selection is invalid.")
            return PresetSelection(preset_id, tone)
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
        now: datetime | None = None,
    ) -> PresetSelection:
        definition = CURATED_PRESETS.get(preset_id)
        if definition is None:
            raise ValueError(f"Unsupported preset: {preset_id!r}")
        if tone not in definition.allowed_tones:
            raise ValueError(f"Tone {tone!r} is not allowed for preset {preset_id!r}")
        selection = PresetSelection(preset_id=preset_id, tone=tone)
        if self._engine is not None:
            values = dict(
                preset_id=preset_id, tone=tone, updated_at=(now or datetime.now(UTC)).isoformat()
            )
            stmt = insert(personality_settings).values(
                tenant_id=tenant_id, user_id=user_id, agent_id=agent_id, **values
            )
            with self._engine.begin() as conn:
                conn.execute(
                    stmt.on_conflict_do_update(
                        index_elements=["tenant_id", "user_id", "agent_id"], set_=values
                    )
                )
            return selection
        self._selections[(tenant_id, user_id, agent_id)] = selection
        return selection
