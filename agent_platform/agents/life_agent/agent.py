"""Life Agent interfaces and standalone composition (no DB imports)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from agent_platform.adapters.models.scripted import ModelPlan
from agent_platform.host.memory.fake import MemoryProvider
from agent_platform.shared.contracts import ActionReceipt, HostRequest, ProposedAction


class TaskModel(Protocol):
    """Minimal task-planning model interface."""

    def plan(self, request: HostRequest, *, memory_notes: tuple[str, ...]) -> ModelPlan:
        """Produce a safe proposal and reply for the scoped request."""
        ...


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

    def __init__(self, *, model: TaskModel, memory: MemoryProvider) -> None:
        self._model = model
        self._memory = memory

    def plan_request(self, request: HostRequest) -> ModelPlan:
        """Recall permitted memory notes and ask the model for one proposal."""
        notes = self._memory.recall(
            tenant_id=request.tenant_id,
            user_id=request.user_id,
            agent_id=request.agent_id,
            query=request.text,
        )
        return self._model.plan(request, memory_notes=notes)
