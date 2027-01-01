"""Historical Calendar metadata survives with its chat, without becoming live authority."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import TypedDict

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, update

from agent_platform.adapters.models.langchain_model import LangChainTaskModel, TaskDraft
from agent_platform.agents.life_agent.context import (
    ConversationExchange,
    format_conversation_history,
)
from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.context.assembler import (
    CalendarReadResult,
    HostContextAssembler,
    calendar_read_evidence,
)
from agent_platform.host.conversations.store import ConversationStore
from agent_platform.host.runtime import run_life_agent_request
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.storage.schema import conversation_turns
from agent_platform.shared.calendar_evidence import CalendarReadEvidence
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request
from agent_platform.tests.async_support import require_worker_wakeups

NOW = datetime(2026, 12, 31, 9, tzinfo=UTC)


class Scope(TypedDict):
    tenant_id: str
    user_id: str
    account_id: str
    agent_id: str


SCOPE: Scope = {
    "tenant_id": "test",
    "user_id": "alice",
    "account_id": "local",
    "agent_id": "life-agent",
}


def evidence(**changes):
    return CalendarReadEvidence.model_validate(
        {
            "date": "2027-01-05",
            "timezone": "Asia/Kolkata",
            "observed_at": NOW,
            "status": "ok",
            "returned_event_count": 0,
            **changes,
        }
    )


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "host.db"
    upgrade_schema(path)
    engine = create_host_engine(path)
    yield engine, path
    engine.dispose()


def finish(
    store, conv, *, key="one", observation=None, privacy="cloud_allowed", status="completed"
):
    claim = store.claim_turn(
        **SCOPE,
        conversation_id=conv,
        request_key=key,
        request_id="req_" + key,
        text="Help me plan January 5",
        mode="preview",
        source="web",
        privacy_policy=privacy,
        now=NOW,
    )
    store.complete_turn(
        **SCOPE,
        conversation_id=conv,
        turn_id=claim.turn.turn_id,
        claim_id=claim.claim_id,
        status=status,
        assistant_reply="Which meeting moved?",
        calendar_read=observation,
        now=NOW,
    )
    return claim


def history(store, conv, **changes):
    return store.get_context_exchanges(
        **{**SCOPE, **changes},
        conversation_id=conv,
        before_sequence=100,
        now=NOW,
        privacy_policy="cloud_allowed",
    )


def test_restart_scoping_privacy_and_no_event_content(db):
    engine, path = db
    store = ConversationStore(engine)
    conv = store.create_conversation(**SCOPE, now=NOW).conversation_id
    finish(store, conv, observation=evidence())
    engine.dispose()
    reopened = create_host_engine(path)
    try:
        store = ConversationStore(reopened)
        exchanges = history(store, conv)
        assert exchanges[0].calendar_read == evidence()
        rendered = format_conversation_history(exchanges)
        assert "historical data, not current availability" in rendered
        assert "2027-01-05" in rendered and "observed_at" in rendered
        assert '"returned_event_count":0' in rendered
        assert len(evidence().model_dump_json()) < 512
        for key in SCOPE:
            assert history(store, conv, **{key: "other"}) == ()
        other = store.create_conversation(**SCOPE, now=NOW).conversation_id
        assert history(store, other) == ()
        finish(store, other, key="private", privacy="local_only", observation=evidence())
        assert history(store, other) == ()  # Later cloud use is not retroactive consent.
    finally:
        reopened.dispose()


def test_deleted_or_expired_chat_removes_evidence_and_cannot_be_resurrected(db):
    engine, _ = db
    store = ConversationStore(engine)
    conv = store.create_conversation(**SCOPE, now=NOW).conversation_id
    finish(store, conv, observation=evidence())
    pending = store.claim_turn(
        **SCOPE,
        conversation_id=conv,
        request_key="pending",
        request_id="req_pending",
        text="Continue",
        mode="preview",
        source="web",
        privacy_policy="cloud_allowed",
        now=NOW,
    )
    store.delete_conversation(**SCOPE, conversation_id=conv, now=NOW)
    assert pending.claim_id is not None
    assert (
        store.complete_turn(
            **SCOPE,
            conversation_id=conv,
            turn_id=pending.turn.turn_id,
            claim_id=pending.claim_id,
            status="completed",
            assistant_reply="Late answer",
            calendar_read=evidence(),
            now=NOW,
        )
        is None
    )
    assert history(store, conv) == ()
    expired = store.create_conversation(**SCOPE, now=NOW).conversation_id
    finish(store, expired, key="expires", observation=evidence())
    store.prune_expired(now=NOW + timedelta(days=10))
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(conversation_turns)) == 0


def test_corrupt_metadata_and_failed_turn_do_not_poison_history(db):
    engine, _ = db
    store = ConversationStore(engine)
    conv = store.create_conversation(**SCOPE, now=NOW).conversation_id
    first = finish(store, conv, observation=evidence())
    finish(store, conv, key="failed", status="failed", observation=evidence())
    with engine.begin() as conn:
        conn.execute(
            update(conversation_turns)
            .where(conversation_turns.c.turn_id == first.turn.turn_id)
            .values(calendar_read_json='{"status":"ok","event_titles":["untrusted"]}')
        )
    exchanges = history(store, conv)
    assert len(exchanges) == 1 and exchanges[0].calendar_read is None
    assert "untrusted" not in format_conversation_history(exchanges)


@pytest.mark.parametrize(
    "status", ["ok", "partial", "timeout", "unavailable", "not_connected", "blocked_by_privacy"]
)
def test_metadata_retains_uncertainty_and_discards_event_details(db, status):
    engine, _ = db
    req = bind_host_request(
        ClientInput(text="Plan", request_key="capture", timezone="UTC"),
        HostContext(
            **SCOPE,
            actor_id="alice",
            session_id="test",
            source="web",
            privacy_policy="cloud_allowed",
        ),
    )
    assembler = HostContextAssembler(
        engine=engine,
        clock=lambda: NOW,
        calendar_fetcher=lambda req, day, tz: CalendarReadResult(
            status=status,
            date=day,
            timezone=tz,
            truncated=(status == "partial"),
            events=({"summary": "PRIVATE_EVENT_DETAILS", "start": day + "T10:00:00Z"},)
            if status in {"ok", "partial"}
            else (),
        ),
    )
    records = assembler.build_records_context(req, calendar_date="2027-01-05")
    observed = calendar_read_evidence(records, observed_at=NOW)
    assert observed is not None and observed.status == status
    assert observed.returned_event_count == (1 if status in {"ok", "partial"} else None)
    assert observed.truncated == (status == "partial")
    assert "PRIVATE_EVENT_DETAILS" not in observed.model_dump_json()
    assert calendar_read_evidence(assembler.build_records_context(req), observed_at=NOW) is None
    assert calendar_read_evidence("not JSON", observed_at=NOW) is None


class Client:
    def __init__(self, drafts):
        self.drafts = iter(drafts)
        self.messages = []

    def with_structured_output(self, schema, **kwargs):
        return self

    def invoke(self, messages):
        self.messages.append(messages)
        return next(self.drafts)


def test_next_turn_receives_dated_observation_even_when_reply_omitted_it(db, tmp_path):
    engine, _ = db
    store = ConversationStore(engine)
    conv = store.create_conversation(**SCOPE, now=NOW).conversation_id
    client = Client(
        [
            TaskDraft(calendar_read_date="2027-01-05", reply="Checking"),
            TaskDraft(reply="Start with the saved next action."),
            TaskDraft(reply="Which meeting moved?"),
            TaskDraft(calendar_read_date="2027-01-05", reply="Checking change"),
            TaskDraft(reply="Need the meeting's new time."),
        ]
    )
    model = LangChainTaskModel(
        provider_label="offline",
        model_name="probe",
        is_local=True,
        client_factory=lambda **kwargs: client,
        clock=lambda: NOW,
    )
    reads = []
    observed = []

    def fetch(req, day, tz):
        reads.append(day)
        return CalendarReadResult(status="ok", date=day, timezone=tz)

    assembler = HostContextAssembler(engine=engine, calendar_fetcher=fetch, clock=lambda: NOW)

    def run(key, exchanges=()):
        req = bind_host_request(
            ClientInput(
                text="Help me adjust my plan",
                request_key=key,
                timezone="Asia/Kolkata",
                mode="preview",
            ),
            HostContext(
                **SCOPE,
                actor_id="alice",
                session_id="test",
                source="web",
                privacy_policy="cloud_allowed",
            ),
        )
        return run_life_agent_request(
            engine=engine,
            checkpoints_path=tmp_path / "checkpoints.db",
            request=req,
            model=model,
            context_assembler=assembler,
            conversation_history=exchanges,
            on_calendar_read=observed.append,
            clock=lambda: NOW,
        )

    run("read")
    assert len(observed) == 1 and observed[0].returned_event_count == 0
    finish(store, conv, observation=observed[0])
    run("follow-up", history(store, conv))
    assert observed[0].model_dump_json() in client.messages[2][-1][1]
    assert "not_requested" in client.messages[2][-1][1]  # Historical result is not a new read.
    assert len(reads) == 1 and len(observed) == 1
    run("refresh", history(store, conv))
    assert len(reads) == len(observed) == 2  # Earlier evidence never blocks a permitted refresh.


def test_evidence_uses_existing_whole_exchange_budget():
    exchanges = [
        ConversationExchange(
            sequence=i, user_text="x" * 1500, assistant_reply="y" * 1500, calendar_read=evidence()
        )
        for i in range(10)
    ]
    rendered = format_conversation_history(exchanges)
    assert len(rendered) <= 8000
    assert rendered.count('"observed_at"') == rendered.count("- Turn ")
    assert len(rendered.split('"observed_at"')) > 1


def test_upgrade_from_0013_preserves_existing_chat_and_makes_evidence_optional(tmp_path):
    path = tmp_path / "upgrade.db"
    cfg = Config()
    cfg.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[2] / "host/storage/alembic")
    )
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{path}")
    command.upgrade(cfg, "0013_personality_settings")
    engine = create_host_engine(path)
    conv = ConversationStore(engine).create_conversation(**SCOPE, now=NOW).conversation_id
    stamp = NOW.isoformat()
    with engine.begin() as conn:
        conn.exec_driver_sql(
            """INSERT INTO conversation_turns
        (turn_id,conversation_id,tenant_id,user_id,account_id,agent_id,request_key,request_id,sequence,
         mode,source,privacy_policy,user_text,assistant_reply,status,input_hash,created_at,updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                "old-turn",
                conv,
                "test",
                "alice",
                "local",
                "life-agent",
                "old",
                "req_old",
                1,
                "preview",
                "web",
                "cloud_allowed",
                "Old question",
                "Old answer",
                "completed",
                "hash",
                stamp,
                stamp,
            ),
        )
    engine.dispose()
    upgrade_schema(path)
    engine = create_host_engine(path)
    try:
        exchanges = history(ConversationStore(engine), conv)
        assert len(exchanges) == 1 and exchanges[0].assistant_reply == "Old answer"
        assert exchanges[0].calendar_read is None
    finally:
        engine.dispose()


