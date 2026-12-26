"""Concrete local host runtime connecting `host.db`, `checkpoints.db`, and Life Agent."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from langgraph.types import Command
from sqlalchemy import Engine, and_, select

from agent_platform.adapters.models.scripted import ScriptedModel
from agent_platform.agents.life_agent.agent import LifeAgent, RegisteredAction, TaskModel
from agent_platform.agents.life_agent.harness import build_life_agent_graph, state_to_result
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
from agent_platform.host.errors import NotFoundError
from agent_platform.host.memory.fake import FakeMemoryProvider, MemoryProvider
from agent_platform.host.operations.service import (
    get_latest_receipt_conn,
    get_operation_conn,
    get_operation_outcome,
    register_request_operation,
)
from agent_platform.host.permissions.policy import evaluate_policy
from agent_platform.host.storage.schema import approvals
from agent_platform.host.tools.executor import execute_operation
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


def run_life_agent_request(
    *,
    engine: Engine,
    checkpoints_path: Path,
    request: HostRequest,
    model: TaskModel | None = None,
    memory: MemoryProvider | None = None,
    clock: Callable[[], datetime] = _utc_now,
    approval_ttl: timedelta = timedelta(minutes=15),
) -> RunOutcome:
    """Run Life Agent via LangGraph and return either a final result or pending approval."""
    thread_id = scoped_thread_id(
        tenant_id=request.tenant_id,
        user_id=request.user_id,
        agent_id=request.agent_id,
        request_key=request.request_key,
    )
    bridge = LocalHostBridge(engine, clock=clock, approval_ttl=approval_ttl)
    agent = LifeAgent(model=model or ScriptedModel(), memory=memory or FakeMemoryProvider())
    config: dict[str, Any] = {"configurable": {"thread_id": thread_id}}

    with open_checkpointer(checkpoints_path) as saver:
        graph = build_life_agent_graph(agent=agent, bridge=bridge, checkpointer=saver)
        existing_snapshot = graph.get_state(config)
        if existing_snapshot.values:
            assert_checkpoint_owner(
                existing_snapshot.values,
                tenant_id=request.tenant_id,
                user_id=request.user_id,
                agent_id=request.agent_id,
            )
            # Re-verify request key intent via host DB before returning cached graph state.
            proposal = ProposedAction.model_validate_json(existing_snapshot.values["proposal_json"])
            reg = bridge.register_and_check(request, proposal)
            if reg.existing_receipt is not None:
                merged = dict(existing_snapshot.values)
                merged["receipt_json"] = reg.existing_receipt.model_dump_json()
                merged["status"] = (
                    "completed" if reg.existing_receipt.state == "verified" else "failed"
                )
                merged["reply"] = reg.existing_receipt.message
                return RunOutcome(
                    result=state_to_result(merged),  # type: ignore[arg-type]
                    thread_id=thread_id,
                    approval_id=reg.approval_id,
                    revision=reg.revision,
                    replayed=True,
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
        if "__interrupt__" in output:
            proposal = ProposedAction.model_validate_json(output["proposal_json"])
            model_reply = output.get("reply")
            pending_reply = (
                f"{model_reply} (Approval required before saving.)"
                if isinstance(model_reply, str) and model_reply.strip()
                else f"Approval required before saving '{request.text}'."
            )
            return RunOutcome(
                result=AgentResult(
                    request_id=request.request_id,
                    status="awaiting_approval",
                    proposals=(proposal,),
                    receipts=(),
                    unresolved=("Awaiting explicit user approval.",),
                    reply=pending_reply,
                ),
                thread_id=thread_id,
                approval_id=output.get("approval_id"),
                revision=output.get("revision"),
                replayed=bool(output.get("replayed", False)),
            )
        return RunOutcome(
            result=state_to_result(output),
            thread_id=thread_id,
            approval_id=output.get("approval_id"),
            revision=output.get("revision"),
            replayed=bool(output.get("replayed", False)),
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
    agent = LifeAgent(model=model or ScriptedModel(), memory=memory or FakeMemoryProvider())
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
