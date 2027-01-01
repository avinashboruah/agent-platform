"""Phase F acceptance tests: honest token/latency/section-char accounting and owner isolation."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from agent_platform.adapters.models.gemini_decision import GeminiDecisionRouter
from agent_platform.adapters.models.langchain_model import (
    LangChainTaskModel,
    ModelProviderError,
    TaskDraft,
)
from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.metrics import RequestMetricsStore, extract_usage_counts
from agent_platform.host.runtime import run_life_agent_request
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request

BASE_TIME = datetime(2026, 12, 29, 9, 30, tzinfo=UTC)
TOKEN_A = "tok_f_user_a"
TOKEN_B = "tok_f_user_b"


def _principal(user_id: str) -> AuthenticatedPrincipal:
    return AuthenticatedPrincipal(
        tenant_id="local",
        user_id=user_id,
        actor_id=user_id,
        account_id="local",
        session_id=f"sess_{user_id}",
    )


@dataclass
class _FakeRawMsg:
    usage_metadata: dict[str, Any] | None = None
    response_metadata: dict[str, Any] | None = None


def test_extract_usage_counts_preserves_unknown_as_none_and_cached_subset() -> None:
    msg = _FakeRawMsg(
        usage_metadata={
            "input_tokens": 120,
            "output_tokens": 45,
            "input_token_details": {"cache_read": 30},
        }
    )
    assert extract_usage_counts(msg) == (120, 45, 30)

    # Missing usage stays None, never fabricated as 0.
    assert extract_usage_counts(_FakeRawMsg(usage_metadata=None)) == (None, None, None)

    # Reject bools and negatives.
    bad = _FakeRawMsg(usage_metadata={"input_tokens": True, "output_tokens": -5})
    assert extract_usage_counts(bad) == (None, None, None)


def test_metrics_recorded_for_router_and_planner_without_prompt_text(tmp_path: Path) -> None:
    db_path = tmp_path / "host.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    metrics = RequestMetricsStore()

    class RawStructured:
        def invoke(self, _messages: Any) -> dict[str, Any]:
            return {
                "raw": _FakeRawMsg(
                    usage_metadata={
                        "input_tokens": 210,
                        "output_tokens": 35,
                        "input_token_details": {"cache_read": 80},
                    }
                ),
                "parsed": TaskDraft(tasks=[], reminders=[], reply="Focus on your CV."),
                "parsing_error": None,
            }

    class FakeRawClient:
        def with_structured_output(self, _schema: Any, *, include_raw: bool = False) -> Any:
            assert include_raw is True
            return RawStructured()

    model = LangChainTaskModel(
        provider_label="Gemini",
        model_name="gemini-3.5-flash-lite",
        api_key="secret-api-key",
        is_local=False,
        clock=lambda: BASE_TIME,
        client_factory=lambda **_kw: FakeRawClient(),
    )

    def fake_decision(
        _url: str, _payload: dict[str, Any], _headers: dict[str, str]
    ) -> dict[str, Any]:
        return {
            "usage": {"total_input_tokens": 90, "cached_tokens": 20},
            "answers": {
                "action_intent": {"choice": "none", "probabilities": {"none": 0.98}},
            },
        }

    router = GeminiDecisionRouter(api_key="secret-api-key", post_json=fake_decision)
    try:
        secret_prompt = "PRIVATE_SENSITIVE_TEXT_NEVER_LOG_ME"
        req = bind_host_request(
            ClientInput(
                text=secret_prompt,
                request_key="metrics-1",
                timezone="Asia/Kolkata",
                mode="execute",
            ),
            HostContext(
                tenant_id="local",
                user_id="user-a",
                actor_id="user-a",
                agent_id="life-agent",
                account_id="local",
                session_id="sess-a",
                source="web",
                privacy_policy="cloud_allowed",
            ),
            request_id="req_metrics_1",
        )
        run_life_agent_request(
            engine=engine,
            checkpoints_path=cp_path,
            request=req,
            model=model,
            decision_router=router,
            metrics_store=metrics,
            clock=lambda: BASE_TIME,
        )

        # Both routing and planning calls recorded under the right owner/request.
        calls_a = metrics.list_for_owner(tenant_id="local", user_id="user-a")
        assert len(calls_a) == 3
        by_purpose = {c["purpose"]: c for c in calls_a}
        assert by_purpose["routing"]["input_tokens"] == 90
        assert by_purpose["routing"]["output_tokens"] is None
        assert by_purpose["routing"]["cached_tokens"] == 20
        assert by_purpose["planning"]["input_tokens"] == 210
        assert by_purpose["planning"]["output_tokens"] == 35
        assert by_purpose["planning"]["cached_tokens"] == 80
        assert by_purpose["planning"]["section_chars"]["user_request"] == len(secret_prompt)
        assert by_purpose["planning"]["elapsed_ms"] is not None

        # No prompt text or secret appears anywhere in recorded metrics.
        serialized = json.dumps(calls_a)
        assert secret_prompt not in serialized
        assert "secret-api-key" not in serialized

        # Cross-user isolation: user-b sees zero metrics.
        assert metrics.list_for_owner(tenant_id="local", user_id="user-b") == []
        summary_a = metrics.summary_for_owner(tenant_id="local", user_id="user-a")
        assert summary_a["total_calls"] == 2
        assert summary_a["memory_recalls"] == 1
        assert by_purpose["memory"]["phase"] == "memory_recall"
        assert by_purpose["memory"]["input_tokens"] is None
        assert summary_a["known_input_tokens"] == 300
        assert summary_a["known_output_tokens"] == 35
        assert summary_a["known_cached_tokens_subset"] == 100

        # API route returns owner-scoped metrics cleanly.
        sessions = SessionStore(
            access_tokens={TOKEN_A: _principal("user-a"), TOKEN_B: _principal("user-b")}
        )
        app = create_app(
            engine=engine,
            checkpoints_path=cp_path,
            sessions=sessions,
            model=model,
            clock=lambda: BASE_TIME,
        )

        async def _check_api() -> None:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://testserver"
            ) as ac:
                res_a = await ac.get(
                    "/api/metrics/requests", headers={"Authorization": f"Bearer {TOKEN_A}"}
                )
                assert res_a.status_code == 200
                assert "summary" in res_a.json()
                assert "calls" in res_a.json()
                assert res_a.headers.get("cache-control") == "no-store"

        asyncio.run(_check_api())
    finally:
        engine.dispose()


def test_parse_failure_still_reports_partial_usage_honestly(tmp_path: Path) -> None:
    metrics = RequestMetricsStore()

    class BrokenParseStructured:
        def invoke(self, _messages: Any) -> dict[str, Any]:
            return {
                "raw": _FakeRawMsg(usage_metadata={"input_tokens": 150, "output_tokens": 12}),
                "parsed": None,
                "parsing_error": ValueError("bad json"),
            }

    class FakeRaw:
        def with_structured_output(self, _schema: Any, *, include_raw: bool = False) -> Any:
            assert include_raw is True
            return BrokenParseStructured()

    model = LangChainTaskModel(
        provider_label="Gemini",
        model_name="gemini-3.5-flash-lite",
        api_key="fake",
        is_local=False,
        clock=lambda: BASE_TIME,
        client_factory=lambda **_kw: FakeRaw(),
    )
    req = bind_host_request(
        ClientInput(text="Hello", request_key="m-fail-1", timezone="Asia/Kolkata", mode="preview"),
        HostContext(
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            agent_id="life-agent",
            account_id="local",
            session_id="sess-a",
            source="web",
            privacy_policy="cloud_allowed",
        ),
        request_id="req_m_fail_1",
    )

    def _sink(d: dict[str, Any]) -> None:
        metrics.record(
            request_id=req.request_id,
            tenant_id=req.tenant_id,
            user_id=req.user_id,
            purpose=d["purpose"],
            provider=d["provider"],
            model=d["model"],
            status=d["status"],
            elapsed_ms=d["elapsed_ms"],
            input_tokens=d["input_tokens"],
            output_tokens=d["output_tokens"],
            cached_tokens=d["cached_tokens"],
            retry_count=d["retry_count"],
            error_category=d["error_category"],
            section_chars=d["section_chars"],
            now=BASE_TIME,
        )

    with pytest.raises(ModelProviderError):
        model.plan(req, memory_notes=(), metric_sink=_sink)
    calls = metrics.list_for_owner(tenant_id="local", user_id="user-a")
    assert len(calls) == 1
    assert calls[0]["status"] == "failed"
    assert calls[0]["input_tokens"] == 150
    assert calls[0]["output_tokens"] == 12
