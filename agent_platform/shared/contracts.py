"""Strict, immutable v1 contracts separating client input from host authority."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import datetime
from typing import Any, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CONTRACT_VERSION: Literal["1"] = "1"

RequestMode = Literal["preview", "execute"]
RequestSource = Literal["cli", "web", "livekit", "scheduler"]
PrivacyPolicy = Literal["local_only", "cloud_allowed"]
SourceTag = Literal["user", "local", "web", "email", "mcp", "external-file"]
WireState = Literal[
    "blocked",
    "needs_approval",
    "conflict",
    "pending",
    "verified",
    "failed",
    "unknown",
]
ResultStatus = Literal["completed", "awaiting_approval", "partial", "failed", "cancelled"]
EventType = Literal[
    "text_delta",
    "activity",
    "approval_required",
    "receipt",
    "cancelled",
    "error",
    "done",
]

_SAFE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
_MAX_TEXT_CHARS = 16_000
_MAX_JSON_CHARS = 64_000


def _require_non_blank(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be blank")
    if "\x00" in value:
        raise ValueError(f"{field_name} must not contain NUL bytes")
    return cleaned


def _require_safe_id(value: str, field_name: str) -> str:
    if not _SAFE_ID_RE.fullmatch(value):
        raise ValueError(f"{field_name} contains unsupported characters or length")
    return value


def validate_timezone(value: str) -> str:
    """Validate an IANA timezone name."""
    cleaned = _require_non_blank(value, "timezone")
    try:
        ZoneInfo(cleaned)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"invalid IANA timezone: {cleaned!r}") from exc
    return cleaned


def canonical_json(payload: Mapping[str, Any]) -> str:
    """Serialize a mapping into deterministic JSON, rejecting NaN/Infinity."""
    encoded = json.dumps(
        dict(payload),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        ensure_ascii=False,
    )
    if len(encoded) > _MAX_JSON_CHARS:
        raise ValueError(f"canonical JSON exceeds {_MAX_JSON_CHARS} characters")
    return encoded


def _validate_canonical_object_json(value: str, field_name: str) -> str:
    if len(value) > _MAX_JSON_CHARS:
        raise ValueError(f"{field_name} exceeds {_MAX_JSON_CHARS} characters")
    try:
        parsed = json.loads(value, parse_constant=_reject_non_standard_json)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{field_name} must be valid JSON") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"{field_name} must decode to a JSON object")
    canonical = canonical_json(parsed)
    if value != canonical:
        raise ValueError(f"{field_name} must already be in canonical JSON form")
    return value


def _reject_non_standard_json(token: str) -> Any:
    raise ValueError(f"non-standard JSON token rejected: {token}")


class _ContractModel(BaseModel):
    """Base model forbidding unknown fields, coercion, and mutation."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class ClientInput(_ContractModel):
    """Untrusted request payload from CLI, web UI, or voice adapters."""

    version: Literal["1"] = CONTRACT_VERSION
    text: str = Field(min_length=1, max_length=_MAX_TEXT_CHARS)
    request_key: str = Field(min_length=1, max_length=128)
    timezone: str
    mode: RequestMode = "preview"
    conversation_id: str | None = Field(default=None, max_length=128)

    @field_validator("text")
    @classmethod
    def _check_text(cls, value: str) -> str:
        return _require_non_blank(value, "text")

    @field_validator("request_key")
    @classmethod
    def _check_request_key(cls, value: str) -> str:
        return _require_safe_id(value, "request_key")

    @field_validator("conversation_id")
    @classmethod
    def _check_conversation_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _require_safe_id(value, "conversation_id")

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        return validate_timezone(value)


class HostContext(_ContractModel):
    """Host-authenticated scope and privileges. Never constructed from client JSON."""

    tenant_id: str
    user_id: str
    actor_id: str
    agent_id: str
    account_id: str
    session_id: str
    source: RequestSource
    privacy_policy: PrivacyPolicy = "local_only"
    correlation_id: str | None = None
    parent_request_id: str | None = None
    workflow_id: str | None = None
    job_id: str | None = None
    assignment_id: str | None = None
    deadline: datetime | None = None
    cancel_token: str | None = None

    @field_validator("tenant_id", "user_id", "actor_id", "agent_id", "account_id", "session_id")
    @classmethod
    def _check_required_ids(cls, value: str, info: Any) -> str:
        return _require_safe_id(value, info.field_name)

    @field_validator(
        "correlation_id",
        "parent_request_id",
        "workflow_id",
        "job_id",
        "assignment_id",
        "cancel_token",
    )
    @classmethod
    def _check_optional_ids(cls, value: str | None, info: Any) -> str | None:
        if value is None:
            return None
        return _require_safe_id(value, info.field_name)


class HostRequest(_ContractModel):
    """Authoritative request combining validated ClientInput with trusted HostContext."""

    version: Literal["1"] = CONTRACT_VERSION
    request_id: str
    correlation_id: str
    session_id: str
    tenant_id: str
    user_id: str
    actor_id: str
    agent_id: str
    account_id: str
    source: RequestSource
    mode: RequestMode
    request_key: str
    timezone: str
    text: str = Field(min_length=1, max_length=_MAX_TEXT_CHARS)
    privacy_policy: PrivacyPolicy
    deadline: datetime | None = None
    parent_request_id: str | None = None
    workflow_id: str | None = None
    job_id: str | None = None
    assignment_id: str | None = None
    cancel_token: str | None = None

    @field_validator("request_id", "correlation_id")
    @classmethod
    def _check_ids(cls, value: str, info: Any) -> str:
        return _require_safe_id(value, info.field_name)

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        return validate_timezone(value)


