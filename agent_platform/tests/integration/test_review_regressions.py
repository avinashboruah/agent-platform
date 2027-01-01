"""Regression checks for the conversation/reliability review, without external services."""

from datetime import UTC, datetime, timedelta

import pytest

from agent_platform.host.context.assembler import HostContextAssembler
from agent_platform.host.conversations.store import ConversationStore
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request

NOW = datetime(2026, 12, 29, tzinfo=UTC)
SCOPE = dict(tenant_id="test", user_id="alice", account_id="personal", agent_id="life-agent")


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "host.db"
    upgrade_schema(path)
    engine = create_host_engine(path)
    yield ConversationStore(engine)
    engine.dispose()


def claim(store, conversation_id, key, now=NOW, privacy="cloud_allowed"):
    return store.claim_turn(
        **SCOPE,
        conversation_id=conversation_id,
        request_key=key,
        request_id=key,
        text=key,
        mode="execute",
        source="web",
        privacy_policy=privacy,
        now=now,
    )


def finish(store, turn, now=NOW):
    return store.complete_turn(
        **SCOPE,
        conversation_id=turn.turn.conversation_id,
        turn_id=turn.turn.turn_id,
        claim_id=turn.claim_id,
        status="completed",
        assistant_reply="Done",
        now=now,
    )


def test_expired_worker_cannot_overwrite_a_replacement_claim(store):
    conv = store.create_conversation(**SCOPE, now=NOW)
    first = claim(store, conv.conversation_id, "first")
    claim(store, conv.conversation_id, "second", NOW + timedelta(minutes=6))
    assert finish(store, first, NOW + timedelta(minutes=7)) is None


@pytest.mark.parametrize(
    "day,expected",
    [
        ("2027-01-05", "not_connected"),
        ("2028-02-29", "not_connected"),
        (None, "not_requested"),
        ("next week", "date_unclear"),
        ("2027-02-30", "date_unclear"),
        ("20270105", "date_unclear"),
        ("2027-01-05/2027-01-06", "date_unclear"),
    ],
)
def test_calendar_date_does_not_silently_substitute_today(tmp_path, day, expected):
    import json

    req = bind_host_request(
        ClientInput(text="Continue planning", request_key="date-validation", timezone="UTC"),
        HostContext(
            tenant_id="test",
            user_id="alice",
            account_id="personal",
            actor_id="alice",
            agent_id="life-agent",
            session_id="test",
            source="web",
            privacy_policy="cloud_allowed",
        ),
    )
    path = tmp_path / "calendar.db"
    upgrade_schema(path)
    engine = create_host_engine(path)
    try:
        assembler = HostContextAssembler(engine=engine, clock=lambda: NOW)
        records = assembler.build_records_context(req, calendar_date=day)
    finally:
        engine.dispose()
    assert records is not None
    calendar = json.loads(records.split("\n", 1)[1])["calendar"]
    assert calendar["status"] == expected
    assert calendar["date"] == (day if expected == "not_connected" else "")


def test_cloud_history_excludes_local_only_exchanges(store):
    conv = store.create_conversation(**SCOPE, now=NOW)
    private = claim(store, conv.conversation_id, "private", privacy="local_only")
    finish(store, private)
    public = claim(store, conv.conversation_id, "public")
    finish(store, public)
    history = store.get_context_exchanges(
        **SCOPE,
        conversation_id=conv.conversation_id,
        before_sequence=3,
        now=NOW,
        privacy_policy="cloud_allowed",
    )
    assert [item.user_text for item in history] == ["public"]


def test_running_worker_is_not_replaced_just_because_ttl_elapsed(store):
    from agent_platform.host.errors import RecordConflictError

    conv = store.create_conversation(**SCOPE, now=NOW)
    first = claim(store, conv.conversation_id, "first")
    store.mark_running(first.claim_id)
    with pytest.raises(RecordConflictError):
        claim(store, conv.conversation_id, "second", NOW + timedelta(minutes=6))
    assert finish(store, first, NOW + timedelta(minutes=7)).status == "completed"
    store.mark_stopped(first.claim_id)
    assert (
        claim(store, conv.conversation_id, "second", NOW + timedelta(minutes=8)).status == "claimed"
    )


