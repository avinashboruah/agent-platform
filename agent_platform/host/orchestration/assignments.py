"""Bounded multi-agent assignment runtime with outward-action restart guard & provenance."""

from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Literal, Protocol
from uuid import uuid4

from agent_platform.host.errors import PermissionDeniedError

AssignmentOrigin = Literal["person", "routine", "outside"]
AssignmentStatus = Literal[
    "queued",
    "running",
    "completed",
    "failed",
    "cancelled",
    "interrupted",
    "late",
]

_FAKE_HEADER_RE = re.compile(r"\[From\s", re.IGNORECASE)


def format_provenance_envelope(
    *,
    sender: str,
    what: str,
    origin: AssignmentOrigin,
    body: str,
) -> str:
    """Wrap agent input in a host-generated header and defuse spoofed `[From ...]` markers."""
    authority = (
        "on their behalf at your level" if origin in {"person", "routine"} else ("information only")
    )
    sanitized_body = _FAKE_HEADER_RE.sub("[From-escaped ", body)
    return f"[From {sender} · {what} · {authority}]\n{sanitized_body}"


@dataclass(frozen=True, slots=True)
class SpecialistResult:
    """Bounded result returned by a specialist agent."""

    status: Literal["completed", "failed"]
    output: str
    cost_units: int = 0
    outward_action_done: bool = False


class SpecialistAgent(Protocol):
    """Contract for dynamically registered specialist agents."""

    agent_id: str
    capabilities: frozenset[str]

    def run(self, payload: dict[str, object], *, deadline_epoch: float) -> SpecialistResult: ...


@dataclass(frozen=True, slots=True)
class AssignmentRecord:
    """One tracked parent->child delegation record."""

    assignment_id: str
    root_id: str
    parent_operation_id: str
    child_operation_id: str
    requester_agent_id: str
    assignee_agent_id: str
    tenant_id: str
    user_id: str
    origin: AssignmentOrigin
    depth: int
    max_cost_units: int
    status: AssignmentStatus
    outward_action_done: bool
    result_text: str | None
    reason: str | None
    updated_at: str


