"""Closed Life Management beta v1.0 wire contract adapter.

Host `operation_id` travels strictly outside the closed beta proposal payload.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from agent_platform.shared.contracts import (
    ActionReceipt,
    ProposedAction,
    SourceTag,
    WireState,
)


def _require_tz_aware(value: str, field_name: str) -> str:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError(f"{field_name} must include a timezone offset")
    return value


class _BetaModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class BetaMoveBlockArgs(_BetaModel):
    """Closed arguments for `calendar.event.move`."""

    start: str
    end: str
    eventVersion: str = Field(min_length=1, max_length=64)
    planId: str = Field(min_length=1, max_length=128)
    planRevision: int = Field(ge=1)

    @field_validator("start", "end")
    @classmethod
    def _check_iso_tz(cls, value: str, info: object) -> str:
        field_name = getattr(info, "field_name", "timestamp")
        return _require_tz_aware(value, field_name)

    @model_validator(mode="after")
    def _check_order(self) -> BetaMoveBlockArgs:
        if datetime.fromisoformat(self.end) <= datetime.fromisoformat(self.start):
            raise ValueError("end must be after start")
        return self


class BetaProposal(_BetaModel):
    """Closed proposal emitted by the Life Management beta contract v1.0."""

    contractVersion: Literal["1.0"] = "1.0"
    workflow: Literal["move_private_block"]
    operation: Literal["calendar.event.move"]
    target: str = Field(min_length=1, max_length=128)
    expiresAt: str
    arguments: BetaMoveBlockArgs

    @field_validator("expiresAt")
    @classmethod
    def _check_expires(cls, value: str) -> str:
        return _require_tz_aware(value, "expiresAt")


class BetaReceipt(_BetaModel):
    """Evidence returned only for `verified` beta outcomes."""

    target: str = Field(min_length=1, max_length=128)
    version: str = Field(min_length=1, max_length=64)
    evidence: str = Field(min_length=1, max_length=64)


class BetaResult(_BetaModel):
    """Closed result payload conforming to the Life Management beta wire states."""

    operationId: str = Field(min_length=1, max_length=128)
    state: WireState
    reason: str = Field(min_length=1, max_length=128)
    next: str = Field(min_length=1, max_length=128)
    receipt: BetaReceipt | None = None

    @model_validator(mode="after")
    def _check_receipt_rule(self) -> BetaResult:
        if self.state == "verified" and self.receipt is None:
            raise ValueError("verified beta results must carry a receipt")
        if self.state != "verified" and self.receipt is not None:
            raise ValueError("only verified beta results may carry a receipt")
        return self


def proposal_to_host_action(
    proposal: BetaProposal,
    *,
    operation_id: str,
    revision: int,
    account_id: str,
    provider: str,
    sources: tuple[SourceTag, ...] = ("user",),
) -> ProposedAction:
    """Adapt a closed beta proposal into an immutable host ProposedAction."""
    return ProposedAction.from_args(
        operation_id=operation_id,
        revision=revision,
        tool_name=proposal.operation,
        provider=provider,
        account_id=account_id,
        expected_resource_version=proposal.arguments.eventVersion,
        sources=sources,
        args={
            "target": proposal.target,
            "start": proposal.arguments.start,
            "end": proposal.arguments.end,
            "eventVersion": proposal.arguments.eventVersion,
            "planId": proposal.arguments.planId,
            "planRevision": proposal.arguments.planRevision,
            "expiresAt": proposal.expiresAt,
        },
    )


def receipt_to_beta_result(
    receipt: ActionReceipt, *, expected_target: str | None = None
) -> BetaResult:
    """Map a host ActionReceipt back to the closed Life Management beta result."""
    if receipt.state == "verified":
        if not (receipt.target and receipt.resource_version and receipt.evidence_type):
            raise ValueError("verified receipt missing required evidence fields")
        if expected_target is not None and receipt.target != expected_target:
            raise ValueError("receipt target does not match approved target")
        return BetaResult(
            operationId=receipt.operation_id,
            state="verified",
            reason=receipt.reason,
            next=receipt.next_step,
            receipt=BetaReceipt(
                target=receipt.target,
                version=receipt.resource_version,
                evidence=receipt.evidence_type,
            ),
        )
    return BetaResult(
        operationId=receipt.operation_id,
        state=receipt.state,
        reason=receipt.reason,
        next=receipt.next_step,
        receipt=None,
    )
