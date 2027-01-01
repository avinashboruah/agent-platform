"""Integration tests for Step 6A memory lifecycle, taint queue, sharing, deletion, and backup."""

from __future__ import annotations

import json
import stat
from datetime import UTC, datetime
from pathlib import Path

import pytest

from agent_platform.host.errors import ApprovalConflictError, PermissionDeniedError
from agent_platform.host.memory.service import (
    DeletionJournal,
    FakeMemoryBackend,
    HostMemoryService,
)
from agent_platform.host.storage.db import create_host_engine, upgrade_schema

BASE_TIME = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)


def test_memory_propose_confirm_revise_share_and_isolation(tmp_path: Path) -> None:
    """Pending stays hidden; confirm uses infer=False; share/revoke & owner locks hold."""
    backend = FakeMemoryBackend()
    journal_path = tmp_path / "deletion_journal.json"
    mem = HostMemoryService(backend=backend, journal=DeletionJournal(journal_path))
    assert stat.S_IMODE(journal_path.stat().st_mode) == 0o600

    # Secret rejected before storage.
    with pytest.raises(PermissionDeniedError):
        mem.propose(
            tenant_id="t1",
            user_id="user-a",
            owner_agent_id="life-agent",
            text="key is sk-proj-SUPERSECRETVALUE1234567890",
            source="email",
            now=BASE_TIME,
        )

    # Pending suggestion stays strictly outside search.
    sug = mem.propose(
        tenant_id="t1",
        user_id="user-a",
        owner_agent_id="life-agent",
        text="I prefer morning study",
        source="user",
        shared_with_agents=frozenset({"dummy-specialist"}),
        now=BASE_TIME,
    )
    assert (
        mem.recall(tenant_id="t1", user_id="user-a", agent_id="life-agent", query="morning").records
        == ()
    )

    # Confirm saves exact wording with infer=False.
    rec = mem.confirm(
        tenant_id="t1",
        user_id="user-a",
        suggestion_id=sug.suggestion_id,
        owner_locked=True,
        now=BASE_TIME,
    )
    assert backend.infer_calls == 0

    # Owner and authorized shared agent can read; User B and unauthorized agent see zero.
    assert (
        len(
            mem.recall(
                tenant_id="t1", user_id="user-a", agent_id="life-agent", query="morning"
            ).records
        )
        == 1
    )
    assert (
        len(
            mem.recall(
                tenant_id="t1", user_id="user-a", agent_id="dummy-specialist", query="morning"
            ).records
        )
        == 1
    )
    assert (
        mem.recall(tenant_id="t1", user_id="user-b", agent_id="life-agent", query="morning").records
        == ()
    )
    assert (
        mem.recall(
            tenant_id="t1", user_id="user-a", agent_id="other-agent", query="morning"
        ).records
        == ()
    )

    # Owner-locked record rejects agent edits; user edit works; stale revision rejected.
    with pytest.raises(PermissionDeniedError):
        mem.revise(
            tenant_id="t1",
            user_id="user-a",
            record_id=rec.record_id,
            expected_revision=1,
            new_text="Agent override attempt",
            actor="agent",
            now=BASE_TIME,
        )
    revised = mem.revise(
        tenant_id="t1",
        user_id="user-a",
        record_id=rec.record_id,
        expected_revision=1,
        new_text="I prefer evening study",
        actor="user",
        now=BASE_TIME,
    )
    assert revised.revision == 2
    with pytest.raises(ApprovalConflictError):
        mem.revise(
            tenant_id="t1",
            user_id="user-a",
            record_id=rec.record_id,
            expected_revision=1,
            new_text="Stale write",
            actor="user",
            now=BASE_TIME,
        )

    # Revoking share immediately clears cache and denies former reader.
    mem.revoke_share(
        tenant_id="t1",
        user_id="user-a",
        record_id=rec.record_id,
        target_agent_id="dummy-specialist",
        now=BASE_TIME,
    )
    assert (
        mem.recall(
            tenant_id="t1", user_id="user-a", agent_id="dummy-specialist", query="evening"
        ).records
        == ()
    )


