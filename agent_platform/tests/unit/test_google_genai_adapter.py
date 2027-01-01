"""Unit tests for GoogleGenAIModel security guards and stdlib .env loading."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from agent_platform.adapters.models.google_genai import GoogleGenAIModel, ModelProviderError
from agent_platform.adapters.models.policy_guard import ModelDisclosureError
from agent_platform.host.config import load_dotenv_file
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request


def test_local_only_request_never_invokes_gemini() -> None:
    """A local_only request must raise ModelDisclosureError before creating any client."""
    factory_called = False

    def fail_if_called(**_: object) -> object:
        nonlocal factory_called
        factory_called = True
        raise AssertionError("Gemini client factory must not run for local_only.")

    model = GoogleGenAIModel(api_key="AIzaSYNTHETICTESTKEY123456789", client_factory=fail_if_called)
    req = bind_host_request(
        ClientInput(text="Private journal note", request_key="g-priv-1", timezone="UTC"),
        HostContext(
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            agent_id="life-agent",
            account_id="local",
            session_id="s1",
            source="web",
            privacy_policy="local_only",
        ),
        request_id="req_g_priv",
    )
    with pytest.raises(ModelDisclosureError):
        model.plan(req, memory_notes=())
    assert factory_called is False


def test_provider_error_masks_api_key() -> None:
    """Even if an SDK error echoes the API key, ModelProviderError strips it out."""
    secret = "AIzaSYNTHETICSECRETKEY987654321"

    def broken_factory(**_: object) -> object:
        raise RuntimeError(f"bad request with key={secret} PRIVATE_TOOL_CONTENT")

    model = GoogleGenAIModel(api_key=secret, client_factory=broken_factory)
    req = bind_host_request(
        ClientInput(text="Draft CV", request_key="g-err-1", timezone="UTC"),
        HostContext(
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            agent_id="life-agent",
            account_id="local",
            session_id="s1",
            source="web",
            privacy_policy="cloud_allowed",
        ),
        request_id="req_g_err",
    )
    with pytest.raises(ModelProviderError) as exc_info:
        model.plan(req, memory_notes=())
    assert secret not in str(exc_info.value)
    assert "PRIVATE_TOOL_CONTENT" not in str(exc_info.value)
    assert "RuntimeError" in str(exc_info.value)


def test_dotenv_loader_respects_existing_env_and_missing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Existing OS env vars win over .env entries; missing file returns 0."""
    assert load_dotenv_file(tmp_path / "missing.env") == 0
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\nEXISTING_KEY=\"from-file\"\nNEW_KEY=hello\nexport EXPORTED_KEY='world'\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("EXISTING_KEY", "from-os")
    monkeypatch.delenv("NEW_KEY", raising=False)
    monkeypatch.delenv("EXPORTED_KEY", raising=False)

    assert load_dotenv_file(env_file) == 2
    assert os.environ["EXISTING_KEY"] == "from-os"
    assert os.environ["NEW_KEY"] == "hello"
    assert os.environ["EXPORTED_KEY"] == "world"


def test_serve_refuses_google_provider_without_allow_cloud(tmp_path: Path) -> None:
    """CLI refuses cloud provider unless --allow-cloud or AGENT_PLATFORM_ALLOW_CLOUD=1."""
    clean_env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"AGENT_PLATFORM_ALLOW_CLOUD", "GOOGLE_API_KEY"}
    }
    clean_env["PYTHONPATH"] = str(Path(__file__).resolve().parents[3])
    res = subprocess.run(
        [
            sys.executable,
            "-m",
            "agent_platform",
            "serve",
            "--data-dir",
            str(tmp_path / "srv"),
            "--provider",
            "google",
        ],
        cwd=tmp_path,
        env=clean_env,
        check=False,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 1
    assert "--allow-cloud" in res.stdout
