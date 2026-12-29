"""Life Agent interfaces and standalone composition (no DB imports)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from agent_platform.adapters.models.scripted import ModelPlan
from agent_platform.host.memory.fake import MemoryProvider
from agent_platform.shared.contracts import ActionReceipt, HostRequest, ProposedAction

_UNVERIFIED_ACTION_CLAIM_RE = re.compile(
    r"(?:"
    r"\b(?:i\s+have|i['’]ve)\s+(?:queued|saved|scheduled|set|added|created)\b"
    r"|\b(?:reminder|task)\s+(?:is|has\s+been)\s+(?:queued|saved|scheduled|set|added|created)\b"
    r"|\b(?:queued|scheduled|saved)\s+(?:that|your|the)\s+(?:reminder|task)\b"
    r"|\b(?:added|saved)\s+(?:that|it|this)\s+to\s+your\s+(?:tasks?|reminders?|list)\b"
    r")",
    re.IGNORECASE,
)
_REALITY_CHECK_NOTE = "Note: Nothing was saved or scheduled yet."


def ensure_honest_reply(reply: str, *, has_verified_receipt: bool) -> str:
    """Append a deterministic host note if the model claims a write with zero verified receipts."""
    if has_verified_receipt or not reply.strip():
        return reply
    if _REALITY_CHECK_NOTE in reply:
        return reply
    if _UNVERIFIED_ACTION_CLAIM_RE.search(reply):
        return f"{reply.rstrip()}\n\n{_REALITY_CHECK_NOTE}"
    return reply


class TaskModel(Protocol):
    """Minimal task-planning model interface."""

    def plan(self, request: HostRequest, *, memory_notes: tuple[str, ...]) -> ModelPlan:
        """Produce a safe proposal and reply for the scoped request."""
        ...


SkillGuidanceResolver = Callable[[HostRequest, TaskModel], tuple[str | None, str | None]]
PersonalContextResolver = Callable[[HostRequest], str | None]
ProgressEmitter = Callable[[dict[str, object]], None]


def _accepts_skill_guidance(model: TaskModel) -> bool:
    """Return True when a model adapter supports optional fenced skill guidance."""
    return hasattr(model, "select_skill") and callable(getattr(model, "plan", None))


@dataclass(frozen=True, slots=True)
class RegisteredAction:
    """Host-returned binding between a request and its durable operation."""

    operation_id: str
    revision: int
    state: str
    replayed: bool
    approval_id: str | None
    approval_expires_at: str | None
    existing_receipt: ActionReceipt | None
    policy: str
    tool_name: str
    canonical_args_json: str


class HostBridge(Protocol):
    """Host-provided authority boundary injected into Life Agent."""

    def register_and_check(
        self,
        request: HostRequest,
        proposal: ProposedAction,
    ) -> RegisteredAction:
        """Register a proposal idempotently, evaluate live policy, and stage approval if needed."""
        ...

    def get_receipt(
        self,
        *,
        tenant_id: str,
        user_id: str,
        operation_id: str,
    ) -> ActionReceipt | None:
        """Return an existing owner-scoped receipt if already recorded."""
        ...

    def execute(
        self,
        *,
        tenant_id: str,
        user_id: str,
        operation_id: str,
        expected_revision: int,
    ) -> ActionReceipt:
        """Execute through the single host executor (revalidates policy, approval, cancellation)."""
        ...


class LifeAgent:
    """Thin coordinator delegating reasoning to a model and writes to the host."""

    def __init__(
        self,
        *,
        model: TaskModel,
        memory: MemoryProvider,
        skill_guidance_resolver: SkillGuidanceResolver | None = None,
        on_event: ProgressEmitter | None = None,
        allow_auto_tasks: bool | None = None,
        allow_auto_reminders: bool | None = None,
        personal_context: PersonalContextResolver | None = None,
    ) -> None:
        self._model = model
        self._memory = memory
        self._skill_guidance_resolver = skill_guidance_resolver
        self._on_event = on_event
        self._allow_auto_tasks = allow_auto_tasks
        self._allow_auto_reminders = allow_auto_reminders
        self._personal_context = personal_context

    def _emit(self, step: str, label: str, **extra: object) -> None:
        if self._on_event is not None:
            self._on_event({"step": step, "label": label, **extra})

    def plan_request(self, request: HostRequest) -> ModelPlan:
        """Recall permitted memory notes, optionally load one verified skill, and plan."""
        self._emit("memory", "Checking memory")
        notes = self._memory.recall(
            tenant_id=request.tenant_id,
            user_id=request.user_id,
            agent_id=request.agent_id,
            query=request.text,
        )
        if self._personal_context is not None:
            try:
                context = self._personal_context(request)
            except Exception:
                context = None
                self._emit("profile_unavailable", "Profile unavailable; using other context")
            if context:
                notes = (context, *notes)
        skill_name: str | None = None
        guidance: str | None = None
        if self._skill_guidance_resolver is not None:
            self._emit("skills", "Checking enabled skills")
            skill_name, guidance = self._skill_guidance_resolver(request, self._model)
            if skill_name:
                self._emit("skill_loaded", f"Using {skill_name}", skill_name=skill_name)
        self._emit("planning", "Drafting reply")
        if guidance is not None and _accepts_skill_guidance(self._model):
            plan = self._model.plan(request, memory_notes=notes, skill_guidance=guidance)  # type: ignore[call-arg]
        else:
            plan = self._model.plan(request, memory_notes=notes)
        if self._allow_auto_tasks is False or self._allow_auto_reminders is False:
            kept: list[ProposedAction] = []
            suggested_tasks: list[str] = []
            suggested_reminders: list[dict[str, str]] = []
            for prop in (
                *((plan.proposal,) if plan.proposal is not None else ()),
                *plan.extra_proposals,
            ):
                if prop.tool_name == "tasks.create" and self._allow_auto_tasks is False:
                    args = json.loads(prop.canonical_args_json)
                    title = args.get("title")
                    if isinstance(title, str) and title.strip():
                        suggested_tasks.append(title.strip())
                    continue
                if prop.tool_name == "reminders.create" and self._allow_auto_reminders is False:
                    args = json.loads(prop.canonical_args_json)
                    title = args.get("title")
                    scheduled_for = args.get("scheduled_for")
                    recurrence = args.get("recurrence")
                    if (
                        isinstance(title, str)
                        and title.strip()
                        and isinstance(scheduled_for, str)
                        and scheduled_for.strip()
                    ):
                        suggested_reminders.append(
                            {
                                "title": title.strip(),
                                "scheduled_for": scheduled_for.strip(),
                                "recurrence": recurrence if recurrence == "daily" else "once",
                            }
                        )
                    continue
                kept.append(prop)
            return ModelPlan(
                reply=plan.reply,
                proposal=kept[0] if kept else None,
                extra_proposals=tuple(kept[1:]),
                used_skill=skill_name,
                suggested_tasks=tuple(suggested_tasks),
                suggested_reminders=tuple(suggested_reminders),
            )
        return ModelPlan(
            reply=plan.reply,
            proposal=plan.proposal,
            extra_proposals=plan.extra_proposals,
            used_skill=skill_name,
        )
