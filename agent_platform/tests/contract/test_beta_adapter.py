"""Contract tests for the closed Life Management beta v1.0 wire adapter."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent_platform.host.skills.beta_adapter import (
    BetaProposal,
    BetaResult,
    proposal_to_host_action,
    receipt_to_beta_result,
)
from agent_platform.shared.contracts import ActionReceipt


def _sample_proposal(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "contractVersion": "1.0",
        "workflow": "move_private_block",
        "operation": "calendar.event.move",
        "target": "study",
        "expiresAt": "2026-12-26T09:00:00+05:30",
        "arguments": {
            "start": "2026-12-26T10:00:00+05:30",
            "end": "2026-12-26T10:30:00+05:30",
            "eventVersion": "v1",
            "planId": "day-1",
            "planRevision": 1,
        },
    }
    payload.update(overrides)
    return payload


def test_beta_proposal_adapts_cleanly_with_host_operation_id_outside() -> None:
    """Host operation ID travels outside the closed beta proposal payload."""
    proposal = BetaProposal.model_validate(_sample_proposal())
    host_action = proposal_to_host_action(
        proposal,
        operation_id="move-1",
        revision=1,
        account_id="local",
        provider="fake-calendar",
    )
    assert host_action.operation_id == "move-1"
    assert host_action.tool_name == "calendar.event.move"
    assert host_action.expected_resource_version == "v1"

    with pytest.raises(ValidationError):
        BetaProposal.model_validate(_sample_proposal(operationId="injected-id"))


def test_beta_result_enforces_receipt_only_for_verified() -> None:
    """Verified results carry receipts; non-verified results cannot."""
    receipt = ActionReceipt(
        operation_id="move-1",
        state="verified",
        reason="event_moved",
        next_step="done",
        evidence_type="read_back",
        target="study",
        resource_version="v2",
        message="Moved study block.",
    )
    mapped = receipt_to_beta_result(receipt, expected_target="study")
    assert mapped.state == "verified"
    assert mapped.receipt is not None
    assert mapped.receipt.version == "v2"

    with pytest.raises(ValueError, match="target"):
        receipt_to_beta_result(receipt, expected_target="other")

    with pytest.raises(ValidationError):
        BetaResult(
            operationId="move-1",
            state="verified",
            reason="event_moved",
            next="done",
            receipt=None,
        )

    with pytest.raises(ValidationError):
        BetaResult(
            operationId="move-1",
            state="conflict",
            reason="stale",
            next="refresh",
            receipt={"target": "study", "version": "v2", "evidence": "read_back"},  # type: ignore[arg-type]
        )
