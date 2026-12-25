"""Streaming ring-buffer secret masker preventing secrets split across chunks from leaking."""

from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import quote

DEFAULT_PLACEHOLDER = "[REDACTED]"
DEFAULT_MIN_SECRET_LENGTH = 8
_PATTERN_PREFIX_HOLDBACK = 24
_MAX_STREAM_BUFFER = 8_192

_DEFAULT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/-]{20,}", re.IGNORECASE),
)


class StreamingSecretMasker:
    """Redact known literals and token patterns across streamed text or transcript chunks."""

    def __init__(
        self,
        secrets: Iterable[str] = (),
        *,
        min_length: int = DEFAULT_MIN_SECRET_LENGTH,
        placeholder: str = DEFAULT_PLACEHOLDER,
        max_buffer: int = _MAX_STREAM_BUFFER,
    ) -> None:
        normalized: set[str] = set()
        for raw in secrets:
            val = raw.strip()
            if len(val) < min_length:
                continue
            normalized.add(val)
            encoded = quote(val, safe="")
            if encoded != val and len(encoded) >= min_length:
                normalized.add(encoded)
        # Longest first so overlapping secrets redact completely.
        self._secrets = tuple(sorted(normalized, key=len, reverse=True))
        self._placeholder = placeholder
        self._max_buffer = max(64, max_buffer)
        longest = len(self._secrets[0]) if self._secrets else 0
        self._holdback = min(
            self._max_buffer,
            max(_PATTERN_PREFIX_HOLDBACK, longest - 1 if longest > 0 else 0),
        )
        self._tail = ""

    def _redact_complete(self, text: str) -> str:
        result = text
        for secret in self._secrets:
            if secret in result:
                result = result.replace(secret, self._placeholder)
        for pattern in _DEFAULT_PATTERNS:
            result = pattern.sub(self._placeholder, result)
        return result

    def push(self, chunk: str) -> str:
        """Process one streamed chunk and emit only the safe redacted prefix."""
        if not chunk:
            return ""
        combined = self._redact_complete(self._tail + chunk)
        if len(combined) <= self._holdback:
            self._tail = combined
            return ""
        cut = len(combined) - self._holdback
        emit, self._tail = combined[:cut], combined[cut:]
        return emit

    def flush(self) -> str:
        """Redact and emit any remaining buffered tail at end of stream."""
        remaining = self._redact_complete(self._tail)
        self._tail = ""
        return remaining
