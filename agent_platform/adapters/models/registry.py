"""Hybrid model provider catalog, credential store, and dynamic client factory.

Supports direct LangChain providers (Google, OpenAI, Anthropic, Ollama) plus one
OpenAI-compatible endpoint (OpenRouter, Groq, Together, LM Studio, vLLM, etc.).
User-entered API keys are stored strictly in the OS keyring — never in SQLite or
returned to the browser.
"""

from __future__ import annotations

import contextlib
import importlib
import importlib.util
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse
from urllib.request import Request as UrlRequest
from urllib.request import urlopen

from agent_platform.adapters.models.langchain_model import (
    LangChainTaskModel,
    ModelProviderError,
)

KEYRING_SERVICE = "agent-platform"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"

ProviderKind = Literal["cloud", "local", "hybrid"]
CredentialSource = Literal["env", "keyring", "none"]

_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


@dataclass(frozen=True, slots=True)
class ModelProviderSpec:
    """Single source of truth for one model provider option."""

    provider_id: str
    display_name: str
    kind: ProviderKind
    note: str
    module_name: str
    install_hint: str
    default_model: str
    curated_models: tuple[str, ...]
    env_key: str | None = None
    env_base_url: str | None = None
    requires_api_key: bool = True
    requires_base_url: bool = False
    default_base_url: str | None = None


PROVIDER_SPECS: dict[str, ModelProviderSpec] = {
    "google": ModelProviderSpec(
        provider_id="google",
        display_name="Google Gemini",
        kind="cloud",
        note="Fast starter models with generous free tier.",
        module_name="langchain_google_genai",
        install_hint="uv sync --extra google",
        default_model="gemini-3.5-flash-lite",
        curated_models=(
            "gemini-3.5-flash-lite",
            "gemini-2.5-pro",
        ),
        env_key="GOOGLE_API_KEY",
    ),
    "openai": ModelProviderSpec(
        provider_id="openai",
        display_name="OpenAI",
        kind="cloud",
        note="GPT models directly from OpenAI.",
        module_name="langchain_openai",
        install_hint="uv add langchain-openai",
        default_model="gpt-4.1-mini",
        curated_models=(
            "gpt-4.1-mini",
            "gpt-4.1",
            "o4-mini",
        ),
        env_key="OPENAI_API_KEY",
    ),
    "anthropic": ModelProviderSpec(
        provider_id="anthropic",
        display_name="Anthropic",
        kind="cloud",
        note="Claude models directly from Anthropic.",
        module_name="langchain_anthropic",
        install_hint="uv add langchain-anthropic",
        default_model="claude-sonnet-4-5",
        curated_models=(
            "claude-sonnet-4-5",
            "claude-haiku-4-5",
            "claude-opus-4-5",
        ),
        env_key="ANTHROPIC_API_KEY",
    ),
    "ollama": ModelProviderSpec(
        provider_id="ollama",
        display_name="Ollama",
        kind="local",
        note="Runs locally with no data leaving your computer.",
        module_name="langchain_ollama",
        install_hint="uv add langchain-ollama",
        default_model="llama3.2",
        curated_models=("llama3.2", "qwen2.5", "mistral"),
        requires_api_key=False,
        requires_base_url=True,
        env_base_url="OLLAMA_BASE_URL",
        default_base_url=DEFAULT_OLLAMA_URL,
    ),
    "openai_compatible": ModelProviderSpec(
        provider_id="openai_compatible",
        display_name="Custom OpenAI-compatible",
        kind="hybrid",
        note="OpenRouter, Groq, Together, LM Studio, or vLLM via one base URL.",
        module_name="langchain_openai",
        install_hint="uv add langchain-openai",
        default_model="openai/gpt-4.1-mini",
        curated_models=(),
        env_key="OPENAI_COMPAT_API_KEY",
        env_base_url="OPENAI_COMPAT_BASE_URL",
        requires_api_key=False,
        requires_base_url=True,
    ),
}


def is_loopback_url(url: str) -> bool:
    """Return True when a URL targets loopback HTTP or HTTPS."""
    parsed = urlparse(url.strip())
    return parsed.hostname in _LOOPBACK_HOSTS


def validate_base_url(raw_url: str) -> str:
    """Allow HTTPS anywhere, or HTTP only on loopback hosts."""
    cleaned = raw_url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if not parsed.netloc:
        raise ValueError("Enter a valid base URL including http:// or https://.")
    if parsed.scheme == "https":
        return cleaned
    if parsed.scheme == "http" and parsed.hostname in _LOOPBACK_HOSTS:
        return cleaned
    raise ValueError("Base URL must use https:// (http:// is allowed only for localhost).")