def test_retention_sweeps_idle_owners_at_startup_and_periodically(store):
    from agent_platform.host.conversations.retention import ConversationRetentionService
    from agent_platform.host.errors import NotFoundError

    class Scheduler:
        running = False

        def add_job(self, callback, trigger, **kwargs):
            self.callback = callback
            assert trigger == "interval" and kwargs["max_instances"] == 1

        def start(self):
            self.running = True

        def shutdown(self, **kwargs):
            self.running = False

    old = store.create_conversation(**SCOPE, now=NOW)
    now = [NOW + timedelta(days=11)]
    scheduler = Scheduler()
    service = ConversationRetentionService(store, lambda: now[0], scheduler)
    service.start()
    with pytest.raises(NotFoundError):
        store.get_conversation(**SCOPE, conversation_id=old.conversation_id, now=NOW)
    fresh = store.create_conversation(**SCOPE, now=now[0])
    now[0] += timedelta(days=11)
    scheduler.callback()
    with pytest.raises(NotFoundError):
        store.get_conversation(**SCOPE, conversation_id=fresh.conversation_id, now=NOW)
    service.stop()
    assert not scheduler.running


@pytest.mark.parametrize("action", ["update", "complete", "delete"])
def test_task_mutations_enforce_policy_account_and_receipts(tmp_path, monkeypatch, action):
    import asyncio
    import importlib
    import json

    from fastapi import HTTPException
    from starlette.requests import Request

    from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
    from agent_platform.host.permissions.policy import set_permission
    from agent_platform.host.runtime import LocalHostBridge
    from agent_platform.host.tools.tasks import get_task_by_id_conn
    from agent_platform.shared.contracts import (
        ClientInput,
        HostContext,
        ProposedAction,
        bind_host_request,
    )

    module = importlib.import_module("agent_platform.host.api.tasks_routes")

    # Exercise route/service logic directly; event-loop responsiveness has separate tests.
    async def direct(fn, *args, **kwargs):
        return fn(*args, **kwargs)

    monkeypatch.setattr(module, "run_in_threadpool", direct)
    path = tmp_path / "host.db"
    upgrade_schema(path)
    engine = create_host_engine(path)

    def permission(account, tool, effect):
        with engine.begin() as conn:
            set_permission(
                conn,
                **{k: v for k, v in SCOPE.items() if k != "account_id"},
                account_id=account,
                tool_name=tool,
                effect=effect,
                now=NOW,
            )

    permission("personal", "tasks.create", "allow_auto")
    bridge = LocalHostBridge(engine, clock=lambda: NOW)
    req = bind_host_request(
        ClientInput(text="Save draft", request_key="seed", timezone="UTC", mode="execute"),
        HostContext(
            tenant_id="test",
            user_id="alice",
            account_id="personal",
            agent_id="life-agent",
            actor_id="alice",
            session_id="s",
            source="web",
        ),
    )
    prop = ProposedAction.from_args(
        operation_id="hint",
        revision=1,
        tool_name="tasks.create",
        provider="local",
        account_id="personal",
        sources=("user",),
        args={"title": "Draft", "timezone": "UTC"},
    )
    reg = bridge.register_and_check(req, prop)
    receipt = bridge.execute(
        tenant_id="test",
        user_id="alice",
        operation_id=reg.operation_id,
        expected_revision=reg.revision,
    )
    task_id = receipt.target
    assert task_id is not None
    owner = AuthenticatedPrincipal(
        tenant_id="test", user_id="alice", actor_id="alice", account_id="personal", session_id="s"
    )
    other = AuthenticatedPrincipal(
        tenant_id="test", user_id="alice", actor_id="alice", account_id="work", session_id="s"
    )
    router = module.tasks_router(
        engine=engine,
        sessions=SessionStore(access_tokens={"owner": owner, "other": other}),
        allowed_origins=frozenset(),
        clock=lambda: NOW,
        privacy_policy="local_only",
    )
    method = {"update": "PUT", "complete": "POST", "delete": "DELETE"}[action]
    endpoint = next(
        r.endpoint for r in router.routes if method in r.methods and "{task_id}" in r.path
    )

    async def invoke(token):
        payload = {"expected_version": 1, **({"title": "Changed"} if action == "update" else {})}

        async def receive():
            return {
                "type": "http.request",
                "body": json.dumps(payload).encode(),
                "more_body": False,
            }

        request = Request(
            {
                "type": "http",
                "method": method,
                "path": "/",
                "headers": [
                    (b"authorization", f"Bearer {token}".encode()),
                    (b"content-type", b"application/json"),
                ],
            },
            receive,
        )
        kwargs = {"task_id": task_id, "request": request}
        if action == "delete":
            kwargs.update(expected_version=1, confirmed=True)
        return await endpoint(**kwargs)

    try:
        permission("personal", f"tasks.{action}", "deny")
        with pytest.raises(HTTPException) as denied:
            asyncio.run(invoke("owner"))
        assert denied.value.status_code == 403
        permission("work", f"tasks.{action}", "allow_auto")
        with pytest.raises(HTTPException) as foreign:
            asyncio.run(invoke("other"))
        assert foreign.value.status_code == 404
        permission("personal", f"tasks.{action}", "needs_approval")
        assert asyncio.run(invoke("owner")).status_code == 202
        permission("personal", f"tasks.{action}", "allow_auto")
        # A pending immutable approval remains pending even after policy changes.
        # Approve through the normal authoritative approval boundary.
        from agent_platform.host.approvals.service import decide_approval

        pending = json.loads(asyncio.run(invoke("owner")).body)
        decide_approval(
            engine,
            tenant_id="test",
            user_id="alice",
            actor_id="alice",
            approval_id=pending["approval_id"],
            expected_revision=pending["revision"],
            decision="approve",
            now=NOW,
        )
        result = asyncio.run(invoke("owner"))
        assert result.status_code == 200
        replay = json.loads(asyncio.run(invoke("owner")).body)
        assert replay["replayed"] is True
        with engine.connect() as conn:
            saved = get_task_by_id_conn(
                conn, tenant_id="test", user_id="alice", task_id=task_id, include_deleted=True
            )
        assert saved is not None
        assert saved.version == 2
    finally:
        engine.dispose()


