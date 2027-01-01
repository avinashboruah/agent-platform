"""Life Agent interfaces and standalone composition (no DB imports)."""

from __future__ import annotations

import inspect
import json
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any, Protocol

from agent_platform.adapters.models.scripted import ModelPlan
from agent_platform.agents.life_agent.context import (
    ConversationExchange,
    bound_supplemental_context,
    format_conversation_history,
)
from agent_platform.host.memory.fake import MemoryProvider
from agent_platform.shared.agent_tools import AgentToolRead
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


def _dedupe_suggested_tasks(items: Sequence[str]) -> tuple[str, ...]:
    """Validate non-blank task titles and deduplicate case-insensitively, preserving order."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in items:
        if not isinstance(raw, str):
            continue
        cleaned = raw.strip()
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(cleaned)
    return tuple(out)


def _dedupe_suggested_reminders(items: Sequence[dict[str, str]]) -> tuple[dict[str, str], ...]:
    """Validate reminder suggestion entries and deduplicate, preserving order."""
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for raw in items:
        if not isinstance(raw, dict):
            continue
        title = raw.get("title")
        scheduled_for = raw.get("scheduled_for")
        recurrence = raw.get("recurrence")
        if (
            not isinstance(title, str)
            or not title.strip()
            or not isinstance(scheduled_for, str)
            or not scheduled_for.strip()
        ):
            continue
        clean_title = title.strip()
        clean_when = scheduled_for.strip()
        clean_rec = "daily" if recurrence == "daily" else "once"
        key = (clean_title.casefold(), clean_when, clean_rec)
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "title": clean_title,
                "scheduled_for": clean_when,
                "recurrence": clean_rec,
            }
        )
    return tuple(out)


def ensure_honest_reply(
    reply: str,
    *,
    has_verified_receipt: bool,
    on_correction: Callable[[str], None] | None = None,
) -> str:
    """Append a deterministic host note if the model claims a write with zero verified receipts."""
    if has_verified_receipt or not reply.strip():
        return reply
    if _REALITY_CHECK_NOTE in reply:
        return reply
    if _UNVERIFIED_ACTION_CLAIM_RE.search(reply):
        if on_correction is not None:
            on_correction("unverified_write_claim")
        return f"{reply.rstrip()}\n\n{_REALITY_CHECK_NOTE}"
    return reply


class TaskModel(Protocol):
    """Minimal task-planning model interface."""

    def plan(self, request: HostRequest, *, memory_notes: tuple[str, ...]) -> ModelPlan:
        """Produce a safe proposal and reply for the scoped request."""
        ...


SkillGuidanceResolver = Callable[[HostRequest, TaskModel], tuple[str | None, str | None]]
PersonalContextResolver = Callable[[HostRequest], str | None]
CurrentRecordsResolver = Callable[[HostRequest], str | None]
ProgressEmitter = Callable[[dict[str, object]], None]


def _model_param_names(model: TaskModel) -> frozenset[str]:
    try:
        return frozenset(inspect.signature(model.plan).parameters.keys())
    except TypeError, ValueError:
        return frozenset()


def _invoke_model_plan(
    model: TaskModel,
    request: HostRequest,
    *,
    profile_context: str | None,
    current_records: str | None,
    memory_notes: tuple[str, ...],
    skill_guidance: str | None,
    history_context: str | None,
    metric_sink: Callable[[dict[str, Any]], None] | None = None,
    calendar_context_reader: Callable[[str], str | None] | None = None,
    personality_guidance: str | None = None,
    before_step: Callable[[str], None] | None = None,
    mcp_catalog: str | None = None,
    mcp_reader: Callable[[AgentToolRead], str] | None = None,
) -> ModelPlan:
    params = _model_param_names(model)
    kwargs: dict[str, Any] = {}
    notes = memory_notes
    if "profile_context" in params:
        kwargs["profile_context"] = profile_context
    elif profile_context:
        notes = (profile_context, *notes)
    if "current_records" in params:
        kwargs["current_records"] = current_records
    elif current_records:
        notes = (*notes, current_records)
    if "skill_guidance" in params and skill_guidance is not None:
        kwargs["skill_guidance"] = skill_guidance
    if "history_context" in params:
        kwargs["history_context"] = history_context
    elif history_context:
        notes = (*notes, history_context)
    if "metric_sink" in params and metric_sink is not None:
        kwargs["metric_sink"] = metric_sink
    if "calendar_context_reader" in params:
        kwargs["calendar_context_reader"] = calendar_context_reader
    if "personality_guidance" in params:
        kwargs["personality_guidance"] = personality_guidance
    if "mcp_catalog" in params:
        kwargs["mcp_catalog"] = mcp_catalog
    if "mcp_reader" in params:
        kwargs["mcp_reader"] = mcp_reader
    if "before_step" in params:
        kwargs["before_step"] = before_step
    elif before_step is not None:
        before_step("planning")
    return model.plan(request, memory_notes=notes, **kwargs)  # type: ignore[call-arg]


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
        current_records_context: CurrentRecordsResolver | None = None,
        conversation_history: Sequence[ConversationExchange] = (),
        metric_sink: Callable[[dict[str, Any]], None] | None = None,
        calendar_context: Callable[[HostRequest, str], str | None] | None = None,
        personality_guidance: str | None = None,
        before_step: Callable[[str], None] | None = None,
        mcp_catalog: str | None = None,
        mcp_reader: Callable[[AgentToolRead], str] | None = None,
        on_external_context: Callable[[], None] | None = None,
        external_context_used: Callable[[], bool] | None = None,
    ) -> None:
        self._model = model
        self._memory = memory
        self._skill_guidance_resolver = skill_guidance_resolver
        self._on_event = on_event
        self._allow_auto_tasks = allow_auto_tasks
        self._allow_auto_reminders = allow_auto_reminders
        self._personal_context = personal_context
        self._current_records_context = current_records_context
        self._conversation_history = tuple(conversation_history)
        self._metric_sink = metric_sink
        self._calendar_context = calendar_context
        self._personality_guidance = personality_guidance
        self._before_step = before_step or (lambda stage: None)
        self._mcp_catalog, self._mcp_reader = mcp_catalog, mcp_reader
        self._on_external_context = on_external_context
        self._external_context_used = external_context_used

    def _emit(self, step: str, label: str, **extra: object) -> None:
        if self._on_event is not None:
            self._on_event({"step": step, "label": label, **extra})

    def plan_request(self, request: HostRequest) -> ModelPlan:
        """Recall permitted memory notes, optionally load one verified skill, and plan."""
        self._emit("memory", "Checking memory")
        self._before_step("memory")
        started = time.perf_counter()
        memory_error: str | None = None
        try:
            notes = self._memory.recall(
                tenant_id=request.tenant_id,
                user_id=request.user_id,
                agent_id=request.agent_id,
                query=request.text,
                privacy_policy=request.privacy_policy,
            )
        except Exception as exc:
            memory_error = type(exc).__name__
            raise
        finally:
            if self._metric_sink is not None:
                self._metric_sink(
                    {
                        "purpose": "memory",
                        "phase": "memory_recall",
                        "provider": "host_memory",
                        "model": "none",
                        "status": "failed" if memory_error else "completed",
                        "error_category": memory_error,
                        "elapsed_ms": (time.perf_counter() - started) * 1000,
                    }
                )
        self._before_step("checkpoint")
        raw_profile: str | None = None
        if self._personal_context is not None:
            try:
                raw_profile = self._personal_context(request)
            except Exception:
                raw_profile = None
                self._emit("profile_unavailable", "Profile unavailable; using other context")
        raw_records: str | None = None
        if self._current_records_context is not None:
            try:
                raw_records = self._current_records_context(request)
            except Exception:
                raw_records = None
                self._emit("records_unavailable", "Current records unavailable; continuing")
        skill_name: str | None = None
        raw_guidance: str | None = None
        if self._skill_guidance_resolver is not None:
            self._emit("skills", "Checking enabled skills")
            skill_name, raw_guidance = self._skill_guidance_resolver(request, self._model)
            if skill_name:
                self._emit("skill_loaded", f"Using {skill_name}", skill_name=skill_name)
        raw_history = format_conversation_history(self._conversation_history)
        profile_ctx, records_ctx, bounded_notes, history_ctx, guidance_ctx = (
            bound_supplemental_context(
                profile_context=raw_profile,
                current_records=raw_records,
                memory_notes=notes,
                history_block=raw_history,
                skill_guidance=raw_guidance,
            )
        )
        self._emit("planning", "Drafting reply")
        used_external_context = any(ex.used_external_tools for ex in self._conversation_history)

        def read_mcp(tool: AgentToolRead) -> str:
            nonlocal used_external_context
            used_external_context = True
            if self._mcp_reader is None:
                raise ValueError("No MCP reader configured.")
            return self._mcp_reader(tool)

        def read_calendar(day: str) -> str | None:
            nonlocal used_external_context
            result = self._calendar_context(request, day) if self._calendar_context else None
            if self._external_context_used is None and result is not None:
                used_external_context = True
            return result

        plan = _invoke_model_plan(
            self._model,
            request,
            profile_context=profile_ctx,
            current_records=records_ctx,
            memory_notes=bounded_notes,
            skill_guidance=guidance_ctx,
            history_context=history_ctx,
            metric_sink=self._metric_sink,
            personality_guidance=self._personality_guidance,
            before_step=self._before_step,
            mcp_catalog=self._mcp_catalog,
            mcp_reader=read_mcp if self._mcp_reader is not None else None,
            calendar_context_reader=(read_calendar if self._calendar_context is not None else None),
        )
        self._before_step("checkpoint")
        if self._external_context_used is not None:
            used_external_context = used_external_context or self._external_context_used()
        if used_external_context:
            if self._on_external_context is not None:
                self._on_external_context()

            def mark_external(proposal: ProposedAction) -> ProposedAction:
                return proposal.model_copy(
                    update={"sources": tuple(dict.fromkeys((*proposal.sources, "mcp")))}
                )

            plan = replace(
                plan,
                proposal=mark_external(plan.proposal) if plan.proposal else None,
                extra_proposals=tuple(mark_external(p) for p in plan.extra_proposals),
            )
        direct_tasks = list(plan.suggested_tasks)
        direct_reminders = list(plan.suggested_reminders)
        if self._allow_auto_tasks is False or self._allow_auto_reminders is False:
            kept: list[ProposedAction] = []
            suggested_tasks: list[str] = list(direct_tasks)
            suggested_reminders: list[dict[str, str]] = list(direct_reminders)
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
                suggested_tasks=_dedupe_suggested_tasks(suggested_tasks),
                suggested_reminders=_dedupe_suggested_reminders(suggested_reminders),
            )
        return ModelPlan(
            reply=plan.reply,
            proposal=plan.proposal,
            extra_proposals=plan.extra_proposals,
            used_skill=skill_name,
            suggested_tasks=_dedupe_suggested_tasks(direct_tasks),
            suggested_reminders=_dedupe_suggested_reminders(direct_reminders),
        )
