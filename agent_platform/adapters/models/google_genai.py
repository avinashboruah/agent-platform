"""Optional Google Gemini adapter behind the shared `LangChainTaskModel` wrapper.

Requires the optional `google` dependency extra (`uv sync --extra google`).
Never called when `request.privacy_policy != "cloud_allowed"`.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from agent_platform.adapters.models.langchain_model import (
    LangChainTaskModel,
    ModelProviderError,
    TaskDraft,
    sanitize_model_error,
)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"

# Preserve existing symbol aliases for callers and tests.
_GeminiTaskDraft = TaskDraft
_sanitize_error = sanitize_model_error

__all__ = [
    "DEFAULT_GEMINI_MODEL",
    "GoogleGenAIModel",
    "ModelProviderError",
]


def _default_gemini_factory(
    *,
    model_name: str,
    api_key: str | None = None,
    base_url: str | None = None,
    timeout_seconds: float = 20.0,
) -> Any:
    del base_url
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ImportError as exc:
        raise ModelProviderError(
            "Google Gemini extra is not installed. Run: uv sync --extra google"
        ) from exc
    return ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=api_key,
        temperature=0.2,
        timeout=timeout_seconds,
        max_retries=1,
    )


class GoogleGenAIModel(LangChainTaskModel):
    """Thin Gemini specialization over `LangChainTaskModel`."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model_name: str = DEFAULT_GEMINI_MODEL,
        timeout_seconds: float = 20.0,
        client_factory: Callable[..., Any] | None = None,
    ) -> None:
        resolved_key = (
            api_key if api_key is not None else os.environ.get("GOOGLE_API_KEY", "")
        ).strip()
        if not resolved_key:
            raise ModelProviderError("GOOGLE_API_KEY is not set.")

        factory = client_factory or _default_gemini_factory

        def _adapt_factory(
            *,
            model_name: str,
            api_key: str | None,
            base_url: str | None,
            timeout_seconds: float,
        ) -> Any:
            if client_factory is not None:
                return client_factory(
                    model_name=model_name,
                    api_key=api_key,
                    timeout_seconds=timeout_seconds,
                )
            return factory(
                model_name=model_name,
                api_key=api_key,
                base_url=base_url,
                timeout_seconds=timeout_seconds,
            )

        super().__init__(
            provider_label="Gemini",
            model_name=model_name,
            client_factory=_adapt_factory,
            api_key=resolved_key,
            timeout_seconds=timeout_seconds,
            is_local=False,
            configured_attempts=1,
        )
