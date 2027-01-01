"""Minimal LangGraph workflow for Life Agent (Phase 1D).

Nodes:
  interpret -> register_proposal -> (preview/done | review_gate -> execute) -> respond

Safety invariants:
- `review_gate` contains zero side effects; it only calls `interrupt(...)`.
- A checkpoint never grants permission: `execute` checks existing receipts and
  always defers authorization + execution to `HostBridge.execute`.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, Literal, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from agent_platform.agents.life_agent.agent import (
    HostBridge,
    LifeAgent,
    ProgressEmitter,
    ensure_honest_reply,
)
from agent_platform.shared.contracts import (
    ActionReceipt,
    AgentResult,
    HostRequest,
    ProposedAction,
)


class _LifeAgentInput(TypedDict):
    """Required caller/host-supplied state fields present at graph entry."""

    tenant_id: str
    user_id: str
    agent_id: str
    account_id: str
    request_id: str
    request_key: str
    mode: str
    timezone: str
    text: str
    privacy_policy: str


class LifeAgentState(_LifeAgentInput, total=False):
    """Minimal JSON-safe graph state persisted in `checkpoints.db`."""

    reply: str
    proposal_json: str | None
    extra_proposals_json: str | None
    used_skill: str | None
    suggested_tasks: list[str]
    suggested_reminders: list[dict[str, str]]
    operation_id: str
    revision: int
    policy: str
    op_state: str
    replayed: bool
    approval_id: str | None
    approval_expires_at: str | None
    receipt_json: str | None
    status: str
    review_decision: str | None
    unresolved: list[str]


def _state_to_request(state: LifeAgentState) -> HostRequest:
    """Reconstruct the validated HostRequest from required graph entry fields."""
    return HostRequest(
        request_id=state["request_id"],
        correlation_id=state["request_id"],
        session_id="graph",
        tenant_id=state["tenant_id"],
        user_id=state["user_id"],
        actor_id=state["user_id"],
        agent_id=state["agent_id"],
        account_id=state["account_id"],
        source="cli",
        mode="preview" if state["mode"] == "preview" else "execute",
        request_key=state["request_key"],
        timezone=state["timezone"],
        text=state["text"],
        privacy_policy=(
            "cloud_allowed" if state.get("privacy_policy") == "cloud_allowed" else "local_only"
        ),
    )


def _require_str(state: LifeAgentState, key: str) -> str:
    value = state.get(key)
    if not isinstance(value, str):
        raise ValueError(f"Graph state missing required field: {key}")
    return value


def _require_int(state: LifeAgentState, key: str) -> int:
    value = state.get(key)
    if not isinstance(value, int):
        raise ValueError(f"Graph state missing required field: {key}")
    return value


def build_life_agent_graph(
    *,
    agent: LifeAgent,
    bridge: HostBridge,
    checkpointer: BaseCheckpointSaver[Any],
    on_event: ProgressEmitter | None = None,
    on_reply_correction: Callable[[str], None] | None = None,
) -> Any:
    """Compile the Phase 1D LangGraph workflow with an injected host and checkpointer."""

    def _emit(step: str, label: str) -> None:
        if on_event is not None:
            on_event({"step": step, "label": label})

    def interpret_node(state: LifeAgentState) -> dict[str, Any]:
        plan = agent.plan_request(_state_to_request(state))
        extras_json = (
            json.dumps([p.model_dump(mode="json") for p in plan.extra_proposals])
            if plan.extra_proposals
            else None
        )
        return {
            "reply": plan.reply,
            "proposal_json": plan.proposal.model_dump_json() if plan.proposal is not None else None,
            "extra_proposals_json": extras_json,
            "used_skill": plan.used_skill,
            "suggested_tasks": list(plan.suggested_tasks),
            "suggested_reminders": list(plan.suggested_reminders),
        }

    def route_after_interpret(state: LifeAgentState) -> Literal["register", "respond"]:
        if not state.get("proposal_json"):
            return "respond"
        return "register"

    def register_node(state: LifeAgentState) -> dict[str, Any]:
        proposal = ProposedAction.model_validate_json(_require_str(state, "proposal_json"))
        request = _state_to_request(state)
        registered = bridge.register_and_check(request, proposal)
        bound_proposal = ProposedAction(
            operation_id=registered.operation_id,
            revision=registered.revision,
            tool_name=registered.tool_name,
            provider=proposal.provider,
            account_id=request.account_id,
            expected_resource_version=proposal.expected_resource_version,
            sources=proposal.sources,
            canonical_args_json=registered.canonical_args_json,
        )
        return {
            "proposal_json": bound_proposal.model_dump_json(),
            "operation_id": registered.operation_id,
            "revision": registered.revision,
            "policy": registered.policy,
            "op_state": registered.state,
            "replayed": registered.replayed,
            "approval_id": registered.approval_id,
            "approval_expires_at": registered.approval_expires_at,
            "receipt_json": (
                registered.existing_receipt.model_dump_json()
                if registered.existing_receipt is not None
                else None
            ),
        }

    def route_after_register(
        state: LifeAgentState,
    ) -> Literal["respond", "review_gate", "execute"]:
        if state.get("receipt_json") is not None:
            return "respond"
        if state["mode"] == "preview":
            return "respond"
        if state.get("policy") == "deny":
            return "execute"
        if state.get("op_state") in {"declined", "cancelled", "superseded", "verified"}:
            return "execute"
        if state.get("op_state") == "needs_approval":
            return "review_gate"
        return "execute"

    def review_gate_node(state: LifeAgentState) -> dict[str, Any]:
        # Side-effect-free pause: only emits sanitized metadata to the host caller.
        # Check for an already-committed receipt first on every resume.
        operation_id = _require_str(state, "operation_id")
        existing = bridge.get_receipt(
            tenant_id=state["tenant_id"],
            user_id=state["user_id"],
            operation_id=operation_id,
        )
        if existing is not None:
            return {"receipt_json": existing.model_dump_json()}

        payload = {
            "approval_id": state.get("approval_id"),
            "operation_id": operation_id,
            "revision": _require_int(state, "revision"),
            "expires_at": state.get("approval_expires_at"),
            "proposal": _require_str(state, "proposal_json"),
        }
        resumed = interrupt(payload)
        decision = resumed.get("decision") if isinstance(resumed, dict) else None
        return {"review_decision": str(decision) if decision is not None else None}

    def execute_node(state: LifeAgentState) -> dict[str, Any]:
        # Always check for an existing verified receipt before executing.
        raw_prop = state.get("proposal_json")
        label = "Saving task"
        if raw_prop:
            try:
                if json.loads(raw_prop).get("tool_name") == "reminders.create":
                    label = "Setting reminder"
            except ValueError, TypeError:
                pass
        _emit("saving", label)
        operation_id = _require_str(state, "operation_id")
        existing = bridge.get_receipt(
            tenant_id=state["tenant_id"],
            user_id=state["user_id"],
            operation_id=operation_id,
        )
        if existing is not None and existing.state in {"verified", "blocked"}:
            return {"receipt_json": existing.model_dump_json()}

        receipt = bridge.execute(
            tenant_id=state["tenant_id"],
            user_id=state["user_id"],
            operation_id=operation_id,
            expected_revision=_require_int(state, "revision"),
        )
        return {"receipt_json": receipt.model_dump_json()}

    def respond_node(state: LifeAgentState) -> dict[str, Any]:
        raw_receipt = state.get("receipt_json")
        if raw_receipt is None:
            if not state.get("proposal_json"):
                safe_reply = ensure_honest_reply(
                    state.get("reply") or "",
                    has_verified_receipt=False,
                    on_correction=on_reply_correction,
                )
                return {
                    "status": "completed",
                    "reply": safe_reply,
                    "unresolved": [],
                }
            if state["mode"] == "preview":
                base_reply = state.get("reply")
                preview_reply = (
                    f"{base_reply} (Preview only — no task was saved.)"
                    if base_reply
                    else f"Preview created for '{state['text']}'. No task was saved."
                )
                return {
                    "status": "completed",
                    "reply": preview_reply,
                    "unresolved": [],
                }
            return {
                "status": "awaiting_approval",
                "reply": f"Approval required before saving '{state['text']}'.",
                "unresolved": ["Awaiting explicit user approval."],
            }

        receipt = ActionReceipt.model_validate_json(raw_receipt)
        if receipt.state == "verified":
            base_reply = (state.get("reply") or "").strip()
            return {
                "status": "completed",
                "reply": receipt.message
                if receipt.reason == "reminder_already_exists"
                else base_reply or receipt.message,
                "unresolved": [],
            }
        if receipt.state == "needs_approval":
            return {
                "status": "awaiting_approval",
                "reply": receipt.message,
                "unresolved": ["Awaiting explicit user approval."],
            }
        return {
            "status": "failed",
            "reply": receipt.message,
            "unresolved": [receipt.reason],
        }

    graph = StateGraph(LifeAgentState)
    graph.add_node("interpret", interpret_node)
    graph.add_node("register", register_node)
    graph.add_node("review_gate", review_gate_node)
    graph.add_node("execute", execute_node)
    graph.add_node("respond", respond_node)

    graph.add_edge(START, "interpret")
    graph.add_conditional_edges("interpret", route_after_interpret)
    graph.add_conditional_edges("register", route_after_register)
    graph.add_edge("review_gate", "execute")
    graph.add_edge("execute", "respond")
    graph.add_edge("respond", END)

    return graph.compile(checkpointer=checkpointer)


def state_to_result(state: LifeAgentState) -> AgentResult:
    """Convert final or interrupted LangGraph state into a versioned AgentResult."""
    raw_proposal = state.get("proposal_json")
    proposals = (ProposedAction.model_validate_json(raw_proposal),) if raw_proposal else ()
    raw_receipt = state.get("receipt_json")
    receipts = (ActionReceipt.model_validate_json(raw_receipt),) if raw_receipt else ()
    raw_status = state.get("status")
    status: Literal["completed", "awaiting_approval", "partial", "failed", "cancelled"]
    if raw_status in {"completed", "awaiting_approval", "partial", "failed", "cancelled"}:
        status = raw_status  # type: ignore[assignment]
    else:
        status = "awaiting_approval"
    return AgentResult(
        request_id=state["request_id"],
        status=status,
        proposals=proposals,
        receipts=receipts,
        unresolved=tuple(state.get("unresolved") or ()),
        reply=state.get("reply") or "",
    )
