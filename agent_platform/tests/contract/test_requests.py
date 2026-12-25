"""Contract tests for Phase 1B request, proposal, receipt, and event schemas."""

from __future__ import annotations

import json
import math

import pytest
from pydantic import ValidationError

from agent_platform.adapters.cli.app import build_local_context, submit_request
from agent_platform.shared.contracts import (
    ActionReceipt,
    AgentResult,
    ClientInput,
    HostContext,
    HostEvent,
    ProposedAction,
    SafeError,
    canonical_json,
)


def _valid_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "version": "1",
        "text": "Start the job application",
        "request_key": "req-key-1",
        "timezone": "Asia/Kolkata",
        "mode": "preview",
    }
    payload.update(overrides)
    return payload


def _hosted_context() -> HostContext:
    return HostContext(
        tenant_id="local",
        user_id="local-user",
        actor_id="local-user",
        agent_id="life-agent",
        account_id="local",
        session_id="web-session-1",
        source="web",
        privacy_policy="local_only",
    )


def test_cli_and_hosted_produce_equivalent_preview_proposal() -> None:
    """Equivalent CLI and hosted requests yield identical proposals and safe preview output."""
    payload = _valid_payload()
    cli_result = submit_request(payload, build_local_context(), request_id="req_cli_1")
    hosted_result = submit_request(payload, _hosted_context(), request_id="req_web_1")

    assert isinstance(cli_result, AgentResult)
    assert isinstance(hosted_result, AgentResult)
    assert cli_result.status == "completed"
    assert hosted_result.status == "completed"
    assert cli_result.receipts == ()
    assert hosted_result.receipts == ()
    assert cli_result.proposals == hosted_result.proposals
    assert cli_result.reply == hosted_result.reply


def test_default_mode_is_preview() -> None:
    """Omitting mode defaults safely to preview."""
    payload = _valid_payload()
    del payload["mode"]
    parsed = ClientInput.model_validate(payload)
    assert parsed.mode == "preview"


@pytest.mark.parametrize(
    "bad_payload",
    [
        _valid_payload(user_id="forged-admin"),
        _valid_payload(tenant_id="other-tenant"),
        _valid_payload(account_id="other-account"),
        _valid_payload(privacy_policy="cloud_allowed"),
        _valid_payload(version="2"),
        _valid_payload(mode="yolo"),
        _valid_payload(timezone="Mars/Olympus_Mons"),
        _valid_payload(text="   "),
        _valid_payload(text="bad\x00input"),
        _valid_payload(request_key="../escape"),
        _valid_payload(request_key="task\n"),
        _valid_payload(extra_field="unexpected"),
        _valid_payload(mode=123),
    ],
)
def test_invalid_or_forged_client_input_returns_safe_error(bad_payload: dict[str, object]) -> None:
    """Invalid input or forged privilege fields never reach the handler."""
    called = False

    def fail_if_called(req: object) -> AgentResult:
        nonlocal called
        called = True
        raise AssertionError(f"Handler should not run: {req}")

    outcome = submit_request(
        bad_payload,
        build_local_context(),
        request_id="req_bad_1",
        handler=fail_if_called,
    )
    assert not called
    assert isinstance(outcome, SafeError)
    assert outcome.request_id == "req_bad_1"
    assert outcome.code == "invalid_request"
    assert "Traceback" not in outcome.message


def test_execute_mode_is_blocked_without_executor() -> None:
    """Phase 1B never claims a write succeeded when execute mode is requested."""
    outcome = submit_request(
        _valid_payload(mode="execute"),
        build_local_context(),
        request_id="req_exec_1",
    )
    assert isinstance(outcome, AgentResult)
    assert outcome.status == "failed"
    assert len(outcome.receipts) == 1
    assert outcome.receipts[0].state == "blocked"
    assert outcome.receipts[0].evidence_type is None


def test_proposed_action_snapshot_is_immutable() -> None:
    """Mutating the source mapping after proposal creation does not mutate the contract."""
    args: dict[str, object] = {"b": 2, "a": 1}
    proposal = ProposedAction.from_args(
        operation_id="op_1234",
        revision=1,
        tool_name="tasks.create",
        provider="local",
        account_id="local",
        sources=("user",),
        args=args,
    )
    args["a"] = 999
    assert json.loads(proposal.canonical_args_json) == {"a": 1, "b": 2}
    with pytest.raises(ValidationError):
        proposal.revision = 2  # type: ignore[misc]


def test_canonical_json_rejects_non_finite_and_non_canonical() -> None:
    """Non-standard JSON tokens and uncanonicalized snapshots are rejected."""
    with pytest.raises(ValueError, match="Out of range float values"):
        canonical_json({"bad": math.nan})

    with pytest.raises(ValidationError):
        ProposedAction(
            operation_id="op_1234",
            revision=1,
            tool_name="tasks.create",
            provider="local",
            account_id="local",
            sources=("user",),
            canonical_args_json='{"b": 2, "a": 1}',
        )


def test_verified_receipt_requires_evidence() -> None:
    """A receipt cannot claim verified state without target, version, and evidence type."""
    with pytest.raises(ValidationError):
        ActionReceipt(
            operation_id="op_1234",
            state="verified",
            reason="saved",
            next_step="done",
            message="Claimed verified with no evidence.",
        )

    valid = ActionReceipt(
        operation_id="op_1234",
        state="verified",
        reason="task_created",
        next_step="done",
        evidence_type="read_back",
        target="task-1",
        resource_version="v1",
        message="Task created and read back.",
    )
    assert valid.state == "verified"


@pytest.mark.parametrize("field", ["evidence_type", "target", "resource_version"])
def test_verified_receipt_rejects_blank_evidence(field: str) -> None:
    receipt = {
        "operation_id": "op_1234",
        "state": "verified",
        "reason": "task_created",
        "next_step": "done",
        "evidence_type": "read_back",
        "target": "task-1",
        "resource_version": "v1",
        "message": "Saved.",
    }
    receipt[field] = " \t\n"
    with pytest.raises(ValidationError):
        ActionReceipt.model_validate(receipt)


def test_host_event_validates_sequence_and_payload() -> None:
    """HostEvent enforces non-negative sequence numbers and canonical JSON objects."""
    event = HostEvent(
        request_id="req_1",
        sequence=0,
        type="activity",
        payload_json=canonical_json({"step": "preview"}),
    )
    assert event.sequence == 0

    with pytest.raises(ValidationError):
        HostEvent(
            request_id="req_1",
            sequence=-1,
            type="activity",
            payload_json="{}",
        )

    with pytest.raises(ValidationError):
        HostEvent(
            request_id="req_1",
            sequence=0,
            type="activity",
            payload_json='["not-an-object"]',
        )
