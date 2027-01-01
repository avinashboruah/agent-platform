"""Concrete local host runtime connecting `host.db`, `checkpoints.db`, and Life Agent."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from langgraph.types import Command
from sqlalchemy import Engine, and_, select

from agent_platform.adapters.models.gemini_decision import (
    DECISION_TIMEOUT_SECONDS,
    GeminiDecisionRouter,
)
from agent_platform.adapters.models.scripted import ScriptedModel
from agent_platform.agents.life_agent.agent import (
    LifeAgent,
    ProgressEmitter,
    RegisteredAction,
    TaskModel,
    ensure_honest_reply,
)
from agent_platform.agents.life_agent.context import (
    ConversationExchange,
    format_conversation_history,
)
from agent_platform.agents.life_agent.harness import build_life_agent_graph, state_to_result
from agent_platform.host.api.presets import PresetStore
from agent_platform.host.approvals.service import (
    ApprovalDecision,
    create_approval,
    decide_approval,
)
from agent_platform.host.checkpoints.store import (
    assert_checkpoint_owner,
    open_checkpointer,
    scoped_thread_id,
)
from agent_platform.host.context.assembler import HostContextAssembler, calendar_read_evidence
from agent_platform.host.errors import NotFoundError, PlanningBudgetError
from agent_platform.host.memory.fake import FakeMemoryProvider, MemoryProvider
from agent_platform.host.metrics import RequestMetricsStore
from agent_platform.host.operations.service import (
    get_latest_receipt_conn,
    get_operation_conn,
    get_operation_outcome,
    register_request_operation,
)
from agent_platform.host.permissions.policy import evaluate_policy
from agent_platform.host.planning_budget import PlanningBudget
from agent_platform.host.profile.store import ProfileStore
from agent_platform.host.skills.router import SkillRouter
from agent_platform.host.skills.store import SkillCatalogStore
from agent_platform.host.storage.schema import approvals
from agent_platform.host.tools.executor import execute_operation
from agent_platform.shared.agent_tools import AgentToolProvider, AgentToolRead
from agent_platform.shared.calendar_evidence import CalendarReadEvidence
from agent_platform.shared.contracts import ActionReceipt, AgentResult, HostRequest, ProposedAction


def _utc_now() -> datetime:
    return datetime.now(UTC)


class LocalHostBridge:
    """HostBridge backed by `host.db` (SQLAlchemy Core)."""

    def __init__(
        self,
        engine: Engine,
        *,
        clock: Callable[[], datetime] = _utc_now,
        approval_ttl: timedelta = timedelta(minutes=15),
    ) -> None:
        self._engine = engine
        self._clock = clock
        self._approval_ttl = approval_ttl

    def register_and_check(
        self,
        request: HostRequest,
        proposal: ProposedAction,
    ) -> RegisteredAction:
        now = self._clock()
        reg = register_request_operation(self._engine, request, proposal, now=now)
        op = reg.operation
        raw_sources = json.loads(op.sources_json)
        op_sources = (
            tuple(str(item) for item in raw_sources) if isinstance(raw_sources, list) else ()
        )
        with self._engine.connect() as conn:
            policy = evaluate_policy(
                conn,
                tenant_id=op.tenant_id,
                user_id=op.user_id,
                agent_id=op.agent_id,
                account_id=op.account_id,
                tool_name=op.tool_name,
                sources=op_sources,
                request_source=request.source,
            )
            existing_receipt = get_latest_receipt_conn(
                conn,
                tenant_id=op.tenant_id,
                user_id=op.user_id,
                operation_id=op.operation_id,
            )
            existing_approval = conn.execute(
                select(approvals.c.approval_id, approvals.c.expires_at).where(
                    and_(
                        approvals.c.operation_id == op.operation_id,
                        approvals.c.revision == op.revision,
                        approvals.c.tenant_id == op.tenant_id,
                        approvals.c.user_id == op.user_id,
                    )
                )
            ).first()

        approval_id: str | None = existing_approval[0] if existing_approval else None
        approval_expires_at: str | None = existing_approval[1] if existing_approval else None
        op_state = op.state

        if (
            request.mode == "execute"
            and policy == "needs_approval"
            and existing_receipt is None
            and op_state in {"draft", "needs_approval"}
            and approval_id is None
        ):
            ticket = create_approval(
                self._engine,
                tenant_id=op.tenant_id,
                user_id=op.user_id,
                operation_id=op.operation_id,
                authorized_actor_id=op.actor_id,
                now=now,
                ttl=self._approval_ttl,
            )
            approval_id = ticket.approval_id
            approval_expires_at = ticket.expires_at
            op_state = "needs_approval"

        return RegisteredAction(
            operation_id=op.operation_id,
            revision=op.revision,
            state=op_state,
            replayed=reg.replayed,
            approval_id=approval_id,
            approval_expires_at=approval_expires_at,
            existing_receipt=existing_receipt,
            policy=policy,
            tool_name=op.tool_name,
            canonical_args_json=op.canonical_args_json,
        )

    def get_receipt(
        self,
        *,
        tenant_id: str,
        user_id: str,
        operation_id: str,
    ) -> ActionReceipt | None:
        _, receipt = get_operation_outcome(
            self._engine,
            tenant_id=tenant_id,
            user_id=user_id,
            operation_id=operation_id,
        )
        return receipt

    def execute(
        self,
        *,
        tenant_id: str,
        user_id: str,
        operation_id: str,
        expected_revision: int,
    ) -> ActionReceipt:
        return execute_operation(
            self._engine,
            tenant_id=tenant_id,
            user_id=user_id,
            operation_id=operation_id,
            expected_revision=expected_revision,
            now=self._clock(),
        )


@dataclass(frozen=True, slots=True)
class RunOutcome:
    """Result of starting or resuming a Life Agent workflow."""

    result: AgentResult
    thread_id: str
    approval_id: str | None = None
    revision: int | None = None
    replayed: bool = False
    used_skill: str | None = None
    suggested_tasks: tuple[str, ...] = ()
    suggested_reminders: tuple[dict[str, str], ...] = ()


def _collect_replayed_extras(
    *,
    bridge: LocalHostBridge,
    request: HostRequest,
    raw_extras_json: str | None,
    primary_result: AgentResult,
) -> AgentResult:
    """Attach receipts/proposals for extra tasks (:t2..:t5) on replay without re-executing."""
    if not raw_extras_json:
        return primary_result
    raw_items = json.loads(raw_extras_json)
    if not isinstance(raw_items, list) or not raw_items:
        return primary_result
    extra_proposals: list[ProposedAction] = []
    extra_receipts: list[ActionReceipt] = []
    for idx, item in enumerate(raw_items, start=2):
        proposal = ProposedAction.model_validate_json(json.dumps(item))
        child_req = request.model_copy(update={"request_key": f"{request.request_key}:t{idx}"})
        reg = bridge.register_and_check(child_req, proposal)
        bound = proposal.model_copy(
            update={
                "operation_id": reg.operation_id,
                "revision": reg.revision,
                "canonical_args_json": reg.canonical_args_json,
            }
        )
        extra_proposals.append(bound)
        if reg.existing_receipt is not None:
            extra_receipts.append(reg.existing_receipt)
    return primary_result.model_copy(
        update={
            "proposals": (*primary_result.proposals, *extra_proposals),
            "receipts": (*primary_result.receipts, *extra_receipts),
            "reply": "\n\n".join(
                [
                    primary_result.reply,
                    *[
                        receipt.message
                        for receipt in extra_receipts
                        if receipt.reason == "reminder_already_exists"
                        and receipt.message not in primary_result.reply
                    ],
                ]
            ),
        }
    )


def _execute_extra_proposals(
    *,
    bridge: LocalHostBridge,
    request: HostRequest,
    raw_extras_json: str | None,
    primary_result: AgentResult,
    on_event: ProgressEmitter | None,
    stage_only: bool = False,
) -> AgentResult:
    """Register (and execute when permitted) extra tasks (2..5) via the single host executor."""
    if not raw_extras_json or request.mode != "execute":
        return primary_result
    raw_items = json.loads(raw_extras_json)
    if not isinstance(raw_items, list) or not raw_items:
        return primary_result

    extra_proposals: list[ProposedAction] = []
    extra_receipts: list[ActionReceipt] = []
    for idx, item in enumerate(raw_items, start=2):
        proposal = ProposedAction.model_validate_json(json.dumps(item))
        child_req = request.model_copy(update={"request_key": f"{request.request_key}:t{idx}"})
        if on_event is not None:
            if proposal.tool_name == "reminders.create":
                label = (
                    f"Staging reminder {idx} for approval"
                    if stage_only
                    else f"Setting reminder {idx}"
                )
            else:
                label = f"Staging task {idx} for approval" if stage_only else f"Saving task {idx}"
            on_event({"step": "saving", "label": label})
        reg = bridge.register_and_check(child_req, proposal)
        bound = proposal.model_copy(
            update={
                "operation_id": reg.operation_id,
                "revision": reg.revision,
                "canonical_args_json": reg.canonical_args_json,
            }
        )
        extra_proposals.append(bound)
        if reg.existing_receipt is not None:
            extra_receipts.append(reg.existing_receipt)
            continue
        if stage_only or reg.policy == "needs_approval" or reg.state == "needs_approval":
            continue
        rcpt = bridge.execute(
            tenant_id=request.tenant_id,
            user_id=request.user_id,
            operation_id=reg.operation_id,
            expected_revision=reg.revision,
        )
        extra_receipts.append(rcpt)

    return primary_result.model_copy(
        update={
            "proposals": (*primary_result.proposals, *extra_proposals),
            "receipts": (*primary_result.receipts, *extra_receipts),
            "reply": "\n\n".join(
                [
                    primary_result.reply,
                    *[
                        receipt.message
                        for receipt in extra_receipts
                        if receipt.reason == "reminder_already_exists"
                        and receipt.message not in primary_result.reply
                    ],
                ]
            ),
        }
    )


def run_life_agent_request(
    *,
    engine: Engine,
    checkpoints_path: Path,
    request: HostRequest,
    model: TaskModel | None = None,
    memory: MemoryProvider | None = None,
    skill_store: SkillCatalogStore | None = None,
    skill_router: SkillRouter | None = None,
    decision_router: GeminiDecisionRouter | None = None,
    conversation_history: Sequence[ConversationExchange] = (),
    context_assembler: HostContextAssembler | None = None,
    metrics_store: RequestMetricsStore | None = None,
    on_event: ProgressEmitter | None = None,
    clock: Callable[[], datetime] = _utc_now,
    approval_ttl: timedelta = timedelta(minutes=15),
    preset_store: PresetStore | None = None,
    planning_budget: PlanningBudget | None = None,
    on_calendar_read: Callable[[CalendarReadEvidence], None] | None = None,
    agent_tools: AgentToolProvider | None = None,
    on_external_context: Callable[[], None] | None = None,
) -> RunOutcome:
    """Run Life Agent via LangGraph and return either a final result or pending approval."""
    thread_id = scoped_thread_id(
        tenant_id=request.tenant_id,
        user_id=request.user_id,
        agent_id=request.agent_id,
        request_key=request.request_key,
    )
    bridge = LocalHostBridge(engine, clock=clock, approval_ttl=approval_ttl)

    try:
        tool_catalog = agent_tools.catalog(request) if agent_tools is not None else ""
        if len(tool_catalog) > 6_000:
            raise ValueError("Tool catalog exceeds its context limit.")
    except Exception:
        tool_catalog = ""
        if on_event is not None:
            on_event({"step": "tools_unavailable", "label": "MCP tools unavailable; continuing"})
    budget = planning_budget or PlanningBudget(
        deadline=request.deadline, now=clock(), tool_planning=bool(tool_catalog)
    )

    # Single-call Gemini Decision 2 check (cloud_allowed only): skill choice + action intent.
    pre_skill_id: str | None = None
    allow_auto_tasks: bool | None = None
    allow_auto_reminders: bool | None = None
    decision_ran = False
    if (
        decision_router is not None
        and decision_router.configured
        and request.privacy_policy == "cloud_allowed"
        and request.mode == "execute"
    ):
        enabled_menu = (
            skill_store.enabled_summaries(
                tenant_id=request.tenant_id,
                user_id=request.user_id,
                agent_id=request.agent_id,
            )
            if skill_store is not None
            else []
        )
        history_context = format_conversation_history(conversation_history)
        budget.before_step("routing")
        decision = decision_router.decide(
            text=request.text,
            enabled_skills=enabled_menu,
            privacy_policy=request.privacy_policy,
            history_context=history_context or None,
        )
        if metrics_store is not None:
            metrics_store.record(
                request_id=request.request_id,
                tenant_id=request.tenant_id,
                user_id=request.user_id,
                purpose="routing",
                phase="intent_routing",
                timeout_seconds=DECISION_TIMEOUT_SECONDS,
                configured_attempts=1,
                status_code=decision.status_code,
                provider="Google Decision",
                model=decision.model_name,
                status="failed" if decision.error_category else "ok",
                elapsed_ms=decision.elapsed_ms,
                input_tokens=decision.input_tokens,
                output_tokens=None,
                cached_tokens=decision.cached_tokens,
                retry_count=0,
                error_category=decision.error_category,
                section_chars={
                    "user_request": len(request.text),
                    "history": len(history_context),
                },
                now=clock(),
            )
        budget.before_step("checkpoint")
        if decision.action_intent is not None:
            decision_ran = True
            pre_skill_id = decision.skill_id
            allow_auto_tasks = decision.allow_auto_tasks
            allow_auto_reminders = decision.allow_auto_reminders

    def _resolve_skill(req: HostRequest, active_model: TaskModel) -> tuple[str | None, str | None]:
        if skill_store is None:
            return None, None
        if decision_ran:
            guidance = skill_store.load_verified_guidance(
                tenant_id=req.tenant_id,
                user_id=req.user_id,
                agent_id=req.agent_id,
                skill_id=pre_skill_id,
            )
            if guidance is None or pre_skill_id is None:
                return None, None
            menu = skill_store.enabled_summaries(
                tenant_id=req.tenant_id, user_id=req.user_id, agent_id=req.agent_id
            )
            name = next((s.name for s in menu if s.skill_id == pre_skill_id), pre_skill_id)
            return name, guidance
        if skill_store.enabled_summaries(
            tenant_id=req.tenant_id, user_id=req.user_id, agent_id=req.agent_id
        ) and (skill_router is not None or hasattr(active_model, "select_skill")):
            budget.before_step("routing")
        return skill_store.resolve_skill_and_guidance(
            req,
            active_model,
            router=skill_router,
            history_context=format_conversation_history(conversation_history) or None,
            metric_sink=_record_plan_metric if metrics_store is not None else None,
        )

    def _record_plan_metric(data: dict[str, Any]) -> None:
        if metrics_store is None:
            return
        metrics_store.record(
            request_id=request.request_id,
            tenant_id=request.tenant_id,
            user_id=request.user_id,
            purpose=str(data.get("purpose", "planning")),
            provider=str(data.get("provider", "unknown")),
            model=str(data.get("model", "unknown")),
            status=str(data.get("status", "ok")),
            elapsed_ms=data.get("elapsed_ms"),
            input_tokens=data.get("input_tokens"),
            output_tokens=data.get("output_tokens"),
            cached_tokens=data.get("cached_tokens"),
            retry_count=data.get("retry_count"),
            error_category=data.get("error_category"),
            section_chars=data.get("section_chars"),
            phase=data.get("phase"),
            timeout_seconds=data.get("timeout_seconds"),
            status_code=data.get("status_code"),
            configured_attempts=data.get("configured_attempts"),
            now=clock(),
        )

    def _read_calendar(req: HostRequest, day: str) -> str | None:
        nonlocal external_calendar_data_seen
        budget.before_step("calendar")
        result = assembler.build_records_context(
            req,
            calendar_date=day,
            metric_sink=_record_plan_metric if metrics_store is not None else None,
        )
        evidence = calendar_read_evidence(result, observed_at=clock())
        if evidence is not None:
            external_calendar_data_seen = evidence.status in {"ok", "partial"}
            if on_calendar_read is not None:
                on_calendar_read(evidence)
        budget.before_step("checkpoint")
        return result

    def _read_mcp(tool: AgentToolRead) -> str:
        budget.before_step("mcp")
        started = time.perf_counter()
        status = "unavailable"
        try:
            if agent_tools is None:
                raise ValueError
            data = json.loads(agent_tools.read(request, tool))
            status = data.get("status", "unavailable")
        except PlanningBudgetError:
            raise
        except Exception:
            data = {"status": "unavailable", "message": "MCP read is unavailable."}
        finally:
            _record_plan_metric(
                {
                    "purpose": "mcp",
                    "phase": "mcp_read",
                    "provider": "host_mcp",
                    "model": "none",
                    "status": status,
                    "elapsed_ms": (time.perf_counter() - started) * 1000,
                    "timeout_seconds": 12,
                }
            )
        budget.before_step("checkpoint")
        return json.dumps(
            {
                "connector_id": tool.connector_id,
                "tool_name": tool.tool_name,
                "mode": tool.mode,
                "result": data,
            },
            ensure_ascii=False,
        )

    resolver = _resolve_skill if skill_store is not None else None
    external_calendar_data_seen = False
    assembler = context_assembler or HostContextAssembler(engine=engine, clock=clock)
    agent = LifeAgent(
        model=model or ScriptedModel(),
        memory=memory or FakeMemoryProvider(),
        skill_guidance_resolver=resolver,
        on_event=on_event,
        allow_auto_tasks=allow_auto_tasks,
        allow_auto_reminders=allow_auto_reminders,
        personal_context=ProfileStore(engine).agent_context,
        personality_guidance=(preset_store or PresetStore(engine))
        .get(tenant_id=request.tenant_id, user_id=request.user_id, agent_id=request.agent_id)
        .guidance(),
        current_records_context=assembler.build_records_context,
        calendar_context=_read_calendar,
        before_step=budget.before_step,
        mcp_catalog=tool_catalog or None,
        mcp_reader=_read_mcp if tool_catalog else None,
        on_external_context=on_external_context,
        external_context_used=lambda: external_calendar_data_seen,
        conversation_history=conversation_history,
        metric_sink=_record_plan_metric if metrics_store is not None else None,
    )
    config: dict[str, Any] = {"configurable": {"thread_id": thread_id}}

    def _record_reply_correction(category: str) -> None:
        if metrics_store is not None:
            metrics_store.record_reply_correction(
                category,
                tenant_id=request.tenant_id,
                user_id=request.user_id,
            )

    on_correction = _record_reply_correction if metrics_store is not None else None
    with open_checkpointer(checkpoints_path) as saver:
        graph = build_life_agent_graph(
            agent=agent,
            bridge=bridge,
            checkpointer=saver,
            on_event=on_event,
            on_reply_correction=on_correction,
        )
        existing_snapshot = graph.get_state(config)
        if existing_snapshot.values:
            assert_checkpoint_owner(
                existing_snapshot.values,
                tenant_id=request.tenant_id,
                user_id=request.user_id,
                agent_id=request.agent_id,
            )
            raw_proposal = existing_snapshot.values.get("proposal_json")
            if not raw_proposal:
                return RunOutcome(
                    result=state_to_result(existing_snapshot.values),  # type: ignore[arg-type]
                    thread_id=thread_id,
                    replayed=True,
                    used_skill=existing_snapshot.values.get("used_skill"),
                    suggested_tasks=tuple(existing_snapshot.values.get("suggested_tasks") or ()),
                    suggested_reminders=tuple(
                        existing_snapshot.values.get("suggested_reminders") or ()
                    ),
                )
            # Re-verify request key intent via host DB before returning cached graph state.
            proposal = ProposedAction.model_validate_json(raw_proposal)
            reg = bridge.register_and_check(request, proposal)
            if reg.existing_receipt is not None:
                merged = dict(existing_snapshot.values)
                merged["receipt_json"] = reg.existing_receipt.model_dump_json()
                merged["status"] = (
                    "completed" if reg.existing_receipt.state == "verified" else "failed"
                )
                merged["reply"] = reg.existing_receipt.message
                replayed_res = _collect_replayed_extras(
                    bridge=bridge,
                    request=request,
                    raw_extras_json=existing_snapshot.values.get("extra_proposals_json"),
                    primary_result=state_to_result(merged),  # type: ignore[arg-type]
                )
                return RunOutcome(
                    result=replayed_res,
                    thread_id=thread_id,
                    approval_id=reg.approval_id,
                    revision=reg.revision,
                    replayed=True,
                    used_skill=existing_snapshot.values.get("used_skill"),
                    suggested_tasks=tuple(existing_snapshot.values.get("suggested_tasks") or ()),
                    suggested_reminders=tuple(
                        existing_snapshot.values.get("suggested_reminders") or ()
                    ),
                )
            if existing_snapshot.next:
                return RunOutcome(
                    result=AgentResult(
                        request_id=request.request_id,
                        status="awaiting_approval",
                        proposals=(proposal,),
                        receipts=(),
                        unresolved=("Awaiting explicit user approval.",),
                        reply=f"Approval required before saving '{request.text}'.",
                    ),
                    thread_id=thread_id,
                    approval_id=reg.approval_id,
                    revision=reg.revision,
                    replayed=True,
                    used_skill=existing_snapshot.values.get("used_skill"),
                    suggested_tasks=tuple(existing_snapshot.values.get("suggested_tasks") or ()),
                    suggested_reminders=tuple(
                        existing_snapshot.values.get("suggested_reminders") or ()
                    ),
                )

        initial_state: dict[str, Any] = {
            "tenant_id": request.tenant_id,
            "user_id": request.user_id,
            "agent_id": request.agent_id,
            "account_id": request.account_id,
            "request_id": request.request_id,
            "request_key": request.request_key,
            "mode": request.mode,
            "timezone": request.timezone,
            "text": request.text,
            "privacy_policy": request.privacy_policy,
            "unresolved": [],
        }
        output = graph.invoke(initial_state, config=config)
        used_skill = output.get("used_skill")
        suggested_tasks = tuple(output.get("suggested_tasks") or ())
        suggested_reminders = tuple(output.get("suggested_reminders") or ())
        if "__interrupt__" in output:
            proposal = ProposedAction.model_validate_json(output["proposal_json"])
            model_reply = output.get("reply")
            pending_reply = (
                f"{model_reply} (Approval required before saving.)"
                if isinstance(model_reply, str) and model_reply.strip()
                else f"Approval required before saving '{request.text}'."
            )
            primary_pending = AgentResult(
                request_id=request.request_id,
                status="awaiting_approval",
                proposals=(proposal,),
                receipts=(),
                unresolved=("Awaiting explicit user approval.",),
                reply=pending_reply,
            )
            # Issue #3 fix: also stage tasks 2..5 for approval instead of dropping them.
            staged_result = _execute_extra_proposals(
                bridge=bridge,
                request=request,
                raw_extras_json=output.get("extra_proposals_json"),
                primary_result=primary_pending,
                on_event=on_event,
                stage_only=True,
            )
            return RunOutcome(
                result=staged_result,
                thread_id=thread_id,
                approval_id=output.get("approval_id"),
                revision=output.get("revision"),
                replayed=bool(output.get("replayed", False)),
                used_skill=used_skill,
                suggested_tasks=suggested_tasks,
                suggested_reminders=suggested_reminders,
            )
        final_result = _execute_extra_proposals(
            bridge=bridge,
            request=request,
            raw_extras_json=output.get("extra_proposals_json"),
            primary_result=state_to_result(output),
            on_event=on_event,
        )
        if request.mode == "execute" and final_result.status == "completed":
            has_verified = any(r.state == "verified" for r in final_result.receipts)
            checked_reply = ensure_honest_reply(
                final_result.reply,
                has_verified_receipt=has_verified,
                on_correction=on_correction,
            )
            if checked_reply != final_result.reply:
                final_result = final_result.model_copy(update={"reply": checked_reply})
        return RunOutcome(
            result=final_result,
            thread_id=thread_id,
            approval_id=output.get("approval_id"),
            revision=output.get("revision"),
            replayed=bool(output.get("replayed", False)),
            used_skill=used_skill,
            suggested_tasks=suggested_tasks,
            suggested_reminders=suggested_reminders,
        )


def resume_life_agent_approval(
    *,
    engine: Engine,
    checkpoints_path: Path,
    tenant_id: str,
    user_id: str,
    actor_id: str,
    agent_id: str,
    approval_id: str,
    expected_revision: int,
    decision: ApprovalDecision,
    model: TaskModel | None = None,
    memory: MemoryProvider | None = None,
    clock: Callable[[], datetime] = _utc_now,
) -> RunOutcome:
    """Record an authenticated decision in `host.db`, then resume its scoped checkpoint."""
    now = clock()
    ticket = decide_approval(
        engine,
        tenant_id=tenant_id,
        user_id=user_id,
        actor_id=actor_id,
        approval_id=approval_id,
        expected_revision=expected_revision,
        decision=decision,
        now=now,
    )
    with engine.connect() as conn:
        op = get_operation_conn(
            conn,
            tenant_id=tenant_id,
            user_id=user_id,
            operation_id=ticket.operation_id,
        )
    if op.agent_id != agent_id:
        raise NotFoundError("Operation not found for this agent.")

    thread_id = scoped_thread_id(
        tenant_id=tenant_id,
        user_id=user_id,
        agent_id=agent_id,
        request_key=op.request_key,
    )
    bridge = LocalHostBridge(engine, clock=clock)
    agent = LifeAgent(
        model=model or ScriptedModel(),
        memory=memory or FakeMemoryProvider(),
        personal_context=ProfileStore(engine).agent_context,
    )
    config: dict[str, Any] = {"configurable": {"thread_id": thread_id}}

    with open_checkpointer(checkpoints_path) as saver:
        graph = build_life_agent_graph(agent=agent, bridge=bridge, checkpointer=saver)
        snapshot = graph.get_state(config)
        if not snapshot.values:
            # Checkpoint lost or absent: still execute safely from the authoritative host ledger!
            receipt = bridge.execute(
                tenant_id=tenant_id,
                user_id=user_id,
                operation_id=op.operation_id,
                expected_revision=expected_revision,
            )
            proposal = ProposedAction(
                operation_id=op.operation_id,
                revision=op.revision,
                tool_name=op.tool_name,
                provider=op.provider,
                account_id=op.account_id,
                expected_resource_version=op.expected_resource_version,
                sources=("user",),
                canonical_args_json=op.canonical_args_json,
            )
            return RunOutcome(
                result=AgentResult(
                    request_id=op.request_id,
                    status="completed" if receipt.state == "verified" else "failed",
                    proposals=(proposal,),
                    receipts=(receipt,),
                    unresolved=() if receipt.state == "verified" else (receipt.reason,),
                    reply=receipt.message,
                ),
                thread_id=thread_id,
                approval_id=approval_id,
                revision=expected_revision,
            )

        assert_checkpoint_owner(
            snapshot.values,
            tenant_id=tenant_id,
            user_id=user_id,
            agent_id=agent_id,
        )
        output = graph.invoke(Command(resume={"decision": decision}), config=config)
        return RunOutcome(
            result=state_to_result(output),
            thread_id=thread_id,
            approval_id=approval_id,
            revision=expected_revision,
        )
