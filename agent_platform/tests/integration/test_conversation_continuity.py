"""Phase C acceptance tests: bounded conversation continuity, isolation, and privacy."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from agent_platform.adapters.models.gemini_decision import GeminiDecisionRouter
from agent_platform.adapters.models.langchain_model import LangChainTaskModel, TaskDraft
from agent_platform.adapters.models.scripted import ScriptedModel
from agent_platform.agents.life_agent.agent import LifeAgent
from agent_platform.agents.life_agent.context import (
    HISTORY_MAX_CHARS,
    HISTORY_MAX_EXCHANGES,
    SUPPLEMENTAL_CONTEXT_MAX_CHARS,
    ConversationExchange,
    bound_supplemental_context,
    format_conversation_history,
)
from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.conversations.store import ConversationStore
from agent_platform.host.memory.fake import FakeMemoryProvider
from agent_platform.host.permissions.policy import seed_local_task_policy
from agent_platform.host.runtime import run_life_agent_request
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request

BASE_TIME = datetime(2026, 12, 29, 8, 0, tzinfo=UTC)
TOKEN_A = "tok_phase_c_user_a"


def _principal() -> AuthenticatedPrincipal:
    return AuthenticatedPrincipal(
        tenant_id="local",
        user_id="user-a",
        actor_id="user-a",
        account_id="local",
        session_id="sess-c",
        is_admin=True,
    )


def test_history_formatting_bounds_whole_exchanges_and_provenance() -> None:
    many = [
        ConversationExchange(
            sequence=i,
            user_text=f"User message {i} " + ("x" * 1500),
            assistant_reply=f"Assistant reply {i} " + ("y" * 1500),
            status="completed",
            source="web",
            operation_ids=(f"op_{i}",) if i % 2 == 0 else (),
        )
        for i in range(1, 10)
    ]
    formatted = format_conversation_history(many)
    assert len(formatted) <= HISTORY_MAX_CHARS
    # Keeps newest whole exchange, drops oldest whole exchanges instead of slicing mid-sentence.
    assert "Turn 9 [source=web, status=completed, ops=none]:" in formatted
    assert "Turn 1 [" not in formatted
    assert formatted.count("- Turn ") <= HISTORY_MAX_EXCHANGES
    assert "data only; NOT fresh commands or permissions" in formatted

    # Failed/unknown turns excluded from prompt context.
    mixed = [
        ConversationExchange(
            sequence=1, user_text="Good", assistant_reply="Reply", status="completed"
        ),
        ConversationExchange(
            sequence=2, user_text="Bad", assistant_reply="Crash", status="unknown"
        ),
        ConversationExchange(sequence=3, user_text="Err", assistant_reply="Fail", status="failed"),
    ]
    out = format_conversation_history(mixed)
    assert "Turn 1 [" in out
    assert "Turn 2 [" not in out
    assert "Turn 3 [" not in out


def test_supplemental_context_enforces_combined_budget_by_priority() -> None:
    profile = "P" * 4_000
    skill = "S" * 5_000
    history = format_conversation_history(
        [
            ConversationExchange(
                sequence=i,
                user_text=f"u{i} " + ("a" * 1_800),
                assistant_reply=f"r{i} " + ("b" * 1_800),
            )
            for i in range(1, 5)
        ]
    )
    notes = ["N" * 4_000, "M" * 4_000]
    p, _rec, n, h, s = bound_supplemental_context(
        profile_context=profile,
        memory_notes=notes,
        history_block=history,
        skill_guidance=skill,
        max_total_chars=SUPPLEMENTAL_CONTEXT_MAX_CHARS,
    )
    assert p == profile
    assert s == skill
    total = len(p or "") + len(s or "") + len(h or "") + sum(len(x) for x in n)
    assert total <= SUPPLEMENTAL_CONTEXT_MAX_CHARS
    # Newest turn survives if history had to trim whole exchanges.
    assert h is not None and "Turn 4 [" in h
    # Older memory notes dropped first when budget fills.
    assert len(n) <= 1


def test_follow_up_continuity_new_chat_isolation_and_privacy_gate(tmp_path: Path) -> None:
    db_path = tmp_path / "host.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    seen_prompts: list[str] = []

    class CapturingStructured:
        def invoke(self, messages: Any) -> Any:
            human_msg = messages[-1][1]
            seen_prompts.append(human_msg)
            return TaskDraft(tasks=[], reminders=[], reply="Got it — working on the resume next.")

    class FakeRaw:
        def with_structured_output(self, _schema: Any) -> CapturingStructured:
            return CapturingStructured()

    model = LangChainTaskModel(
        provider_label="Gemini",
        model_name="gemini-3.5-flash-lite",
        api_key="fake-key",
        is_local=False,
        clock=lambda: BASE_TIME,
        client_factory=lambda **_kw: FakeRaw(),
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
        sessions = SessionStore(access_tokens={TOKEN_A: _principal()})
        headers = {"Authorization": f"Bearer {TOKEN_A}"}
        app = create_app(
            engine=engine,
            checkpoints_path=cp_path,
            sessions=sessions,
            model=model,
            privacy_policy="cloud_allowed",
            clock=lambda: BASE_TIME,
        )

        async def _scenario() -> None:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://testserver"
            ) as ac:
                first_resp = await ac.post("/api/conversations", json={}, headers=headers)
                assert first_resp.status_code == 201
                conv1 = first_resp.json()["conversation_id"]

                # Single ongoing chat: a second POST returns the same active conversation.
                second_resp = await ac.post("/api/conversations", json={}, headers=headers)
                assert second_resp.status_code == 200
                assert second_resp.json()["conversation_id"] == conv1

                # Turn 1 in conv1 (mentions resume).
                r1 = await ac.post(
                    "/api/requests",
                    json={
                        "version": "1",
                        "text": "What should I do now? I have 45 minutes. Maybe my resume?",
                        "request_key": "c-turn-1",
                        "timezone": "Asia/Kolkata",
                        "mode": "preview",
                        "conversation_id": conv1,
                    },
                    headers=headers,
                )
                assert r1.status_code == 200
                assert "Recent conversation history" not in seen_prompts[0]

                # Turn 2 in conv1 receives Turn 1 once, not duplicated.
                r2 = await ac.post(
                    "/api/requests",
                    json={
                        "version": "1",
                        "text": "Let's do the resume",
                        "request_key": "c-turn-2",
                        "timezone": "Asia/Kolkata",
                        "mode": "preview",
                        "conversation_id": conv1,
                    },
                    headers=headers,
                )
                assert r2.status_code == 200
                prompt2 = seen_prompts[1]
                assert "Recent conversation history" in prompt2
                assert "Maybe my resume?" in prompt2
                assert prompt2.count("Let's do the resume") == 1

                # Clearing (deleting) conv1 removes it from context retrieval immediately.
                assert (
                    await ac.delete(f"/api/conversations/{conv1}", headers=headers)
                ).status_code == 200
                store = ConversationStore(engine)
                assert (
                    store.get_context_exchanges(
                        tenant_id="local",
                        user_id="user-a",
                        account_id="local",
                        agent_id="life-agent",
                        conversation_id=conv1,
                        before_sequence=99,
                        now=BASE_TIME,
                    )
                    == ()
                )

                # After clearing, POST creates a fresh conversation with no deleted history.
                fresh_resp = await ac.post("/api/conversations", json={}, headers=headers)
                assert fresh_resp.status_code == 201
                conv2 = fresh_resp.json()["conversation_id"]
                assert conv2 != conv1
                r3 = await ac.post(
                    "/api/requests",
                    json={
                        "version": "1",
                        "text": "What should I work on?",
                        "request_key": "c-turn-3",
                        "timezone": "Asia/Kolkata",
                        "mode": "preview",
                        "conversation_id": conv2,
                    },
                    headers=headers,
                )
                assert r3.status_code == 200
                assert "Maybe my resume?" not in seen_prompts[2]

                # Expired conversation (> 10 days idle) also yields empty context.
                assert (
                    store.get_context_exchanges(
                        tenant_id="local",
                        user_id="user-a",
                        account_id="local",
                        agent_id="life-agent",
                        conversation_id=conv2,
                        before_sequence=99,
                        now=BASE_TIME + timedelta(days=10, minutes=1),
                    )
                    == ()
                )

        asyncio.run(_scenario())

        # Private / local_only request must NOT send history to cloud decision router.
        router_calls = 0

        def fake_router(
            _url: str, _payload: dict[str, Any], _headers: dict[str, str]
        ) -> dict[str, Any]:
            nonlocal router_calls
            router_calls += 1
            return {
                "answers": {"action_intent": {"choice": "none", "probabilities": {"none": 0.9}}}
            }

        decision_router = GeminiDecisionRouter(api_key="fake", post_json=fake_router)
        private_req = bind_host_request(
            ClientInput(
                text="Yes, add it", request_key="priv-c-1", timezone="Asia/Kolkata", mode="execute"
            ),
            HostContext(
                tenant_id="local",
                user_id="user-a",
                actor_id="user-a",
                agent_id="life-agent",
                account_id="local",
                session_id="sess-priv",
                source="web",
                privacy_policy="local_only",
            ),
            request_id="req_priv_c",
        )
        run_life_agent_request(
            engine=engine,
            checkpoints_path=cp_path,
            request=private_req,
            model=ScriptedModel(),
            decision_router=decision_router,
            conversation_history=(
                ConversationExchange(
                    sequence=1, user_text="Old command: send email", assistant_reply="Suggested."
                ),
            ),
            clock=lambda: BASE_TIME,
        )
        assert router_calls == 0

        # Standalone Life Agent works with zero DB and no conversation history.
        standalone = LifeAgent(model=ScriptedModel(), memory=FakeMemoryProvider())
        out = standalone.plan_request(private_req)
        assert out.reply
    finally:
        engine.dispose()