def test_fallback_router_receives_history_and_reports_unknown_sdk_retries(tmp_path):
    from types import SimpleNamespace

    from agent_platform.adapters.models.langchain_model import LangChainTaskModel
    from agent_platform.host.metrics import RequestMetricsStore
    from agent_platform.host.skills.router import SkillChoice
    from agent_platform.host.skills.store import SkillCatalogStore
    from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request

    path = tmp_path / "host.db"
    upgrade_schema(path)
    engine = create_host_engine(path)
    seen = []
    metrics = []

    class Structured:
        def invoke(self, messages):
            seen.append(messages)
            return {
                "raw": SimpleNamespace(usage_metadata={"input_tokens": 12, "output_tokens": 2}),
                "parsed": SkillChoice(skill_id="daily-planning"),
                "parsing_error": None,
            }

    class Client:
        def with_structured_output(self, schema, **kwargs):
            return Structured()

    model = LangChainTaskModel(
        provider_label="fake",
        model_name="fake",
        is_local=True,
        client_factory=lambda **kwargs: Client(),
    )
    req = bind_host_request(
        ClientInput(text="Let's do that", request_key="followup", timezone="UTC"),
        HostContext(
            tenant_id="test",
            user_id="alice",
            agent_id="life-agent",
            account_id="personal",
            actor_id="alice",
            session_id="s",
            source="web",
        ),
    )
    try:
        catalog = SkillCatalogStore(engine)
        catalog.set_enabled(
            tenant_id="test",
            user_id="alice",
            agent_id="life-agent",
            skill_id="daily-planning",
            enabled=True,
            now=NOW,
        )
        name, guidance = catalog.resolve_skill_and_guidance(
            req,
            model,
            history_context="Earlier user: choose resume work",
            metric_sink=metrics.append,
        )
        assert name and guidance and "resume" in str(seen)
        assert metrics[0]["purpose"] == "routing"
        assert metrics[0]["input_tokens"] == 12
        assert metrics[0]["retry_count"] is None
        store = RequestMetricsStore()
        store.record(
            request_id="r",
            tenant_id="test",
            user_id="alice",
            purpose="planning",
            provider="fake",
            model="fake",
            status="ok",
            retry_count=None,
        )
        assert store.list_for_owner(tenant_id="test", user_id="alice")[0]["retry_count"] is None
    finally:
        engine.dispose()