def bind_host_request(
    client_input: ClientInput,
    context: HostContext,
    *,
    request_id: str | None = None,
) -> HostRequest:
    """Bind validated client input to host-supplied identity and permissions."""
    resolved_request_id = request_id or f"req_{uuid4().hex}"
    resolved_correlation_id = context.correlation_id or resolved_request_id
    return HostRequest(
        request_id=resolved_request_id,
        correlation_id=resolved_correlation_id,
        session_id=context.session_id,
        tenant_id=context.tenant_id,
        user_id=context.user_id,
        actor_id=context.actor_id,
        agent_id=context.agent_id,
        account_id=context.account_id,
        source=context.source,
        mode=client_input.mode,
        request_key=client_input.request_key,
        timezone=client_input.timezone,
        text=client_input.text,
        privacy_policy=context.privacy_policy,
        deadline=context.deadline,
        parent_request_id=context.parent_request_id,
        workflow_id=context.workflow_id,
        job_id=context.job_id,
        assignment_id=context.assignment_id,
        cancel_token=context.cancel_token,
    )


class ProposedAction(_ContractModel):
    """Immutable canonical proposal returned by an agent for host evaluation."""

    version: Literal["1"] = CONTRACT_VERSION
    operation_id: str
    revision: int = Field(ge=1)
    tool_name: str
    provider: str
    account_id: str
    expected_resource_version: str | None = None
    sources: tuple[SourceTag, ...]
    canonical_args_json: str

    @field_validator("operation_id", "tool_name", "provider", "account_id")
    @classmethod
    def _check_ids(cls, value: str, info: Any) -> str:
        return _require_safe_id(value, info.field_name)

    @field_validator("canonical_args_json")
    @classmethod
    def _check_args(cls, value: str) -> str:
        return _validate_canonical_object_json(value, "canonical_args_json")

    @classmethod
    def from_args(
        cls,
        *,
        operation_id: str,
        revision: int,
        tool_name: str,
        provider: str,
        account_id: str,
        sources: tuple[SourceTag, ...],
        args: Mapping[str, Any],
        expected_resource_version: str | None = None,
    ) -> ProposedAction:
        """Create a proposal with an immutable canonical JSON argument snapshot."""
        return cls(
            operation_id=operation_id,
            revision=revision,
            tool_name=tool_name,
            provider=provider,
            account_id=account_id,
            expected_resource_version=expected_resource_version,
            sources=sources,
            canonical_args_json=canonical_json(args),
        )


class ActionReceipt(_ContractModel):
    """Outcome recorded by the host executor after checking evidence."""

    version: Literal["1"] = CONTRACT_VERSION
    operation_id: str
    state: WireState
    reason: str = Field(min_length=1, max_length=128)
    next_step: str = Field(min_length=1, max_length=128)
    evidence_type: str | None = None
    target: str | None = None
    resource_version: str | None = None
    message: str = Field(min_length=1, max_length=1000)

    @field_validator("operation_id")
    @classmethod
    def _check_operation_id(cls, value: str) -> str:
        return _require_safe_id(value, "operation_id")

    @model_validator(mode="after")
    def _check_verified_evidence(self) -> ActionReceipt:
        if self.state != "verified":
            return self
        for field in ("evidence_type", "target", "resource_version"):
            value = getattr(self, field)
            if value is None:
                raise ValueError(f"verified receipts require {field}")
            _require_non_blank(value, field)
        return self


class AgentResult(_ContractModel):
    """Structured result returned by the host for a single request."""

    version: Literal["1"] = CONTRACT_VERSION
    request_id: str
    status: ResultStatus
    proposals: tuple[ProposedAction, ...] = ()
    receipts: tuple[ActionReceipt, ...] = ()
    unresolved: tuple[str, ...] = ()
    reply: str = Field(max_length=_MAX_TEXT_CHARS)

    @field_validator("request_id")
    @classmethod
    def _check_request_id(cls, value: str) -> str:
        return _require_safe_id(value, "request_id")


class HostEvent(_ContractModel):
    """Sequenced event emitted to CLI, web UI, or voice adapters."""

    version: Literal["1"] = CONTRACT_VERSION
    request_id: str
    sequence: int = Field(ge=0)
    type: EventType
    payload_json: str

    @field_validator("request_id")
    @classmethod
    def _check_request_id(cls, value: str) -> str:
        return _require_safe_id(value, "request_id")

    @field_validator("payload_json")
    @classmethod
    def _check_payload(cls, value: str) -> str:
        return _validate_canonical_object_json(value, "payload_json")


class SafeError(_ContractModel):
    """Sanitized validation or boundary error safe to display to callers."""

    request_id: str
    code: str
    message: str


def build_validation_error(request_id: str, exc: ValueError) -> SafeError:
    """Return a concise, safe error without leaking internal stack frames."""
    del exc  # Never echo raw Pydantic/internal exception details back to untrusted callers.
    return SafeError(
        request_id=request_id,
        code="invalid_request",
        message="Request validation failed. Check version, text, request_key, timezone, and mode.",
    )
