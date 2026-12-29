"""Deterministic scripted model adapter requiring no network or API keys."""

from __future__ import annotations

from dataclasses import dataclass

from agent_platform.shared.contracts import HostRequest, ProposedAction


@dataclass(frozen=True, slots=True)
class ModelPlan:
    """Minimal structured output produced by a task model for one turn."""

    reply: str
    proposal: ProposedAction | None
    extra_proposals: tuple[ProposedAction, ...] = ()
    used_skill: str | None = None
    suggested_tasks: tuple[str, ...] = ()
    suggested_reminders: tuple[dict[str, str], ...] = ()


class ScriptedModel:
    """Deterministic model producing a single `tasks.create` proposal."""

    def plan(self, request: HostRequest, *, memory_notes: tuple[str, ...]) -> ModelPlan:
        """Turn a scoped request into a proposal without calling any external service."""
        del memory_notes  # Kept in signature for interface parity with real models.
        proposal = ProposedAction.from_args(
            operation_id="op_model_hint",
            revision=1,
            tool_name="tasks.create",
            provider="local",
            account_id=request.account_id,
            sources=("user",),
            args={"title": request.text, "timezone": request.timezone},
        )
        return ModelPlan(
            reply=f"I can save the task '{request.text}'.",
            proposal=proposal,
        )
