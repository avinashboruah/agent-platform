"""Minimal standalone CLI boundary using Phase 1B contracts (no storage or writes)."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from agent_platform.shared.contracts import (
    ActionReceipt,
    AgentResult,
    ClientInput,
    HostContext,
    HostRequest,
    ProposedAction,
    SafeError,
    bind_host_request,
    build_validation_error,
)

RequestHandler = Callable[[HostRequest], AgentResult | SafeError]


def build_local_context(*, session_id: str = "cli-local") -> HostContext:
    """Build a synthetic local-only identity for standalone Phase 1B testing."""
    return HostContext(
        tenant_id="local",
        user_id="local-user",
        actor_id="local-user",
        agent_id="life-agent",
        account_id="local",
        session_id=session_id,
        source="cli",
        privacy_policy="local_only",
    )


def _derive_operation_id(request: HostRequest, slot: str = "task_1") -> str:
    """Derive a deterministic operation ID from host-bound scope and request key."""
    material = f"{request.tenant_id}\0{request.user_id}\0{request.request_key}\0{slot}\0r1"
    return f"op_{hashlib.sha256(material.encode('utf-8')).hexdigest()[:16]}"


def preview_only_handler(request: HostRequest) -> AgentResult | SafeError:
    """Return a proposal without writing state (Phase 1B has no storage or executor)."""
    # Escaping can push a valid title over the serialized proposal limit.
    try:
        proposal = ProposedAction.from_args(
            operation_id=_derive_operation_id(request),
            revision=1,
            tool_name="tasks.create",
            provider="local",
            account_id=request.account_id,
            sources=("user",),
            args={"title": request.text, "timezone": request.timezone},
        )
    except ValueError as exc:
        return build_validation_error(request.request_id, exc)
    if request.mode == "preview":
        return AgentResult(
            request_id=request.request_id,
            status="completed",
            proposals=(proposal,),
            receipts=(),
            unresolved=(),
            reply="Preview created. No task was saved.",
        )

    blocked = ActionReceipt(
        operation_id=proposal.operation_id,
        state="blocked",
        reason="executor_not_configured",
        next_step="complete_phase_1c",
        message="Execution is not enabled in Phase 1B. No task was saved.",
    )
    return AgentResult(
        request_id=request.request_id,
        status="failed",
        proposals=(proposal,),
        receipts=(blocked,),
        unresolved=("Task write requires Phase 1C host storage and executor.",),
        reply="Execution is blocked in Phase 1B. No task was saved.",
    )


def submit_request(
    client_payload: Mapping[str, Any],
    context: HostContext,
    *,
    request_id: str | None = None,
    handler: RequestHandler = preview_only_handler,
) -> AgentResult | SafeError:
    """Validate client input strictly, bind host context, and invoke the handler."""
    resolved_id = request_id or f"req_{uuid4().hex}"
    try:
        client_input = ClientInput.model_validate(dict(client_payload))
        host_request = bind_host_request(client_input, context, request_id=resolved_id)
    except (ValidationError, ValueError) as exc:
        return build_validation_error(resolved_id, exc)
    return handler(host_request)