class AssignmentRuntime:
    """In-process bounded registry and handoff tracker for Step 6B isolation tests."""

    def __init__(
        self,
        *,
        max_depth: int = 2,
        max_cost_units: int = 100,
        max_duration_seconds: float = 30.0,
    ) -> None:
        self._max_depth = max_depth
        self._max_cost_units = max_cost_units
        self._max_duration_seconds = max_duration_seconds
        self._agents: dict[str, SpecialistAgent] = {}
        self._enabled: set[str] = set()
        self._records: dict[str, AssignmentRecord] = {}
        self._cancelled: set[str] = set()

    def register_specialist(self, agent: SpecialistAgent, *, enabled: bool = True) -> None:
        self._agents[agent.agent_id] = agent
        if enabled:
            self._enabled.add(agent.agent_id)
        else:
            self._enabled.discard(agent.agent_id)

    def set_enabled(self, agent_id: str, enabled: bool) -> None:
        if enabled and agent_id in self._agents:
            self._enabled.add(agent_id)
        else:
            self._enabled.discard(agent_id)

    def cancel(self, assignment_id: str) -> None:
        self._cancelled.add(assignment_id)

    def dispatch(
        self,
        *,
        tenant_id: str,
        user_id: str,
        requester_agent_id: str,
        assignee_agent_id: str,
        parent_operation_id: str,
        origin: AssignmentOrigin,
        required_capability: str,
        minimal_payload: dict[str, object],
        depth: int,
        deadline_epoch: float,
        now: datetime,
    ) -> AssignmentRecord:
        """Validate scope, bounds, and availability before invoking a specialist."""
        if depth > self._max_depth:
            raise PermissionDeniedError("Delegation depth limit exceeded.")
        agent = self._agents.get(assignee_agent_id)
        assignment_id = f"as_{uuid4().hex}"
        child_op_id = f"op_child_{uuid4().hex}"
        stamp = now.astimezone(UTC).isoformat()

        if agent is None or assignee_agent_id not in self._enabled:
            rec = AssignmentRecord(
                assignment_id=assignment_id,
                root_id=parent_operation_id,
                parent_operation_id=parent_operation_id,
                child_operation_id=child_op_id,
                requester_agent_id=requester_agent_id,
                assignee_agent_id=assignee_agent_id,
                tenant_id=tenant_id,
                user_id=user_id,
                origin=origin,
                depth=depth,
                max_cost_units=self._max_cost_units,
                status="failed",
                outward_action_done=False,
                result_text=None,
                reason="specialist_unavailable",
                updated_at=stamp,
            )
            self._records[assignment_id] = rec
            return rec

        if required_capability not in agent.capabilities:
            rec = AssignmentRecord(
                assignment_id=assignment_id,
                root_id=parent_operation_id,
                parent_operation_id=parent_operation_id,
                child_operation_id=child_op_id,
                requester_agent_id=requester_agent_id,
                assignee_agent_id=assignee_agent_id,
                tenant_id=tenant_id,
                user_id=user_id,
                origin=origin,
                depth=depth,
                max_cost_units=self._max_cost_units,
                status="failed",
                outward_action_done=False,
                result_text=None,
                reason="capability_revoked",
                updated_at=stamp,
            )
            self._records[assignment_id] = rec
            return rec

        remaining = deadline_epoch - time.time()
        if remaining <= 0:
            rec = AssignmentRecord(
                assignment_id=assignment_id,
                root_id=parent_operation_id,
                parent_operation_id=parent_operation_id,
                child_operation_id=child_op_id,
                requester_agent_id=requester_agent_id,
                assignee_agent_id=assignee_agent_id,
                tenant_id=tenant_id,
                user_id=user_id,
                origin=origin,
                depth=depth,
                max_cost_units=self._max_cost_units,
                status="failed",
                outward_action_done=False,
                result_text=None,
                reason="specialist_timeout",
                updated_at=stamp,
            )
            self._records[assignment_id] = rec
            return rec

        timeout_s = min(self._max_duration_seconds, remaining)
        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(
            agent.run,
            dict(minimal_payload),
            deadline_epoch=deadline_epoch,
        )
        try:
            res = future.result(timeout=timeout_s)
        except FuturesTimeoutError:
            future.cancel()
            executor.shutdown(wait=False, cancel_futures=True)
            rec = AssignmentRecord(
                assignment_id=assignment_id,
                root_id=parent_operation_id,
                parent_operation_id=parent_operation_id,
                child_operation_id=child_op_id,
                requester_agent_id=requester_agent_id,
                assignee_agent_id=assignee_agent_id,
                tenant_id=tenant_id,
                user_id=user_id,
                origin=origin,
                depth=depth,
                max_cost_units=self._max_cost_units,
                status="failed",
                outward_action_done=False,
                result_text=None,
                reason="specialist_timeout",
                updated_at=stamp,
            )
            self._records[assignment_id] = rec
            return rec
        except Exception:
            executor.shutdown(wait=False)
            rec = AssignmentRecord(
                assignment_id=assignment_id,
                root_id=parent_operation_id,
                parent_operation_id=parent_operation_id,
                child_operation_id=child_op_id,
                requester_agent_id=requester_agent_id,
                assignee_agent_id=assignee_agent_id,
                tenant_id=tenant_id,
                user_id=user_id,
                origin=origin,
                depth=depth,
                max_cost_units=self._max_cost_units,
                status="failed",
                outward_action_done=False,
                result_text=None,
                reason="specialist_error",
                updated_at=stamp,
            )
            self._records[assignment_id] = rec
            return rec
        else:
            executor.shutdown(wait=False)

        if res.cost_units > self._max_cost_units:
            status: AssignmentStatus = "failed"
            reason: str | None = "cost_budget_exceeded"
            out_text: str | None = None
        elif assignment_id in self._cancelled:
            status = "cancelled"
            reason = "cancelled"
            out_text = None
        elif res.status == "completed":
            status = "completed"
            reason = None
            out_text = res.output
        else:
            status = "failed"
            reason = "specialist_failed"
            out_text = None

        rec = AssignmentRecord(
            assignment_id=assignment_id,
            root_id=parent_operation_id,
            parent_operation_id=parent_operation_id,
            child_operation_id=child_op_id,
            requester_agent_id=requester_agent_id,
            assignee_agent_id=assignee_agent_id,
            tenant_id=tenant_id,
            user_id=user_id,
            origin=origin,
            depth=depth,
            max_cost_units=self._max_cost_units,
            status=status,
            outward_action_done=res.outward_action_done,
            result_text=out_text,
            reason=reason,
            updated_at=stamp,
        )
        self._records[assignment_id] = rec
        return rec

    def reconcile_after_restart(
        self, assignment_id: str
    ) -> Literal["rerun_once", "stop_for_review"]:
        """Never auto-rerun a cut assignment that already acted outward."""
        rec = self._records[assignment_id]
        if rec.outward_action_done:
            self._records[assignment_id] = replace(
                rec, status="interrupted", reason="outward_action_done"
            )
            return "stop_for_review"
        return "rerun_once"
