"""Regressions for actual SDK scoping, restart, expiry and installed skill routing."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import TypedDict

import pytest

from agent_platform.host.errors import ApprovalConflictError, PermissionDeniedError
from agent_platform.host.memory.mem0_backend import HostMemoryRecallAdapter, Mem0QdrantBackend
from agent_platform.host.memory.service import DeletionJournal, FakeMemoryBackend, HostMemoryService
from agent_platform.host.skills.loader import (
    SkillManager,
    _collect_safe_files,
    compute_package_sha256,
)
from agent_platform.host.skills.manifest import TrustEntry
from agent_platform.host.skills.store import SkillCatalogStore
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.tests.unit.test_mem0_backend import _FakeMem0Client
from agent_platform.tests.unit.test_skills import _write_synthetic_skill

NOW = datetime(2026, 12, 31, tzinfo=UTC)


class Scope(TypedDict):
    tenant_id: str
    user_id: str


SCOPE: Scope = {"tenant_id": "test", "user_id": "alice"}


def test_expired_confirmation_never_reaches_backend(tmp_path):
    backend = FakeMemoryBackend()
    service = HostMemoryService(backend=backend, journal=DeletionJournal(tmp_path / "journal.json"))
    suggestion = service.propose(
        **SCOPE,
        owner_agent_id="life-agent",
        text="Study",
        source="user",
        now=NOW,
        ttl=timedelta(seconds=1),
    )
    with pytest.raises(ApprovalConflictError, match="expired"):
        service.confirm(
            **SCOPE, suggestion_id=suggestion.suggestion_id, now=NOW + timedelta(seconds=1)
        )
    assert backend.export_snapshot() == {}


def test_concurrent_confirmation_creates_only_one_memory(tmp_path):
    backend = FakeMemoryBackend()
    service = HostMemoryService(backend=backend, journal=DeletionJournal(tmp_path / "journal.json"))
    suggestion = service.propose(
        **SCOPE, owner_agent_id="life-agent", text="Study", source="user", now=NOW
    )

    def confirm():
        try:
            service.confirm(**SCOPE, suggestion_id=suggestion.suggestion_id, now=NOW)
            return True
        except ApprovalConflictError:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(lambda _: confirm(), range(2))) == 1
    assert len(backend.export_snapshot()) == 1


def test_local_only_never_queries_cloud_memory_even_with_a_cached_answer(tmp_path):
    class Spy(_FakeMem0Client):
        searches = 0

        def search(self, *args, **kwargs):
            self.searches += 1
            return super().search(*args, **kwargs)

    client = Spy()
    backend = Mem0QdrantBackend(
        data_dir=tmp_path,
        api_key="synthetic",
        allow_cloud_embeddings=True,
        client_factory=lambda **kwargs: client,
    )
    service = HostMemoryService(backend=backend, journal=DeletionJournal(tmp_path / "journal.json"))
    suggestion = service.propose(
        **SCOPE, owner_agent_id="life-agent", text="Study", source="user", now=NOW
    )
    with pytest.raises(PermissionDeniedError):
        service.confirm(**SCOPE, suggestion_id=suggestion.suggestion_id, now=NOW)
    service.confirm(
        **SCOPE, suggestion_id=suggestion.suggestion_id, now=NOW, privacy_policy="cloud_allowed"
    )
    adapter = HostMemoryRecallAdapter(service)
    assert adapter.recall(
        **SCOPE, agent_id="life-agent", query="Study", privacy_policy="cloud_allowed"
    ) == ("Study",)
    assert client.searches == 1
    assert (
        adapter.recall(**SCOPE, agent_id="life-agent", query="Study", privacy_policy="local_only")
        == ()
    )
    assert client.searches == 1


def test_installed_skill_routes_after_restart_without_original_files(tmp_path):
    db = tmp_path / "host.db"
    upgrade_schema(db)
    engine = create_host_engine(db)
    try:
        pkg = _write_synthetic_skill(tmp_path / "original")
        trust = TrustEntry(
            skill_id="life-management",
            version="1.0.0-beta.1",
            package_sha256=compute_package_sha256(_collect_safe_files(pkg)),
            source="synthetic",
        )
        installed = SkillManager(allowlist={trust.skill_id: trust}).install(pkg)
        catalog = SkillCatalogStore(engine)
        catalog.register(installed)
        assert catalog.enabled_summaries(**SCOPE) == []
        catalog.set_enabled(**SCOPE, agent_id="life-agent", skill_id=trust.skill_id, enabled=True)
        # The original package can be edited; only the verified installed snapshot is used.
        (pkg / "SKILL.md").write_text("Untrusted later change")
        restarted = SkillCatalogStore(engine)
        assert [s.skill_id for s in restarted.enabled_summaries(**SCOPE)] == [trust.skill_id]
        assert restarted.enabled_summaries(tenant_id="test", user_id="bob") == []
        guidance = restarted.load_verified_guidance(
            **SCOPE, agent_id="life-agent", skill_id=trust.skill_id
        )
        assert guidance and "Plan realistically" in guidance and "Untrusted later" not in guidance
        restarted.remove(trust.skill_id)
        again = SkillCatalogStore(engine)
        assert again.enabled_summaries(**SCOPE) == []
        # Reinstallation does not reactivate old grants.
        again.register(installed)
        assert again.enabled_summaries(**SCOPE) == []
    finally:
        engine.dispose()


def test_real_mem0_qdrant_roundtrip_and_cold_restart(tmp_path, monkeypatch):
    # Real SDK and local Qdrant; only model/embedding factories are replaced.
    monkeypatch.setenv("MEM0_TELEMETRY", "false")
    monkeypatch.setenv("MEM0_DIR", str(tmp_path / "mem0-meta"))
    sdk = pytest.importorskip("mem0.memory.main")

    class Embeddings:
        def embed(self, text, *args, **kwargs):
            return [1.0] + [0.0] * 7

        def embed_batch(self, texts, *args, **kwargs):
            return [self.embed(text) for text in texts]

    class NoLLM:
        def generate_response(self, *args, **kwargs):
            pytest.fail("Confirmed memory must not invoke extraction")

    monkeypatch.setattr(sdk.EmbedderFactory, "create", lambda *args, **kwargs: Embeddings())
    monkeypatch.setattr(sdk.LlmFactory, "create", lambda *args, **kwargs: NoLLM())
    db = tmp_path / "host.db"
    upgrade_schema(db)
    engine = create_host_engine(db)
    journal = DeletionJournal(tmp_path / "journal.json")

    def open_memory():
        backend = Mem0QdrantBackend(
            data_dir=tmp_path, embedding_dims=8, api_key="synthetic", allow_cloud_embeddings=True
        )
        return HostMemoryService(backend=backend, journal=journal, engine=engine)

    service = open_memory()
    try:
        suggestion = service.propose(
            **SCOPE,
            owner_agent_id="life-agent",
            text="Study in the morning",
            source="user",
            now=NOW,
        )
        record = service.confirm(
            **SCOPE, suggestion_id=suggestion.suggestion_id, now=NOW, privacy_policy="cloud_allowed"
        )
        other = service.propose(
            tenant_id="test",
            user_id="bob",
            owner_agent_id="life-agent",
            text="Another user's synthetic study preference",
            source="user",
            now=NOW,
        )
        service.confirm(
            tenant_id="test",
            user_id="bob",
            suggestion_id=other.suggestion_id,
            now=NOW,
            privacy_policy="cloud_allowed",
        )
        service.close()
        service = open_memory()
        found = service.recall(
            **SCOPE, agent_id="life-agent", query="morning study", privacy_policy="cloud_allowed"
        )
        assert not found.degraded and [r.record_id for r in found.records] == [record.record_id]
        assert found.records[0].user_id == "alice"
        service.revise(
            **SCOPE,
            record_id=record.record_id,
            expected_revision=1,
            new_text="Study in the evening",
            actor="user",
            now=NOW,
            privacy_policy="cloud_allowed",
        )
        service.grant_share(
            **SCOPE,
            record_id=record.record_id,
            target_agent_id="research-agent",
            now=NOW,
            privacy_policy="cloud_allowed",
        )
        assert [
            r.text
            for r in service.recall(
                **SCOPE, agent_id="research-agent", query="study", privacy_policy="cloud_allowed"
            ).records
        ] == ["Study in the evening"]
        service.revoke_share(
            **SCOPE,
            record_id=record.record_id,
            target_agent_id="research-agent",
            now=NOW,
            privacy_policy="cloud_allowed",
        )
        assert (
            service.recall(
                **SCOPE, agent_id="research-agent", query="study", privacy_policy="cloud_allowed"
            ).records
            == ()
        )
        assert isinstance(service._backend, Mem0QdrantBackend)
        removed_id = service._backend._id_map[record.record_id]
        service.forget(**SCOPE, record_id=record.record_id)
        assert service._backend._ensure_client().get(removed_id) is None
        service.close()
        service = open_memory()
        assert (
            service.recall(
                **SCOPE, agent_id="life-agent", query="study", privacy_policy="cloud_allowed"
            ).records
            == ()
        )
    finally:
        service.close()
        engine.dispose()


def test_memory_api_keeps_health_responsive_and_reports_actual_backend(tmp_path):
    import asyncio
    import threading

    import httpx

    from agent_platform.host.api.app import create_app
    from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore

    entered = threading.Event()
    release = threading.Event()
    completed = threading.Event()

    class SlowBackend(FakeMemoryBackend):
        def put(self, record, *, infer=False):
            entered.set()
            if not release.wait(3):
                raise RuntimeError("Test release timed out")
            super().put(record, infer=infer)
            completed.set()

    db = tmp_path / "host.db"
    upgrade_schema(db)
    engine = create_host_engine(db)
    service = HostMemoryService(
        backend=SlowBackend(), journal=DeletionJournal(tmp_path / "journal.json"), engine=engine
    )
    app = create_app(
        engine=engine,
        checkpoints_path=tmp_path / "checkpoints.db",
        memory_service=service,
        memory_mode="mem0",
        sessions=SessionStore(
            access_tokens={
                "synthetic": AuthenticatedPrincipal("test", "alice", "alice", "personal", "test")
            }
        ),
        allowed_origins=frozenset({"http://testserver"}),
    )

    async def exercise():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            headers={"Authorization": "Bearer synthetic", "Origin": "http://testserver"},
        ) as client:
            pending = asyncio.create_task(
                client.post("/api/memory", json={"text": "Study in the morning"})
            )
            try:
                assert await asyncio.to_thread(entered.wait, 2)
                assert not completed.is_set()
                response = await asyncio.wait_for(client.get("/api/health"), timeout=1)
                assert response.status_code == 200 and not completed.is_set()
            finally:
                release.set()
            assert (await pending).status_code == 200
            assert (await client.get("/api/memory")).json()["memory_mode"] == "fake"

    async def bounded_exercise():
        from agent_platform.tests.async_support import require_worker_wakeups

        require_worker_wakeups()

        # A timer also bounds wakeups on restricted test hosts; blocked API work
        # would still stop both this timer and the concurrent health request.
        async def tick():
            while True:
                await asyncio.sleep(0.02)

        ticker = asyncio.create_task(tick())
        try:
            await asyncio.wait_for(exercise(), timeout=6)
        finally:
            ticker.cancel()
            await asyncio.gather(ticker, return_exceptions=True)

    try:
        asyncio.run(bounded_exercise())
    finally:
        release.set()
        engine.dispose()


def test_trusted_install_assign_update_and_remove_use_the_agent_catalog(tmp_path):
    import asyncio

    import httpx

    from agent_platform.host.api.app import create_app
    from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore

    db = tmp_path / "host.db"
    upgrade_schema(db)
    engine = create_host_engine(db)
    package = _write_synthetic_skill(tmp_path / "v1")
    trust = TrustEntry(
        skill_id="life-management",
        version="1.0.0-beta.1",
        package_sha256=compute_package_sha256(_collect_safe_files(package)),
        source="synthetic",
    )
    sessions = SessionStore(
        access_tokens={
            "admin": AuthenticatedPrincipal("test", "alice", "alice", "personal", "a", True),
            "bob": AuthenticatedPrincipal("test", "bob", "bob", "personal", "b"),
        }
    )

    def make_app(trusted):
        return create_app(
            engine=engine,
            checkpoints_path=tmp_path / "checkpoints.db",
            sessions=sessions,
            skills=SkillManager(allowlist={trusted.skill_id: trusted}),
            allowed_origins=frozenset({"http://testserver"}),
        )

    async def exercise():
        headers = {"Authorization": "Bearer admin", "Origin": "http://testserver"}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=make_app(trust)),
            base_url="http://testserver",
            headers=headers,
        ) as client:
            response = await client.post("/api/skills/install", json={"path": str(package)})
            assert response.status_code == 200 and response.json()["permissions_granted"] == 0
            assigned = await client.post(
                "/api/skills/life-management/assign", json={"agent_id": "life-agent"}
            )
            assert assigned.status_code == 200 and assigned.json()["enabled_for_agents"] == [
                "life-agent"
            ]
            assigned_other_agent = await client.post(
                "/api/skills/life-management/assign", json={"agent_id": "research-agent"}
            )
            assert assigned_other_agent.status_code == 200
            disabled_other_agent = await client.post(
                "/api/skills/life-management/disable", json={"agent_id": "research-agent"}
            )
            assert disabled_other_agent.status_code == 200
            catalog = SkillCatalogStore(engine)
            assert catalog.enabled_summaries(**SCOPE, agent_id="research-agent") == []
            assert [s.skill_id for s in catalog.enabled_summaries(**SCOPE)] == ["life-management"]
            other = await client.get("/api/skills", headers={"Authorization": "Bearer bob"})
            assert (
                next(s for s in other.json()["skills"] if s["id"] == "life-management")[
                    "enabled_for_agents"
                ]
                == []
            )
        newer = _write_synthetic_skill(tmp_path / "v2", version="1.0.0-beta.2")
        new_trust = TrustEntry(
            skill_id=trust.skill_id,
            version="1.0.0-beta.2",
            package_sha256=compute_package_sha256(_collect_safe_files(newer)),
            source="synthetic",
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=make_app(new_trust)),
            base_url="http://testserver",
            headers=headers,
        ) as client:
            response = await client.post(
                "/api/skills/life-management/update", json={"path": str(newer)}
            )
            assert response.status_code == 200 and response.json()["version"] == "1.0.0-beta.2"
            current = SkillCatalogStore(engine)
            assert [s.version for s in current.enabled_summaries(**SCOPE)] == ["1.0.0-beta.2"]
            (newer / "SKILL.md").write_text("Changed after pinning")
            assert (
                await client.post("/api/skills/life-management/update", json={"path": str(newer)})
            ).status_code == 403
            response = await client.delete("/api/skills/life-management")
            assert response.status_code == 200 and response.json()["removed"]
            assert SkillCatalogStore(engine).enabled_summaries(**SCOPE) == []

    try:
        asyncio.run(exercise())
    finally:
        engine.dispose()


def test_external_package_pins_come_from_admin_configuration(tmp_path, monkeypatch):
    import json

    package = _write_synthetic_skill(tmp_path / "package")
    digest = compute_package_sha256(_collect_safe_files(package))
    monkeypatch.setenv(
        "AGENT_PLATFORM_SKILL_ALLOWLIST_JSON",
        json.dumps(
            [
                {
                    "skill_id": "life-management",
                    "version": "1.0.0-beta.1",
                    "package_sha256": digest,
                    "source": "synthetic-admin-review",
                }
            ]
        ),
    )
    assert SkillManager.from_environment().install(package).package_sha256 == digest
    monkeypatch.setenv("AGENT_PLATFORM_SKILL_ALLOWLIST_JSON", "[]")
    with pytest.raises(PermissionDeniedError):
        SkillManager.from_environment().install(package)
