"""Unit tests for AppriseNotificationProvider delivery states and keyring hygiene."""

from __future__ import annotations

from typing import Any

from agent_platform.adapters.notifications.apprise_adapter import AppriseNotificationProvider
from agent_platform.adapters.notifications.fake import NotificationRequest

REQ = NotificationRequest(
    operation_id="op_rem_1",
    occurrence_key="local:u:r1:r1:2026-12-26T12:20:00+00:00:apprise",
    channel="apprise",
    title="Workout in 10m",
    message="6 PM workout starts soon.",
)


class _FakeAppriseClient:
    def __init__(
        self,
        *,
        add_ok: bool = True,
        notify_result: bool = True,
        raise_exc: Exception | None = None,
    ) -> None:
        self._add_ok = add_ok
        self._notify_result = notify_result
        self._raise_exc = raise_exc
        self.calls: list[dict[str, Any]] = []

    def add(self, url: str) -> bool:
        del url
        return self._add_ok

    def notify(self, *, body: str, title: str = "", timeout: float = 0) -> bool:
        self.calls.append({"body": body, "title": title, "timeout": timeout})
        if self._raise_exc is not None:
            raise self._raise_exc
        return self._notify_result


def test_apprise_success_reports_accepted_not_delivered() -> None:
    """Apprise True means provider accepted, never guaranteed end-device delivery."""
    client = _FakeAppriseClient(notify_result=True)
    provider = AppriseNotificationProvider(
        url="ntfy://synthetic-topic-123",
        client_factory=lambda: client,
    )
    out = provider.send(REQ)
    assert out.state == "accepted"
    assert out.reason == "provider_accepted"
    assert out.external_id == REQ.operation_id
    assert len(client.calls) == 1


def test_apprise_refusal_invalid_url_and_missing_config() -> None:
    """Invalid URLs, missing config, and refused sends fail cleanly without raising."""
    refused = AppriseNotificationProvider(
        url="ntfy://synthetic-topic",
        client_factory=lambda: _FakeAppriseClient(notify_result=False),
    ).send(REQ)
    assert refused.state == "failed"
    assert refused.reason == "provider_refused"

    invalid = AppriseNotificationProvider(
        url="not-a-valid-url",
        client_factory=lambda: _FakeAppriseClient(add_ok=False),
    ).send(REQ)
    assert invalid.state == "failed"
    assert invalid.reason == "invalid_destination"

    missing = AppriseNotificationProvider(
        allow_env_fallback=False,
        keyring_lookup=lambda _: None,
        client_factory=lambda: _FakeAppriseClient(),
    ).send(REQ)
    assert missing.state == "failed"
    assert missing.reason == "destination_not_configured"


def test_apprise_locked_keyring_and_timeout_fail_safely() -> None:
    """Locked keyring blocks send; timeout/errors return unknown without leaking secret URL."""
    secret_url = "discord://123456/SUPERSECRETWEBHOOKTOKEN"

    def locked(_: str) -> str | None:
        raise RuntimeError("keyring locked")

    locked_out = AppriseNotificationProvider(
        allow_env_fallback=False,
        keyring_lookup=locked,
        client_factory=lambda: _FakeAppriseClient(),
    ).send(REQ)
    assert locked_out.state == "failed"
    assert locked_out.reason == "keyring_unavailable"

    timeout_out = AppriseNotificationProvider(
        url=secret_url,
        client_factory=lambda: _FakeAppriseClient(raise_exc=TimeoutError(secret_url)),
    ).send(REQ)
    assert timeout_out.state == "unknown"
    assert timeout_out.reason == "provider_timeout"
    assert secret_url not in timeout_out.reason

    err_out = AppriseNotificationProvider(
        url=secret_url,
        client_factory=lambda: _FakeAppriseClient(raise_exc=RuntimeError(secret_url)),
    ).send(REQ)
    assert err_out.state == "unknown"
    assert err_out.reason == "provider_error"
    assert secret_url not in err_out.reason


def test_configuration_check_validates_without_sending() -> None:
    client = _FakeAppriseClient()
    provider = AppriseNotificationProvider(
        url="ntfy://synthetic-topic",
        client_factory=lambda: client,
    )
    assert provider.configuration_status() == "configured"
    assert not client.calls
    invalid = AppriseNotificationProvider(
        url="invalid-destination",
        client_factory=lambda: _FakeAppriseClient(add_ok=False),
    )
    assert invalid.configuration_status() == "invalid_destination"
    missing = AppriseNotificationProvider(allow_env_fallback=False, keyring_lookup=lambda _: None)
    assert missing.configuration_status() == "destination_not_configured"


def test_private_client_suppresses_destination_logs(caplog, monkeypatch) -> None:
    import logging

    import pytest

    apprise = pytest.importorskip("apprise")
    from agent_platform.adapters.notifications.apprise_adapter import _PrivateAppriseClient

    secret = "ntfy://synthetic-private-topic"

    def logged_add(self, url):
        logging.getLogger("apprise").warning("Destination: %s", url)
        return True

    def logged_notify(self, **kwargs):
        logging.getLogger("apprise").warning("Destination: %s", secret)
        return True

    monkeypatch.setattr(apprise.Apprise, "add", logged_add)
    monkeypatch.setattr(apprise.Apprise, "notify", logged_notify)
    with caplog.at_level(logging.DEBUG):
        client = _PrivateAppriseClient()
        assert client.add(secret)
        assert client.notify(body="Synthetic reminder")
    assert secret not in caplog.text
