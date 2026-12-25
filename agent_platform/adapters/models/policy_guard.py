"""Disclosure policy guard preventing silent local-to-cloud model fallback."""

from __future__ import annotations

from collections.abc import Callable

from agent_platform.adapters.models.scripted import ModelPlan
from agent_platform.shared.contracts import HostRequest


class ModelDisclosureError(RuntimeError):
    """Raised when a local-only request cannot fall back to a remote provider."""


def invoke_with_disclosure_policy(
    request: HostRequest,
    *,
    primary: Callable[[HostRequest], ModelPlan],
    remote_fallback: Callable[[HostRequest], ModelPlan] | None = None,
    primary_is_local: bool = True,
) -> ModelPlan:
    """Run primary model; block silent remote fallback when privacy_policy is local_only."""
    try:
        return primary(request)
    except Exception as exc:
        if request.privacy_policy == "local_only" and primary_is_local:
            raise ModelDisclosureError(
                "Local model failed and privacy policy forbids falling back to a remote provider."
            ) from exc
        if remote_fallback is None or request.privacy_policy != "cloud_allowed":
            raise
        return remote_fallback(request)