def test_forget_backup_restore_outage_and_quarantine(tmp_path: Path) -> None:
    """Deletion survives restore, journal stores no text, outages degrade, corrupt quarantines."""
    backend = FakeMemoryBackend()
    journal_path = tmp_path / "deletion_journal.json"
    mem = HostMemoryService(backend=backend, journal=DeletionJournal(journal_path))

    sug = mem.propose(
        tenant_id="t1",
        user_id="user-a",
        owner_agent_id="life-agent",
        text="Secret hobby: astronomy",
        source="user",
        now=BASE_TIME,
    )
    rec = mem.confirm(
        tenant_id="t1", user_id="user-a", suggestion_id=sug.suggestion_id, now=BASE_TIME
    )
    old_backup = backend.export_snapshot()

    # Forget removes immediately and journal contains only opaque ID (zero deleted text).
    mem.forget(tenant_id="t1", user_id="user-a", record_id=rec.record_id)
    assert "astronomy" not in journal_path.read_text(encoding="utf-8")
    assert json.loads(journal_path.read_text(encoding="utf-8"))["deleted_ids"] == [rec.record_id]
    assert (
        mem.recall(
            tenant_id="t1", user_id="user-a", agent_id="life-agent", query="astronomy"
        ).records
        == ()
    )

    # Restoring the older backup reapplies deletion markers before any read.
    purged = mem.restore_backup_and_reapply_deletions(old_backup)
    assert purged == 1
    assert (
        mem.recall(
            tenant_id="t1", user_id="user-a", agent_id="life-agent", query="astronomy"
        ).records
        == ()
    )

    # Missing/corrupt journal quarantines memory safely.
    journal_path.write_text("{corrupt", encoding="utf-8")
    quarantined = mem.recall(
        tenant_id="t1", user_id="user-a", agent_id="life-agent", query="anything"
    )
    assert quarantined.degraded is True
    assert quarantined.reason == "deletion_journal_unavailable"
    assert quarantined.records == ()

    # Backend outage degrades gracefully without crashing callers.
    journal_path.write_text(json.dumps({"version": 1, "deleted_ids": []}), encoding="utf-8")
    mem_2 = HostMemoryService(backend=backend, journal=DeletionJournal(journal_path))
    s2 = mem_2.propose(
        tenant_id="t1",
        user_id="user-a",
        owner_agent_id="life-agent",
        text="Morning walk",
        source="user",
        now=BASE_TIME,
    )
    mem_2.confirm(tenant_id="t1", user_id="user-a", suggestion_id=s2.suggestion_id, now=BASE_TIME)
    backend.available = False
    outage = mem_2.recall(tenant_id="t1", user_id="user-a", agent_id="life-agent", query="walk")
    assert outage.degraded is True
    assert outage.reason == "memory_backend_unavailable"
    assert outage.records == ()


def test_memory_persists_across_host_restart(tmp_path: Path) -> None:
    """Pending taint queue, confirmed records, shares, and deletions persist in host.db."""
    host_db = tmp_path / "host.db"
    upgrade_schema(host_db)
    journal_path = tmp_path / "deletion_journal.json"
    backend = FakeMemoryBackend()

    engine_1 = create_host_engine(host_db)
    try:
        mem_1 = HostMemoryService(
            backend=backend, journal=DeletionJournal(journal_path), engine=engine_1
        )
        pending = mem_1.propose(
            tenant_id="t1",
            user_id="user-a",
            owner_agent_id="life-agent",
            text="Maybe prefer evening walks",
            source="email",
            now=BASE_TIME,
        )
        to_keep = mem_1.propose(
            tenant_id="t1",
            user_id="user-a",
            owner_agent_id="life-agent",
            text="Study block starts at 9 AM",
            source="user",
            shared_with_agents=frozenset({"planner"}),
            now=BASE_TIME,
        )
        kept = mem_1.confirm(
            tenant_id="t1",
            user_id="user-a",
            suggestion_id=to_keep.suggestion_id,
            now=BASE_TIME,
        )
        to_forget = mem_1.propose(
            tenant_id="t1",
            user_id="user-a",
            owner_agent_id="life-agent",
            text="Temporary note to forget",
            source="user",
            now=BASE_TIME,
        )
        forgotten = mem_1.confirm(
            tenant_id="t1",
            user_id="user-a",
            suggestion_id=to_forget.suggestion_id,
            now=BASE_TIME,
        )
        mem_1.forget(tenant_id="t1", user_id="user-a", record_id=forgotten.record_id)
    finally:
        engine_1.dispose()

    # Reopen host.db with a brand-new HostMemoryService (simulated restart).
    engine_2 = create_host_engine(host_db)
    try:
        mem_2 = HostMemoryService(
            backend=FakeMemoryBackend(), journal=DeletionJournal(journal_path), engine=engine_2
        )
        # Confirmed record + share grant survive; forgotten record stays gone.
        assert [
            r.record_id
            for r in mem_2.recall(
                tenant_id="t1", user_id="user-a", agent_id="planner", query="Study"
            ).records
        ] == [kept.record_id]
        assert (
            mem_2.recall(
                tenant_id="t1", user_id="user-a", agent_id="life-agent", query="Temporary"
            ).records
            == ()
        )
        # Pending suggestion stayed hidden before restart, and can still be confirmed after.
        assert (
            mem_2.recall(
                tenant_id="t1", user_id="user-a", agent_id="life-agent", query="evening"
            ).records
            == ()
        )
        confirmed_after = mem_2.confirm(
            tenant_id="t1",
            user_id="user-a",
            suggestion_id=pending.suggestion_id,
            now=BASE_TIME,
        )
        assert (
            len(
                mem_2.recall(
                    tenant_id="t1", user_id="user-a", agent_id="life-agent", query="evening"
                ).records
            )
            == 1
        )
        assert confirmed_after.text == "Maybe prefer evening walks"
    finally:
        engine_2.dispose()
