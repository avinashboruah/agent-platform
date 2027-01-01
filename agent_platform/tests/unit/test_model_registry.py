"""Unit tests for the shared LangChain wrapper, hybrid provider registry, and models API."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agent_platform.adapters.models.langchain_model import (
    FinalTaskDraft,
    LangChainTaskModel,
    ModelProviderError,
    TaskDraft,
)
from agent_platform.adapters.models.policy_guard import ModelDisclosureError
from agent_platform.adapters.models.registry import (
    PROVIDER_SPECS,
    ModelSettingsStore,
    validate_base_url,
)
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.api.models_routes import models_router
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request


def _request(*, privacy: str = "cloud_allowed", text: str = "Plan tomorrow") -> Any:
    return bind_host_request(
        ClientInput(
            text=text,
            request_key="rk-model-test",
            timezone="Asia/Kolkata",
            mode="preview",
        ),
        HostContext(
            tenant_id="t1",
            user_id="u1",
            actor_id="u1",
            agent_id="life-agent",
            account_id="local",
            session_id="s1",
            source="web",
            privacy_policy="cloud_allowed" if privacy == "cloud_allowed" else "local_only",
        ),
        request_id="req_1",
    )


def test_validate_base_url_allows_https_and_loopback_only() -> None:
    assert validate_base_url("https://openrouter.ai/api/v1/") == "https://openrouter.ai/api/v1"
    assert validate_base_url("http://127.0.0.1:11434") == "http://127.0.0.1:11434"
    assert validate_base_url("http://localhost:1234/v1") == "http://localhost:1234/v1"
    with pytest.raises(ValueError, match="https://"):
        validate_base_url("http://example.com/v1")
    with pytest.raises(ValueError, match="valid base URL"):
        validate_base_url("not-a-url")


def test_shared_langchain_wrapper_enforces_privacy_and_redacts_secrets() -> None:
    class FakeClient:
        def __init__(self, *, fail_with: str | None = None) -> None:
            self._fail_with = fail_with

        def with_structured_output(self, schema: Any) -> FakeClient:
            assert schema is FinalTaskDraft
            return self

        def invoke(self, _messages: Any) -> Any:
            if self._fail_with:
                raise RuntimeError(self._fail_with)
            return TaskDraft(tasks=["Call dentist"], reply="Ready to save that task.")

    cloud = LangChainTaskModel(
        provider_label="OpenAI",
        model_name="gpt-4.1-mini",
        api_key="sk-secret-value-12345",
        is_local=False,
        client_factory=lambda **_kw: FakeClient(),
    )
    with pytest.raises(ModelDisclosureError):
        cloud.plan(_request(privacy="local_only"), memory_notes=())
    plan = cloud.plan(_request(privacy="cloud_allowed"), memory_notes=())
    assert plan.reply == "Ready to save that task."
    assert plan.proposal is not None
    assert "Call dentist" in plan.proposal.canonical_args_json

    local = LangChainTaskModel(
        provider_label="Ollama",
        model_name="llama3.2",
        is_local=True,
        client_factory=lambda **_kw: FakeClient(),
    )
    assert local.plan(_request(privacy="local_only"), memory_notes=()).reply

    failing = LangChainTaskModel(
        provider_label="Anthropic",
        model_name="claude-sonnet-4-5",
        api_key="sk-ant-topsecret-999",
        is_local=False,
        client_factory=lambda **_kw: FakeClient(fail_with="Bad key sk-ant-topsecret-999"),
    )
    with pytest.raises(ModelProviderError) as exc_info:
        failing.plan(_request(privacy="cloud_allowed"), memory_notes=())
    assert "sk-ant-topsecret-999" not in str(exc_info.value)


def test_store_and_api_keep_secrets_out_of_disk_and_responses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import agent_platform.adapters.models.registry as reg

    vault: dict[str, str] = {}
    monkeypatch.setattr(
        reg, "save_provider_secret", lambda t, u, p, s: vault.__setitem__(f"{t}:{u}:{p}", s)
    )
    monkeypatch.setattr(reg, "load_provider_secret", lambda t, u, p: vault.get(f"{t}:{u}:{p}"))
    monkeypatch.setattr(
        reg, "delete_provider_secret", lambda t, u, p: vault.pop(f"{t}:{u}:{p}", None)
    )
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    settings_path = tmp_path / "model_settings.json"
    store = ModelSettingsStore(settings_path)
    sessions = SessionStore(
        access_tokens={
            "tok": AuthenticatedPrincipal("t1", "u1", "u1", "local", "s1", is_admin=True)
        }
    )
    app = FastAPI()
    app.include_router(
        models_router(
            store=store,
            sessions=sessions,
            allowed_origins=frozenset({"http://testserver"}),
            privacy_policy="cloud_allowed",
            fallback_model_name="scripted (offline)",
        )
    )
    client = TestClient(app)
    headers = {"Authorization": "Bearer tok", "Origin": "http://testserver"}

    # Connect Anthropic with a secret key -> key stored in vault, never in JSON file or response.
    res = client.post(
        "/api/models/providers/anthropic/connect",
        json={"api_key": "sk-ant-live-secret-abc", "default_model": "claude-sonnet-4-5"},
        headers=headers,
    )
    assert res.status_code == 200
    assert "sk-ant-live-secret-abc" not in res.text
    assert "sk-ant-live-secret-abc" not in settings_path.read_text(encoding="utf-8")
    assert vault["t1:u1:anthropic"] == "sk-ant-live-secret-abc"

    # Switch to a specific custom model ID.
    sw = client.put(
        "/api/models/active",
        json={"provider_id": "anthropic", "model_name": "claude-opus-4-5"},
        headers=headers,
    )
    assert sw.status_code == 200
    assert sw.json()["active"]["model_name"] == "claude-opus-4-5"

    # Custom OpenAI-compatible rejects insecure non-loopback http:// URL.
    bad = client.post(
        "/api/models/providers/openai_compatible/connect",
        json={"base_url": "http://untrusted.example/v1"},
        headers=headers,
    )
    assert bad.status_code == 400

    # Local-only privacy rejects switching to cloud provider.
    with pytest.raises(ValueError, match="cloud"):
        store.set_active(
            "t1",
            "u1",
            provider_id="anthropic",
            model_name="claude-sonnet-4-5",
            privacy_policy="local_only",
        )

    # Disconnect removes key from vault and resets active model cleanly.
    disc = client.post("/api/models/providers/anthropic/disconnect", headers=headers)
    assert disc.status_code == 200
    assert "t1:u1:anthropic" not in vault
    overview = json.loads(client.get("/api/models", headers=headers).text)
    assert overview["active"]["provider_id"] == "default"
    assert set(PROVIDER_SPECS) == {"google", "openai", "anthropic", "ollama", "openai_compatible"}


def test_gemini_live_model_filter_keeps_chat_models_only() -> None:
    from agent_platform.adapters.models.registry import _is_supported_gemini_chat_model

    kept = [
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash",
        "gemini-2.5-pro",
        "gemini-2.5-flash",
    ]
    dropped = [
        "gemma-3-27b-it",
        "gemini-2.5-flash-preview-tts",
        "gemini-2.5-flash-image-preview",
        "gemini-2.5-flash-native-audio-dialog",
        "gemini-embedding-001",
        "gemini-2.0-flash-exp",
        "gemini-2.5-pro-001",
        "gemini-1.5-flash-002",
        "gemini-robotics-er-1.5",
        "imagen-3.0-generate-002",
    ]
    for model_id in kept:
        assert _is_supported_gemini_chat_model(model_id), f"Expected to keep {model_id}"
    for model_id in dropped:
        assert not _is_supported_gemini_chat_model(model_id), f"Expected to drop {model_id}"
