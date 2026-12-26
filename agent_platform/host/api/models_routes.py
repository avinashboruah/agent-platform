"""FastAPI router for hybrid model provider connections and active chat model selection."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent_platform.adapters.models.langchain_model import ModelProviderError
from agent_platform.adapters.models.registry import (
    PROVIDER_SPECS,
    ModelSettingsStore,
    fetch_provider_models,
)
from agent_platform.host.api.auth import (
    SessionStore,
    authenticate_request,
    require_json_and_origin,
    require_origin_only,
)


class ProviderConnectBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    api_key: str | None = Field(default=None, max_length=512)
    base_url: str | None = Field(default=None, max_length=512)
    default_model: str | None = Field(default=None, max_length=160)


class ActiveModelBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider_id: str = Field(min_length=1, max_length=64)
    model_name: str = Field(min_length=1, max_length=160)


def models_router(
    *,
    store: ModelSettingsStore,
    sessions: SessionStore,
    allowed_origins: frozenset[str],
    privacy_policy: Literal["local_only", "cloud_allowed"],
    fallback_model_name: str,
) -> APIRouter:
    """Create routes for Settings provider connections and Chat model selection."""
    router = APIRouter(prefix="/api/models")

    @router.get("")
    async def list_models_overview(request: Request) -> dict[str, Any]:
        principal = authenticate_request(request, sessions)
        return store.list_overview(
            principal.tenant_id,
            principal.user_id,
            fallback_model_name=fallback_model_name,
        )

    @router.post("/providers/{provider_id}/connect")
    async def connect_provider(provider_id: str, request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            body = ProviderConnectBody.model_validate(await request.json())
            status = store.connect(
                principal.tenant_id,
                principal.user_id,
                provider_id,
                api_key=body.api_key,
                base_url=body.base_url,
                default_model=body.default_model,
            )
        except ValidationError, json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid provider payload.") from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except ModelProviderError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        return {"provider": status}

    @router.post("/providers/{provider_id}/disconnect")
    async def disconnect_provider(provider_id: str, request: Request) -> dict[str, Any]:
        require_origin_only(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            store.disconnect(principal.tenant_id, principal.user_id, provider_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        return {"provider_id": provider_id, "connected": False}

    @router.get("/providers/{provider_id}/list")
    async def fetch_provider_model_list(provider_id: str, request: Request) -> dict[str, Any]:
        principal = authenticate_request(request, sessions)
        spec = PROVIDER_SPECS.get(provider_id)
        if spec is None:
            raise HTTPException(status_code=404, detail="Unknown provider.")
        api_key, base_url, _ = store.resolve_credentials(
            principal.tenant_id, principal.user_id, spec
        )
        models, source = fetch_provider_models(spec, api_key=api_key, base_url=base_url)
        return {"provider_id": provider_id, "models": models, "source": source}

    @router.put("/active")
    async def set_active_model(request: Request) -> dict[str, Any]:
        require_json_and_origin(request, allowed_origins=allowed_origins)
        principal = authenticate_request(request, sessions)
        try:
            body = ActiveModelBody.model_validate(await request.json())
            active = store.set_active(
                principal.tenant_id,
                principal.user_id,
                provider_id=body.provider_id,
                model_name=body.model_name,
                privacy_policy=privacy_policy,
            )
        except ValidationError, json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid model selection.") from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        return {"active": active}

    return router