def is_package_installed(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def _keyring_account(tenant_id: str, user_id: str, provider_id: str) -> str:
    return f"model:{tenant_id}:{user_id}:{provider_id}"


def save_provider_secret(tenant_id: str, user_id: str, provider_id: str, secret: str) -> None:
    """Store an API key strictly in the OS keyring (never plaintext on disk)."""
    try:
        import keyring
        from keyring.errors import KeyringError
    except ImportError as exc:
        raise ModelProviderError(
            "OS keyring is not installed. "
            "Run `uv sync --extra notifications` or set the key in .env."
        ) from exc
    try:
        keyring.set_password(
            KEYRING_SERVICE,
            _keyring_account(tenant_id, user_id, provider_id),
            secret.strip(),
        )
    except KeyringError as exc:
        raise ModelProviderError(
            "Could not save API key in the OS keyring. Set the key in .env instead."
        ) from exc


def load_provider_secret(tenant_id: str, user_id: str, provider_id: str) -> str | None:
    try:
        import keyring
        from keyring.errors import KeyringError
    except ImportError:
        return None
    try:
        value = keyring.get_password(
            KEYRING_SERVICE, _keyring_account(tenant_id, user_id, provider_id)
        )
        return value.strip() if value and value.strip() else None
    except KeyringError:
        return None


def delete_provider_secret(tenant_id: str, user_id: str, provider_id: str) -> None:
    try:
        import keyring
        from keyring.errors import KeyringError
    except ImportError:
        return
    with contextlib.suppress(KeyringError):
        keyring.delete_password(KEYRING_SERVICE, _keyring_account(tenant_id, user_id, provider_id))


def _import_chat_class(module_name: str, class_name: str, spec: ModelProviderSpec) -> Any:
    """Lazy-import an optional LangChain chat model class without hard dependencies."""
    try:
        module = importlib.import_module(module_name)
        return getattr(module, class_name)
    except (ImportError, AttributeError) as exc:
        raise ModelProviderError(
            f"{spec.display_name} package is not installed. Run: {spec.install_hint}"
        ) from exc


def build_chat_client(
    spec: ModelProviderSpec,
    *,
    model_name: str,
    api_key: str | None = None,
    base_url: str | None = None,
    timeout_seconds: float = 20.0,
) -> Any:
    """Instantiate the matching LangChain chat client for `spec`."""
    if spec.provider_id == "google":
        cls = _import_chat_class("langchain_google_genai", "ChatGoogleGenerativeAI", spec)
        return cls(
            model=model_name,
            google_api_key=api_key,
            temperature=0.2,
            timeout=timeout_seconds,
            max_retries=1,
        )
    if spec.provider_id in {"openai", "openai_compatible"}:
        cls = _import_chat_class("langchain_openai", "ChatOpenAI", spec)
        kwargs: dict[str, Any] = {
            "model": model_name,
            "temperature": 0.2,
            "timeout": timeout_seconds,
            "max_retries": 1,
        }
        if api_key:
            kwargs["api_key"] = api_key
        elif spec.provider_id == "openai_compatible":
            # Local OpenAI-compatible servers (LM Studio, vLLM) accept a placeholder key.
            kwargs["api_key"] = "local-unused"
        if base_url:
            kwargs["base_url"] = base_url
        return cls(**kwargs)
    if spec.provider_id == "anthropic":
        cls = _import_chat_class("langchain_anthropic", "ChatAnthropic", spec)
        return cls(
            model_name=model_name,
            api_key=api_key,
            temperature=0.2,
            timeout=timeout_seconds,
            max_retries=1,
        )
    if spec.provider_id == "ollama":
        cls = _import_chat_class("langchain_ollama", "ChatOllama", spec)
        return cls(
            model=model_name,
            base_url=base_url or DEFAULT_OLLAMA_URL,
            temperature=0.2,
        )
    raise ModelProviderError(f"Unsupported model provider: {spec.provider_id}")


def build_task_model(
    spec: ModelProviderSpec,
    *,
    model_name: str,
    api_key: str | None = None,
    base_url: str | None = None,
) -> LangChainTaskModel:
    """Create a `LangChainTaskModel` with accurate local-vs-cloud enforcement."""
    is_local = spec.provider_id == "ollama" or (
        spec.provider_id == "openai_compatible"
        and bool(base_url)
        and is_loopback_url(base_url or "")
    )
    return LangChainTaskModel(
        provider_label=spec.display_name,
        model_name=model_name,
        api_key=api_key,
        base_url=base_url,
        is_local=is_local,
        client_factory=lambda **kw: build_chat_client(spec, **kw),
        configured_attempts=1 if spec.provider_id == "google" else None,
    )


_GEMINI_EXCLUDED_TOKENS = (
    "tts",
    "image",
    "imagen",
    "audio",
    "embedding",
    "robotics",
    "computer-use",
    "deep-research",
    "native-audio",
    "live",
    "veo",
    "lyria",
    "exp",
    "thinking-exp",
    "customtools",
    "transcribe",
)


def _is_supported_gemini_chat_model(model_id: str) -> bool:
    """Keep clean Gemini text/chat models and filter noisy specialized/snapshot IDs."""
    lower = model_id.lower()
    if not lower.startswith("gemini-"):
        return False
    if any(token in lower for token in _GEMINI_EXCLUDED_TOKENS):
        return False
    # Skip numbered historical/tuning snapshots like -001, -002, or dated -MM-YYYY suffixes.
    parts = lower.split("-")
    if parts[-1].isdigit() and len(parts[-1]) >= 3:
        return False
    return not (len(parts) >= 2 and parts[-1].isdigit() and parts[-2].isdigit())


def _fetch_json(url: str, *, headers: dict[str, str] | None = None, timeout: float = 5.0) -> Any:
    req = UrlRequest(url, headers=headers or {}, method="GET")
    with urlopen(req, timeout=timeout) as resp:  # noqa: S310 — validated HTTPS/loopback URL
        return json.loads(resp.read().decode("utf-8"))


def fetch_provider_models(
    spec: ModelProviderSpec,
    *,
    api_key: str | None,
    base_url: str | None,
) -> tuple[list[str], Literal["live", "curated"]]:
    """Fetch live model IDs where supported; fall back cleanly to curated starters."""
    try:
        if spec.provider_id == "ollama":
            root = (base_url or DEFAULT_OLLAMA_URL).rstrip("/")
            data = _fetch_json(f"{root}/api/tags")
            names = sorted(
                {
                    str(item["name"]).strip()
                    for item in data.get("models", [])
                    if isinstance(item, dict) and item.get("name")
                }
            )
            if names:
                return names, "live"
        elif spec.provider_id == "openai" and api_key:
            data = _fetch_json(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            names = sorted(
                {
                    str(item["id"]).strip()
                    for item in data.get("data", [])
                    if isinstance(item, dict) and item.get("id")
                }
            )
            if names:
                return names, "live"
        elif spec.provider_id == "openai_compatible" and base_url:
            validated = validate_base_url(base_url)
            endpoint = validated if validated.endswith("/v1") else f"{validated}/v1"
            headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
            data = _fetch_json(f"{endpoint}/models", headers=headers)
            names = sorted(
                {
                    str(item["id"]).strip()
                    for item in data.get("data", [])
                    if isinstance(item, dict) and item.get("id")
                }
            )
            if names:
                return names, "live"
        elif spec.provider_id == "anthropic" and api_key:
            data = _fetch_json(
                "https://api.anthropic.com/v1/models",
                headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"},
            )
            names = sorted(
                {
                    str(item["id"]).strip()
                    for item in data.get("data", [])
                    if isinstance(item, dict) and item.get("id")
                }
            )
            if names:
                return names, "live"
        elif spec.provider_id == "google" and api_key:
            data = _fetch_json(
                "https://generativelanguage.googleapis.com/v1beta/models",
                headers={"x-goog-api-key": api_key},
            )
            names = sorted(
                {
                    model_id
                    for item in data.get("models", [])
                    if isinstance(item, dict)
                    and "generateContent" in (item.get("supportedGenerationMethods") or [])
                    and item.get("name")
                    and _is_supported_gemini_chat_model(
                        model_id := str(item["name"]).removeprefix("models/").strip()
                    )
                }
            )
            if names:
                return names, "live"
    except Exception:
        pass
    return list(spec.curated_models), "curated"


class ModelSettingsStore:
    """Per-user non-secret model metadata stored in a 0600 JSON file; keys stay in keyring/env."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def _read_all(self) -> dict[str, Any]:
        if not self._path.is_file():
            return {}
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except ValueError, OSError:
            return {}

    def _write_all(self, data: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self._path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, sort_keys=True)

    @staticmethod
    def _owner_key(tenant_id: str, user_id: str) -> str:
        return f"{tenant_id}:{user_id}"

    def _owner_state(self, tenant_id: str, user_id: str) -> dict[str, Any]:
        root = self._read_all()
        state = root.get(self._owner_key(tenant_id, user_id))
        return state if isinstance(state, dict) else {}

    def _save_owner_state(self, tenant_id: str, user_id: str, state: dict[str, Any]) -> None:
        root = self._read_all()
        root[self._owner_key(tenant_id, user_id)] = state
        self._write_all(root)

    def resolve_credentials(
        self, tenant_id: str, user_id: str, spec: ModelProviderSpec
    ) -> tuple[str | None, str | None, CredentialSource]:
        """Return `(api_key, base_url, source)` without ever exposing keys to callers."""
        owner = self._owner_state(tenant_id, user_id)
        providers = owner.get("providers") if isinstance(owner.get("providers"), dict) else {}
        saved = providers.get(spec.provider_id) if isinstance(providers, dict) else None
        saved_dict = saved if isinstance(saved, dict) else {}

        saved_key = load_provider_secret(tenant_id, user_id, spec.provider_id)
        env_key = os.environ.get(spec.env_key, "").strip() if spec.env_key else ""
        saved_url = str(saved_dict.get("base_url") or "").strip() or None
        env_url = os.environ.get(spec.env_base_url, "").strip() if spec.env_base_url else ""
        base_url = saved_url or env_url or None

        if saved_key:
            return saved_key, base_url, "keyring"
        if env_key:
            return env_key, base_url, "env"
        if saved_dict.get("connected") and not spec.requires_api_key and base_url:
            return None, base_url, "keyring"
        if not spec.requires_api_key and env_url:
            return None, env_url, "env"
        return None, base_url, "none"

    def provider_status(
        self, tenant_id: str, user_id: str, spec: ModelProviderSpec
    ) -> dict[str, Any]:
        api_key, base_url, source = self.resolve_credentials(tenant_id, user_id, spec)
        owner = self._owner_state(tenant_id, user_id)
        providers = owner.get("providers") if isinstance(owner.get("providers"), dict) else {}
        saved = providers.get(spec.provider_id) if isinstance(providers, dict) else None
        saved_dict = saved if isinstance(saved, dict) else {}

        connected = (
            source != "none"
            and (not spec.requires_api_key or bool(api_key))
            and (not spec.requires_base_url or bool(base_url))
        )
        default_model = str(saved_dict.get("default_model") or "").strip() or spec.default_model
        models = list(spec.curated_models)
        if default_model and default_model not in models:
            models.insert(0, default_model)
        return {
            "id": spec.provider_id,
            "name": spec.display_name,
            "kind": spec.kind,
            "note": spec.note,
            "installed": is_package_installed(spec.module_name),
            "install_hint": spec.install_hint,
            "connected": connected,
            "credential_source": source if connected else "none",
            "requires_api_key": spec.requires_api_key,
            "requires_base_url": spec.requires_base_url,
            "base_url": base_url or spec.default_base_url or "",
            "default_model": default_model,
            "models": models,
            "is_local": spec.provider_id == "ollama"
            or (
                spec.provider_id == "openai_compatible"
                and bool(base_url)
                and is_loopback_url(base_url or "")
            ),
        }

    def list_overview(
        self,
        tenant_id: str,
        user_id: str,
        *,
        fallback_model_name: str,
    ) -> dict[str, Any]:
        owner = self._owner_state(tenant_id, user_id)
        active = owner.get("active") if isinstance(owner.get("active"), dict) else None
        providers = [self.provider_status(tenant_id, user_id, s) for s in PROVIDER_SPECS.values()]
        if active and isinstance(active.get("provider_id"), str):
            pid = active["provider_id"]
            mname = str(active.get("model_name") or "").strip()
            match = next((p for p in providers if p["id"] == pid and p["connected"]), None)
            if pid == "offline":
                active_info = {
                    "provider_id": "offline",
                    "model_name": "Offline test model",
                    "is_local": True,
                }
            elif match is not None and mname:
                active_info = {
                    "provider_id": pid,
                    "model_name": mname,
                    "is_local": bool(match["is_local"]),
                }
            else:
                active_info = {
                    "provider_id": "default",
                    "model_name": fallback_model_name,
                    "is_local": "offline" in fallback_model_name.lower(),
                }
        else:
            active_info = {
                "provider_id": "default",
                "model_name": fallback_model_name,
                "is_local": "offline" in fallback_model_name.lower(),
            }
        return {"active": active_info, "providers": providers}

    def connect(
        self,
        tenant_id: str,
        user_id: str,
        provider_id: str,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        default_model: str | None = None,
    ) -> dict[str, Any]:
        spec = PROVIDER_SPECS.get(provider_id)
        if spec is None:
            raise ValueError(f"Unknown provider: {provider_id}")
        cleaned_url: str | None = None
        if base_url and base_url.strip():
            cleaned_url = validate_base_url(base_url)
        elif spec.requires_base_url:
            if spec.default_base_url:
                cleaned_url = validate_base_url(spec.default_base_url)
            else:
                raise ValueError("Base URL is required for this provider.")

        cleaned_key = (api_key or "").strip() or None
        if spec.requires_api_key and not cleaned_key:
            existing_key, _, _ = self.resolve_credentials(tenant_id, user_id, spec)
            if not existing_key:
                raise ValueError("API key is required for this provider.")
        if cleaned_key:
            save_provider_secret(tenant_id, user_id, provider_id, cleaned_key)

        owner = self._owner_state(tenant_id, user_id)
        raw_providers = owner.get("providers")
        providers: dict[str, Any] = dict(raw_providers) if isinstance(raw_providers, dict) else {}
        entry: dict[str, Any] = {"connected": True}
        if cleaned_url:
            entry["base_url"] = cleaned_url
        if default_model and default_model.strip():
            entry["default_model"] = default_model.strip()[:160]
        providers[provider_id] = entry
        owner["providers"] = providers
        self._save_owner_state(tenant_id, user_id, owner)
        return self.provider_status(tenant_id, user_id, spec)

    def disconnect(self, tenant_id: str, user_id: str, provider_id: str) -> None:
        spec = PROVIDER_SPECS.get(provider_id)
        if spec is None:
            raise ValueError(f"Unknown provider: {provider_id}")
        delete_provider_secret(tenant_id, user_id, provider_id)
        owner = self._owner_state(tenant_id, user_id)
        raw_providers = owner.get("providers")
        providers: dict[str, Any] = dict(raw_providers) if isinstance(raw_providers, dict) else {}
        providers.pop(provider_id, None)
        owner["providers"] = providers
        active = owner.get("active")
        if isinstance(active, dict) and active.get("provider_id") == provider_id:
            owner.pop("active", None)
        self._save_owner_state(tenant_id, user_id, owner)

    def set_active(
        self,
        tenant_id: str,
        user_id: str,
        *,
        provider_id: str,
        model_name: str,
        privacy_policy: Literal["local_only", "cloud_allowed"],
    ) -> dict[str, Any]:
        if provider_id == "offline":
            owner = self._owner_state(tenant_id, user_id)
            owner["active"] = {"provider_id": "offline", "model_name": "Offline test model"}
            self._save_owner_state(tenant_id, user_id, owner)
            return owner["active"]

        spec = PROVIDER_SPECS.get(provider_id)
        if spec is None:
            raise ValueError(f"Unknown provider: {provider_id}")
        status = self.provider_status(tenant_id, user_id, spec)
        if not status["connected"]:
            raise ValueError(f"{spec.display_name} is not connected yet.")
        if not status["is_local"] and privacy_policy != "cloud_allowed":
            raise ValueError(
                f"{spec.display_name} sends data to the cloud; enable cloud AI to select it."
            )
        cleaned_model = model_name.strip()[:160]
        if not cleaned_model:
            raise ValueError("Model name is required.")
        owner = self._owner_state(tenant_id, user_id)
        owner["active"] = {"provider_id": provider_id, "model_name": cleaned_model}
        self._save_owner_state(tenant_id, user_id, owner)
        return {
            "provider_id": provider_id,
            "model_name": cleaned_model,
            "is_local": status["is_local"],
        }

    def resolve_active_model(
        self,
        tenant_id: str,
        user_id: str,
        *,
        fallback_model: Any,
        privacy_policy: Literal["local_only", "cloud_allowed"],
    ) -> Any:
        """Return the user-selected TaskModel if configured; otherwise keep `fallback_model`."""
        from agent_platform.adapters.models.scripted import ScriptedModel

        owner = self._owner_state(tenant_id, user_id)
        active = owner.get("active")
        if not isinstance(active, dict):
            return fallback_model
        pid = active.get("provider_id")
        mname = str(active.get("model_name") or "").strip()
        if pid == "offline":
            return ScriptedModel()
        if not isinstance(pid, str) or pid not in PROVIDER_SPECS or not mname:
            return fallback_model
        spec = PROVIDER_SPECS[pid]
        api_key, base_url, source = self.resolve_credentials(tenant_id, user_id, spec)
        if source == "none":
            return fallback_model
        is_local = spec.provider_id == "ollama" or (
            spec.provider_id == "openai_compatible"
            and bool(base_url)
            and is_loopback_url(base_url or "")
        )
        if not is_local and privacy_policy != "cloud_allowed":
            return fallback_model
        return build_task_model(spec, model_name=mname, api_key=api_key, base_url=base_url)
