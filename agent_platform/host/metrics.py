"""Owner-scoped, bounded, privacy-safe request metrics for model/router calls."""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from threading import Lock
from typing import Any

MAX_METRICS_ENTRIES = 200
MAX_LIST_LIMIT = 100
MAX_CORRECTION_OWNERS = 500
_ALLOWED_CORRECTION_CATEGORIES = frozenset({"unverified_write_claim"})


def _clean_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 0 else None


def extract_usage_counts(raw_message: Any) -> tuple[int | None, int | None, int | None]:
    """Extract `(input_tokens, output_tokens, cached_tokens)` from LangChain metadata.

    Returns `None` for any unavailable field rather than fabricating `0`.
    `cached_tokens` may be a subset of `input_tokens`; never sum them blindly.
    """
    if raw_message is None:
        return None, None, None
    usage = getattr(raw_message, "usage_metadata", None)
    if not isinstance(usage, dict):
        resp_meta = getattr(raw_message, "response_metadata", None)
        if isinstance(resp_meta, dict):
            candidate = resp_meta.get("usage_metadata")
            usage = candidate if isinstance(candidate, dict) else None
    if not isinstance(usage, dict):
        return None, None, None

    input_tokens = _clean_int(usage.get("input_tokens"))
    if input_tokens is None:
        input_tokens = _clean_int(usage.get("prompt_token_count"))
    output_tokens = _clean_int(usage.get("output_tokens"))
    if output_tokens is None:
        output_tokens = _clean_int(usage.get("candidates_token_count"))

    cached_tokens: int | None = None
    details = usage.get("input_token_details")
    if isinstance(details, dict):
        cached_tokens = _clean_int(details.get("cache_read"))
    if cached_tokens is None:
        cached_tokens = _clean_int(usage.get("cached_tokens"))
    if cached_tokens is None:
        cached_tokens = _clean_int(usage.get("cached_content_token_count"))

    return input_tokens, output_tokens, cached_tokens


@dataclass(frozen=True, slots=True)
class ModelCallMetric:
    """Privacy-safe timing for a model, calendar or memory step (no prompts or secrets)."""

    request_id: str
    tenant_id: str
    user_id: str
    purpose: str
    provider: str
    model: str
    status: str
    elapsed_ms: float | None
    input_tokens: int | None
    output_tokens: int | None
    cached_tokens: int | None
    retry_count: int | None
    error_category: str | None
    section_chars: dict[str, int]
    recorded_at: str
    phase: str | None = None
    timeout_seconds: float | None = None
    status_code: int | None = None
    configured_attempts: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class RequestMetricsStore:
    """Thread-safe bounded in-memory ring buffer scoped strictly by owner."""

    def __init__(self, *, max_entries: int = MAX_METRICS_ENTRIES) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        self._lock = Lock()
        self._entries: deque[ModelCallMetric] = deque(maxlen=max_entries)
        self._reply_corrections: dict[tuple[str, str], dict[str, int]] = {}

    def record_reply_correction(
        self,
        category: str = "unverified_write_claim",
        *,
        tenant_id: str,
        user_id: str,
    ) -> None:
        """Increment a sanitized, owner-scoped category counter (never stores reply text)."""
        safe_category = category if category in _ALLOWED_CORRECTION_CATEGORIES else "other"
        owner = (tenant_id, user_id)
        with self._lock:
            if owner not in self._reply_corrections and len(self._reply_corrections) >= (
                MAX_CORRECTION_OWNERS
            ):
                oldest_owner = next(iter(self._reply_corrections))
                del self._reply_corrections[oldest_owner]
            bucket = self._reply_corrections.setdefault(owner, {})
            bucket[safe_category] = bucket.get(safe_category, 0) + 1

    def reply_correction_counts(self, *, tenant_id: str, user_id: str) -> dict[str, int]:
        with self._lock:
            return dict(self._reply_corrections.get((tenant_id, user_id), {}))

    def record(
        self,
        *,
        request_id: str,
        tenant_id: str,
        user_id: str,
        purpose: str,
        provider: str,
        model: str,
        status: str,
        elapsed_ms: float | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        cached_tokens: int | None = None,
        retry_count: int | None = None,
        error_category: str | None = None,
        section_chars: dict[str, int] | None = None,
        now: datetime | None = None,
        phase: str | None = None,
        timeout_seconds: float | None = None,
        status_code: int | None = None,
        configured_attempts: int | None = None,
    ) -> ModelCallMetric:
        metric = ModelCallMetric(
            request_id=request_id,
            tenant_id=tenant_id,
            user_id=user_id,
            purpose=purpose,
            provider=provider,
            model=model,
            status=status,
            elapsed_ms=round(elapsed_ms, 2) if elapsed_ms is not None else None,
            input_tokens=_clean_int(input_tokens),
            output_tokens=_clean_int(output_tokens),
            cached_tokens=_clean_int(cached_tokens),
            retry_count=_clean_int(retry_count),
            error_category=error_category,
            section_chars={str(k): int(v) for k, v in (section_chars or {}).items() if v >= 0},
            recorded_at=(now or datetime.now(UTC)).astimezone(UTC).isoformat(),
            phase=phase,
            timeout_seconds=timeout_seconds,
            status_code=_clean_int(status_code),
            configured_attempts=_clean_int(configured_attempts),
        )
        with self._lock:
            self._entries.append(metric)
        return metric

    def list_for_owner(
        self,
        *,
        tenant_id: str,
        user_id: str,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        cap = max(1, min(limit, MAX_LIST_LIMIT))
        with self._lock:
            owned = [
                m.to_dict()
                for m in reversed(self._entries)
                if m.tenant_id == tenant_id and m.user_id == user_id
            ]
        return owned[:cap]

    def summary_for_owner(self, *, tenant_id: str, user_id: str) -> dict[str, Any]:
        with self._lock:
            owned = [m for m in self._entries if m.tenant_id == tenant_id and m.user_id == user_id]
        calendar_reads = sum(m.purpose == "calendar" for m in owned)
        memory_recalls = sum(m.purpose == "memory" for m in owned)
        mcp_reads = sum(m.purpose == "mcp" for m in owned)
        owned = [m for m in owned if m.purpose in {"routing", "planning"}]
        known_in = [m.input_tokens for m in owned if m.input_tokens is not None]
        known_out = [m.output_tokens for m in owned if m.output_tokens is not None]
        known_cached = [m.cached_tokens for m in owned if m.cached_tokens is not None]
        return {
            "total_calls": len(owned),
            "calendar_reads": calendar_reads,
            "memory_recalls": memory_recalls,
            "mcp_reads": mcp_reads,
            "known_input_tokens": sum(known_in) if known_in else None,
            "known_output_tokens": sum(known_out) if known_out else None,
            "known_cached_tokens_subset": sum(known_cached) if known_cached else None,
            "calls_missing_usage": sum(
                1 for m in owned if m.input_tokens is None and m.output_tokens is None
            ),
            "honest_reply_corrections": self.reply_correction_counts(
                tenant_id=tenant_id, user_id=user_id
            ),
            "note": (
                "Counts describe adapter invocations, not hidden SDK attempts. "
                "Unavailable provider usage and retry counts are null, not zero. "
                "Cached tokens may be a subset of input tokens."
            ),
        }