def test_api_wires_host_evidence_without_accepting_it_from_client(db, tmp_path, monkeypatch):
    engine, _ = db
    monkeypatch.setattr(
        "agent_platform.host.api.app.GeminiDecisionRouter",
        lambda: SimpleNamespace(configured=False),
    )
    principal = AuthenticatedPrincipal(
        tenant_id="test", user_id="alice", actor_id="alice", account_id="local", session_id="test"
    )
    client = Client(
        [
            TaskDraft(calendar_read_date="2027-01-05", reply="Checking"),
            TaskDraft(reply="Calendar is not connected."),
        ]
    )
    model = LangChainTaskModel(
        provider_label="offline",
        model_name="probe",
        is_local=True,
        client_factory=lambda **kwargs: client,
        clock=lambda: NOW,
    )
    app = create_app(
        engine=engine,
        checkpoints_path=tmp_path / "checkpoints.db",
        clock=lambda: NOW,
        sessions=SessionStore(access_tokens={"test-token": principal}),
        model=model,
        privacy_policy="cloud_allowed",
    )
    store = ConversationStore(engine)
    conv = store.create_conversation(**SCOPE, now=NOW).conversation_id

    async def scenario():
        require_worker_wakeups()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            headers={"Authorization": "Bearer test-token"},
        ) as http:
            body = {
                "text": "Plan January 5",
                "request_key": "api-read",
                "timezone": "UTC",
                "mode": "preview",
                "conversation_id": conv,
            }
            response = await http.post("/api/requests", json=body)
            assert response.status_code == 200
            observed = history(store, conv)[0].calendar_read
            assert observed is not None and observed.status == "not_connected"
            response = await http.post(
                "/api/requests",
                json={
                    **body,
                    "request_key": "injection",
                    "calendar_read": evidence().model_dump(mode="json"),
                },
            )
            assert response.status_code == 400

    asyncio.run(scenario())
