"""Optional Apprise notification adapter backed by OS keyring or explicit env var.

Requires the optional `notifications` extra (`uv sync --extra notifications`).
Maps Apprise success strictly to `state="accepted"` (never claims guaranteed end-device
delivery) and maps timeouts / ambiguous errors to `state="unknown"` without blind retries.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from agent_platform.adapters.notifications.fake import NotificationOutcome, NotificationRequest

KEYRING_SERVICE = "agent-platform"


def _load_url_from_keyring(channel: str) -> str | None:
    try:
        import keyring
        from keyring.errors import KeyringError
    except ImportError:
        return None
    try:
        return keyring.get_password(KEYRING_SERVICE, f"apprise:{channel}")
    except KeyringError as exc:
        raise RuntimeError("keyring_unavailable") from exc


class _PrivateAppriseClient:
    """Single-destination synchronous sends with upstream diagnostic logs suppressed."""

    def __init__(self) -> None:
        import apprise
        from apprise.logger import quiet_logs

        self._quiet_logs = quiet_logs
        with quiet_logs():
            self._client = apprise.Apprise(asset=apprise.AppriseAsset(async_mode=False))

    def add(self, url: str) -> bool:
        with self._quiet_logs():
            return bool(self._client.add(url))

    def notify(self, **kwargs: Any) -> bool:
        with self._quiet_logs():
            return bool(self._client.notify(**kwargs))


def _default_apprise_client() -> Any:
    return _PrivateAppriseClient()


class AppriseNotificationProvider:
    """Single-destination Apprise sender keeping credentials out of prompts, DB, and logs."""

    def __init__(
        self,
        *,
        url: str | None = None,
        allow_env_fallback: bool = True,
        timeout_seconds: float = 10.0,
        keyring_lookup: Callable[[str], str | None] | None = None,
        client_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._explicit_url = url
        self._allow_env_fallback = allow_env_fallback
        self._timeout_seconds = timeout_seconds
        self._keyring_lookup = keyring_lookup or _load_url_from_keyring
        self._client_factory = client_factory or _default_apprise_client

    def _resolve_url(self, channel: str) -> tuple[str | None, str | None]:
        """Return `(url, error_reason)` without exposing secret URL contents."""
        if self._explicit_url is not None:
            cleaned = self._explicit_url.strip()
            return (cleaned, None) if cleaned else (None, "invalid_destination")
        try:
            stored = self._keyring_lookup(channel)
        except RuntimeError:
            return None, "keyring_unavailable"
        if stored and stored.strip():
            return stored.strip(), None
        if self._allow_env_fallback:
            env_url = os.environ.get("APPRISE_URL", "").strip()
            if env_url:
                return env_url, None
        return None, "destination_not_configured"

    def configuration_status(self, channel: str = "apprise") -> str:
        """Check local setup without sending or returning any destination details."""
        try:
            url, error = self._resolve_url(channel)
        except Exception:
            return "keyring_unavailable"
        if error is not None or not url:
            return error or "destination_not_configured"
        try:
            client = self._client_factory()
            if not client.add(url):
                return "invalid_destination"
        except ImportError:
            return "apprise_not_installed"
        except Exception:
            return "provider_init_error"
        return "configured"

    def send(self, request: NotificationRequest) -> NotificationOutcome:
        """Send one notification and report honest accepted/failed/unknown state."""
        url, err = self._resolve_url(request.channel)
        if err is not None or not url:
            return NotificationOutcome(
                state="failed",
                reason=err or "destination_not_configured",
                external_id=None,
            )

        try:
            client = self._client_factory()
        except ImportError:
            return NotificationOutcome(
                state="failed",
                reason="apprise_not_installed",
                external_id=None,
            )
        except Exception:
            return NotificationOutcome(
                state="failed",
                reason="provider_init_error",
                external_id=None,
            )

        try:
            added = bool(client.add(url))
        except Exception:
            return NotificationOutcome(
                state="failed",
                reason="invalid_destination",
                external_id=None,
            )
        if not added:
            return NotificationOutcome(
                state="failed",
                reason="invalid_destination",
                external_id=None,
            )

        try:
            result = client.notify(
                body=request.message,
                title=request.title,
                timeout=self._timeout_seconds,
            )
        except TimeoutError:
            return NotificationOutcome(
                state="unknown",
                reason="provider_timeout",
                external_id=None,
            )
        except Exception:
            return NotificationOutcome(
                state="unknown",
                reason="provider_error",
                external_id=None,
            )

        if bool(result):
            return NotificationOutcome(
                state="accepted",
                reason="provider_accepted",
                external_id=request.operation_id,
            )
        return NotificationOutcome(
            state="failed",
            reason="provider_refused",
            external_id=None,
        )
