"""Phase A acceptance tests: non-blocking requests, admission limits, and decision HTTP safety."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest
from _pytest.logging import LogCaptureFixture

from agent_platform.adapters.models.gemini_decision import (
    DecisionRequestError,
    GeminiDecisionRouter,
    _post_json_no_redirect,
    validate_decision_endpoint,
)
from agent_platform.adapters.models.scripted import ModelPlan
from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.permissions.policy import seed_local_task_policy
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.tools.tasks import list_tasks
from agent_platform.shared.contracts import HostRequest, ProposedAction

BASE_TIME = datetime(2026, 12, 29, 6, 30, tzinfo=UTC)
TOKEN_A = "tok_phase_a_synthetic_user"


def _make_principal() -> AuthenticatedPrincipal:
    return AuthenticatedPrincipal(
        tenant_id="local",
        user_id="user-a",
        actor_id="user-a",
        account_id="local",
        session_id="sess-a",
        is_admin=True,
    )


def test_validate_decision_endpoint_rejects_unsafe_urls() -> None:
    assert (
        validate_decision_endpoint("https://generativelanguage.googleapis.com/v1beta/decisions")
        == "https://generativelanguage.googleapis.com/v1beta/decisions"
    )
    for bad in (
        "http://generativelanguage.googleapis.com/v1beta/decisions",
        "https://evil.example/v1beta/decisions",
        "https://user:pass@generativelanguage.googleapis.com/v1beta/decisions",
        "https://generativelanguage.googleapis.com/other",
        "https://generativelanguage.googleapis.com/v1beta/decisions#frag",
    ):
        with pytest.raises(ValueError):
            validate_decision_endpoint(bad)


def test_decision_transport_blocks_redirects_and_oversized_responses() -> None:
    redirect_target_hits: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "/target")
                self.end_headers()
                return
            if self.path == "/target":
                redirect_target_hits.append(self.headers.get("x-goog-api-key", ""))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"answers":{}}')
                return
            if self.path == "/huge":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"answers":"' + (b"x" * 2048) + b'"}')
                return
            if self.path == "/bad-key":
                body = json.dumps(
                    {
                        "error": {
                            "message": "PRIVATE_USER_TEXT_DO_NOT_LOG",
                            "details": [{"reason": "API_KEY_INVALID"}],
                        }
                    }
                ).encode("utf-8")
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:
            del format, args

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        with pytest.raises(DecisionRequestError) as redir_exc:
            _post_json_no_redirect(
                f"{base}/redirect",
                {"input": "hello"},
                {"x-goog-api-key": "synthetic-secret"},
            )
        assert redir_exc.value.category == "redirect_blocked"
        assert redirect_target_hits == []

        with pytest.raises(DecisionRequestError) as huge_exc:
            _post_json_no_redirect(
                f"{base}/huge",
                {"input": "hello"},
                {"x-goog-api-key": "synthetic-secret"},
                max_bytes=256,
            )
        assert huge_exc.value.category == "response_too_large"

        with pytest.raises(DecisionRequestError) as key_exc:
            _post_json_no_redirect(
                f"{base}/bad-key",
                {"input": "hello"},
                {"x-goog-api-key": "synthetic-secret"},
            )
        assert key_exc.value.category == "api_key_invalid"
        assert key_exc.value.status_code == 400
    finally:
        server.shutdown()
        server.server_close()


def test_decision_threshold_ownership_invalid_confidence_and_safe_logs(
    caplog: LogCaptureFixture,
) -> None:
    for bad_threshold in (0.0, -0.5, 1.2, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            GeminiDecisionRouter(api_key="fake", save_threshold=bad_threshold)  # type: ignore[arg-type]

    answer_box: dict[str, Any] = {
        "answers": {
            "action_intent": {
                "choice": "save_task",
                "probabilities": {"save_task": 0.75},
            }
        }
    }

    def fake_post(_url: str, _payload: dict[str, Any], _headers: dict[str, str]) -> dict[str, Any]:
        return answer_box

    low_gate = GeminiDecisionRouter(api_key="fake", save_threshold=0.60, post_json=fake_post)
    high_gate = GeminiDecisionRouter(api_key="fake", save_threshold=0.85, post_json=fake_post)
    assert (
        low_gate.decide(
            text="Save task", enabled_skills=[], privacy_policy="cloud_allowed"
        ).allow_auto_tasks
        is True
    )
    assert (
        high_gate.decide(
            text="Save task", enabled_skills=[], privacy_policy="cloud_allowed"
        ).allow_auto_tasks
        is False
    )

    # Reject NaN, inf, out-of-range, and bool confidences cleanly.
    for invalid_prob in (float("nan"), float("inf"), 1.5, -0.1, True):
        answer_box["answers"]["action_intent"]["probabilities"]["save_task"] = invalid_prob
        out = low_gate.decide(text="Save task", enabled_skills=[], privacy_policy="cloud_allowed")
        assert out.action_intent is None
        assert out.allow_auto_tasks is None

    # Fixed error category logged; neither secret nor private input appears in logs.
    def leaking_post(
        _url: str, _payload: dict[str, Any], _headers: dict[str, str]
    ) -> dict[str, Any]:
        raise OSError("secret-token private-user-message")

    noisy = GeminiDecisionRouter(api_key="secret-token", post_json=leaking_post)
    with caplog.at_level(logging.WARNING):
        out = noisy.decide(
            text="private-user-message", enabled_skills=[], privacy_policy="cloud_allowed"
        )
    assert out.action_intent is None
    joined = " ".join(r.getMessage() for r in caplog.records)
    assert "category=network_error" in joined
    assert "secret-token" not in joined
    assert "private-user-message" not in joined


def test_normal_request_does_not_block_event_loop_and_bounds_concurrency(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "host.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)

    entered = threading.Event()
    release = threading.Event()

    class BlockingModel:
        def __init__(self) -> None:
            self.calls = 0

        def plan(self, request: HostRequest, *, memory_notes: tuple[str, ...]) -> ModelPlan:
            del memory_notes
            self.calls += 1
            entered.set()
            release.wait(timeout=5.0)
            return ModelPlan(
                reply=f"Saved '{request.text}'",
                proposal=ProposedAction.from_args(
                    operation_id="op_hint",
                    revision=1,
                    tool_name="tasks.create",
                    provider="local",
                    account_id=request.account_id,
                    sources=("user",),
                    args={"title": request.text, "timezone": request.timezone},
                ),
            )

    model = BlockingModel()
    try:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="allow_auto",
                now=BASE_TIME,
            )
        sessions = SessionStore(access_tokens={TOKEN_A: _make_principal()})
        app = create_app(
            engine=engine,
            checkpoints_path=cp_path,
            sessions=sessions,
            model=model,
            clock=lambda: BASE_TIME,
            max_concurrent_requests=1,
        )

        async def _scenario() -> None:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                headers = {"Authorization": f"Bearer {TOKEN_A}"}
                slow_task = asyncio.create_task(
                    ac.post(
                        "/api/requests",
                        json={
                            "version": "1",
                            "text": "Buy groceries",
                            "request_key": "phase-a-1",
                            "timezone": "Asia/Kolkata",
                            "mode": "execute",
                        },
                        headers=headers,
                    )
                )
                # Wait until the worker thread is actively blocked inside model.plan().
                assert await asyncio.to_thread(entered.wait, 3.0)

                # Unrelated endpoints MUST respond while the model call is blocked.
                health = await asyncio.wait_for(ac.get("/api/health"), timeout=1.0)
                assert health.status_code == 200
                meta = await asyncio.wait_for(ac.get("/api/meta", headers=headers), timeout=1.0)
                assert meta.status_code == 200

                # Second concurrent expensive request is rejected predictably with 503 host_busy.
                busy = await asyncio.wait_for(
                    ac.post(
                        "/api/requests",
                        json={
                            "version": "1",
                            "text": "Extra task",
                            "request_key": "phase-a-busy",
                            "timezone": "Asia/Kolkata",
                            "mode": "execute",
                        },
                        headers=headers,
                    ),
                    timeout=1.0,
                )
                assert busy.status_code == 503
                assert busy.json()["code"] == "host_busy"

                release.set()
                first = await slow_task
                assert first.status_code == 200
                assert len(first.json()["result"]["receipts"]) == 1

                # Replaying the exact same request_key after completion does not duplicate tasks.
                replay = await ac.post(
                    "/api/requests",
                    json={
                        "version": "1",
                        "text": "Buy groceries",
                        "request_key": "phase-a-1",
                        "timezone": "Asia/Kolkata",
                        "mode": "execute",
                    },
                    headers=headers,
                )
                assert replay.status_code == 200
                assert replay.json()["replayed"] is True

        asyncio.run(_scenario())
        assert len(list_tasks(engine, tenant_id="local", user_id="user-a")) == 1
    finally:
        release.set()
        engine.dispose()


def test_high_decision_confidence_never_overrides_deny_or_untrusted_source(
    tmp_path: Path,
) -> None:
    from agent_platform.host.permissions.policy import evaluate_policy, set_permission
    from agent_platform.host.runtime import run_life_agent_request
    from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request

    db_path = tmp_path / "host.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)

    class AlwaysTaskModel:
        def plan(self, request: HostRequest, *, memory_notes: tuple[str, ...]) -> ModelPlan:
            del memory_notes
            return ModelPlan(
                reply="Drafted.",
                proposal=ProposedAction.from_args(
                    operation_id="op_hint",
                    revision=1,
                    tool_name="tasks.create",
                    provider="local",
                    account_id=request.account_id,
                    sources=("user",),
                    args={"title": request.text, "timezone": request.timezone},
                ),
            )

    def confident_router(
        _url: str, _payload: dict[str, Any], _headers: dict[str, str]
    ) -> dict[str, Any]:
        return {
            "answers": {
                "action_intent": {
                    "choice": "save_task",
                    "probabilities": {"save_task": 0.99},
                }
            }
        }

    router = GeminiDecisionRouter(api_key="fake", post_json=confident_router)
    try:
        with engine.begin() as conn:
            set_permission(
                conn,
                tenant_id="local",
                user_id="user-a",
                agent_id="life-agent",
                account_id="local",
                tool_name="tasks.create",
                effect="deny",
                now=BASE_TIME,
            )
            # Even with allow_auto elsewhere, untrusted sources downgrade to needs_approval.
            set_permission(
                conn,
                tenant_id="local",
                user_id="user-b",
                agent_id="life-agent",
                account_id="local",
                tool_name="tasks.create",
                effect="allow_auto",
                now=BASE_TIME,
            )
            assert (
                evaluate_policy(
                    conn,
                    tenant_id="local",
                    user_id="user-b",
                    agent_id="life-agent",
                    account_id="local",
                    tool_name="tasks.create",
                    sources=("email",),
                    request_source="web",
                )
                == "needs_approval"
            )

        req_a = bind_host_request(
            ClientInput(
                text="Denied task", request_key="deny-1", timezone="Asia/Kolkata", mode="execute"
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
            request_id="req_deny_1",
        )
        out = run_life_agent_request(
            engine=engine,
            checkpoints_path=cp_path,
            request=req_a,
            model=AlwaysTaskModel(),
            decision_router=router,
            clock=lambda: BASE_TIME,
        )
        assert out.result.status == "failed"
        assert out.result.receipts[0].state == "blocked"
        assert list_tasks(engine, tenant_id="local", user_id="user-a") == []
    finally:
        engine.dispose()


def test_stream_disconnect_does_not_leak_slot_or_duplicate_effect(tmp_path: Path) -> None:
    db_path = tmp_path / "host.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)

    entered = threading.Event()
    release = threading.Event()
    finished = threading.Event()

    class SlowOnceModel:
        def plan(self, request: HostRequest, *, memory_notes: tuple[str, ...]) -> ModelPlan:
            del memory_notes
            entered.set()
            release.wait(timeout=5.0)
            return ModelPlan(
                reply=f"Done '{request.text}'",
                proposal=ProposedAction.from_args(
                    operation_id="op_hint",
                    revision=1,
                    tool_name="tasks.create",
                    provider="local",
                    account_id=request.account_id,
                    sources=("user",),
                    args={"title": request.text, "timezone": request.timezone},
                ),
            )

    try:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="allow_auto",
                now=BASE_TIME,
            )
        sessions = SessionStore(access_tokens={TOKEN_A: _make_principal()})
        app = create_app(
            engine=engine,
            checkpoints_path=cp_path,
            sessions=sessions,
            model=SlowOnceModel(),
            clock=lambda: BASE_TIME,
            max_concurrent_requests=1,
        )

        async def _scenario() -> None:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                headers = {"Authorization": f"Bearer {TOKEN_A}"}

                async def _open_stream() -> None:
                    async with ac.stream(
                        "POST",
                        "/api/requests/stream",
                        json={
                            "version": "1",
                            "text": "Streamed task",
                            "request_key": "stream-disc-1",
                            "timezone": "Asia/Kolkata",
                            "mode": "execute",
                        },
                        headers=headers,
                    ) as resp:
                        async for _chunk in resp.aiter_bytes():
                            pass

                stream_task = asyncio.create_task(_open_stream())
                assert await asyncio.to_thread(entered.wait, 3.0)

                # Simulate client disconnect while worker is still blocked in model.plan().
                stream_task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await stream_task

                # Worker still holds the single admission slot while finishing.
                busy = await asyncio.wait_for(
                    ac.post(
                        "/api/requests",
                        json={
                            "version": "1",
                            "text": "Blocked while worker finishes",
                            "request_key": "stream-disc-busy",
                            "timezone": "Asia/Kolkata",
                            "mode": "execute",
                        },
                        headers=headers,
                    ),
                    timeout=1.0,
                )
                assert busy.status_code == 503
                assert busy.json()["code"] == "host_busy"

                release.set()
                # Wait briefly until the background worker releases the slot and writes task.
                for _ in range(50):
                    if len(list_tasks(engine, tenant_id="local", user_id="user-a")) == 1:
                        finished.set()
                        break
                    await asyncio.sleep(0.05)
                assert finished.is_set()

                # Slot is released again and replaying the same key does not duplicate the task.
                replay = await ac.post(
                    "/api/requests",
                    json={
                        "version": "1",
                        "text": "Streamed task",
                        "request_key": "stream-disc-1",
                        "timezone": "Asia/Kolkata",
                        "mode": "execute",
                    },
                    headers=headers,
                )
                assert replay.status_code == 200
                assert replay.json()["replayed"] is True

        asyncio.run(_scenario())
        assert len(list_tasks(engine, tenant_id="local", user_id="user-a")) == 1
    finally:
        release.set()
        engine.dispose()
