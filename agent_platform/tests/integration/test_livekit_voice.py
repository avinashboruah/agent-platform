"""Integration tests for Step 5 LiveKit voice boundary, consent, interrupts, and text resume."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agent_platform.adapters.livekit.session import (
    TranscriptChunk,
    VoiceConsent,
    VoiceSessionConfig,
    VoiceSessionController,
    parse_unambiguous_spoken_decision,
    validate_client_data_channel_event,
)
from agent_platform.host.errors import PermissionDeniedError
from agent_platform.host.permissions.policy import seed_local_task_policy, set_permission
from agent_platform.host.runtime import resume_life_agent_approval, run_life_agent_request
from agent_platform.host.scheduler.reminders import create_reminder, list_reminders
from agent_platform.host.security.masking import StreamingSecretMasker
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.host.tools.tasks import list_tasks
from agent_platform.shared.contracts import HostContext

BASE_TIME = datetime(2026, 12, 26, 17, 0, tzinfo=UTC)


def _voice_context() -> HostContext:
    return HostContext(
        tenant_id="local",
        user_id="user-a",
        actor_id="user-a",
        agent_id="life-agent",
        account_id="local",
        session_id="voice-1",
        source="livekit",
        privacy_policy="local_only",
    )


def test_consent_defaults_and_local_only_cloud_block() -> None:
    """Reject missing media consent, keep recording off by default, block local_only cloud."""
    consent_default = VoiceConsent(media_consent=True)
    assert consent_default.raw_recording is False
    assert consent_default.store_transcript is False

    with pytest.raises(PermissionDeniedError, match="consent"):
        VoiceSessionController(
            config=VoiceSessionConfig(room_id="room-1"),
            consent=VoiceConsent(media_consent=False),
            context=_voice_context(),
        )

    with pytest.raises(PermissionDeniedError, match="direct-to-cloud"):
        VoiceSessionController(
            config=VoiceSessionConfig(
                room_id="room-1",
                privacy_policy="local_only",
                direct_cloud_realtime=True,
            ),
            consent=VoiceConsent(media_consent=True),
            context=_voice_context(),
        )


def test_data_channel_hangup_only_and_unambiguous_spoken_approvals() -> None:
    """Only `session.close` allowed on client channel; spoken approvals must be explicit."""
    assert validate_client_data_channel_event({"type": "session.close"}) == "session.close"

    for bad in (
        {"type": "session.update"},
        {"type": "tool.call"},
        {"type": "approval.grant"},
        {"type": "session.close", "extra": "forged"},
    ):
        with pytest.raises(PermissionDeniedError):
            validate_client_data_channel_event(bad)

    assert parse_unambiguous_spoken_decision("yes") == "yes"
    assert parse_unambiguous_spoken_decision("No thanks.") == "no"
    for ambiguous in ("sure maybe later", "uh huh", "ok sounds fine", "I think yes"):
        assert parse_unambiguous_spoken_decision(ambiguous) is None


def test_streaming_secret_masker_catches_split_chunks() -> None:
    """Secrets split across streamed transcript chunks never emit plaintext."""
    secret = "sk-proj-SUPERSECRETVALUE9876543210"
    masker = StreamingSecretMasker(secrets=[secret])
    parts = [
        "Your token is sk-proj-SUPER",
        "SECRETVALUE9876543210 — keep it safe.",
    ]
    out = "".join(masker.push(p) for p in parts) + masker.flush()
    assert "SUPERSECRETVALUE" not in out
    assert "[REDACTED]" in out


def test_interrupt_disconnect_and_resume_by_text_preserves_state(tmp_path: Path) -> None:
    """Speech interrupt, disconnect mid-approval, and text resume produce 1 task + reminder."""
    host_db = tmp_path / "host.db"
    cp_db = tmp_path / "checkpoints.db"
    upgrade_schema(host_db)
    engine = create_host_engine(host_db)
    try:
        with engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="user-a",
                tasks_create_effect="needs_approval",
                now=BASE_TIME,
            )
            set_permission(
                conn,
                tenant_id="local",
                user_id="user-a",
                agent_id="life-agent",
                account_id="local",
                tool_name="notifications.send",
                effect="allow_auto",
                now=BASE_TIME,
            )

        rem = create_reminder(
            engine,
            tenant_id="local",
            user_id="user-a",
            account_id="local",
            title="Workout",
            message="6 PM workout",
            timezone="Asia/Kolkata",
            scheduled_for=BASE_TIME + timedelta(minutes=50),
            now=BASE_TIME,
        )

        voice = VoiceSessionController(
            config=VoiceSessionConfig(room_id="r1", privacy_policy="local_only"),
            consent=VoiceConsent(media_consent=True),
            context=_voice_context(),
        )
        # Partial transcript never creates a request or operation.
        assert (
            voice.delegate_transcript_to_host(
                TranscriptChunk(turn_id="t1", text="Start the job", is_final=False)
            )
            is None
        )

        # Finalized turn creates one host request paused for approval.
        req = voice.delegate_transcript_to_host(
            TranscriptChunk(turn_id="t1", text="Start the job application", is_final=True),
            request_id="req_voice_1",
        )
        assert req is not None
        paused = run_life_agent_request(
            engine=engine,
            checkpoints_path=cp_db,
            request=req,
            clock=lambda: BASE_TIME,
        )
        assert paused.result.status == "awaiting_approval"
        assert paused.approval_id is not None

        # Interrupt speech only stops playback — reminder and approval stay intact.
        voice.audio_playing = True
        voice.interrupt_speech()
        assert voice.audio_playing is False
        assert voice.connected is True

        # Client sends hang-up -> disconnects media, preserves task approval & reminder.
        assert voice.receive_client_event({"type": "session.close"}) == "session.close"
        assert voice.connected is False
        assert voice.capturing_audio is False
        assert list_reminders(engine, tenant_id="local", user_id="user-a")[0].state == "active"

        # Resume by text using the original approval/operation ID -> 1 task saved.
        resumed = resume_life_agent_approval(
            engine=engine,
            checkpoints_path=cp_db,
            tenant_id="local",
            user_id="user-a",
            actor_id="user-a",
            agent_id="life-agent",
            approval_id=paused.approval_id,
            expected_revision=1,
            decision="approve",
            clock=lambda: BASE_TIME + timedelta(minutes=1),
        )
        assert resumed.result.status == "completed"
        assert len(list_tasks(engine, tenant_id="local", user_id="user-a")) == 1

        # Replaying same voice turn ID after resume produces zero duplicate tasks.
        replay = run_life_agent_request(
            engine=engine,
            checkpoints_path=cp_db,
            request=req,
            clock=lambda: BASE_TIME + timedelta(minutes=2),
        )
        assert replay.replayed is True
        assert len(list_tasks(engine, tenant_id="local", user_id="user-a")) == 1

        # Reminder cancellation is still a separate explicit action.
        assert list_reminders(engine, tenant_id="local", user_id="user-a")[0].reminder_id == (
            rem.reminder_id
        )
        assert list_reminders(engine, tenant_id="local", user_id="user-a")[0].state == "active"
    finally:
        engine.dispose()


def test_voice_worker_deterministic_key_and_verified_reply(tmp_path: Path) -> None:
    """Repeated voice tool calls reuse one key and report verified vs approval honestly."""
    from agent_platform.adapters.livekit.worker import (
        _stage_spoken_task,
        _voice_task_request_key,
    )

    k1 = _voice_task_request_key("room-alpha", "Buy milk")
    k2 = _voice_task_request_key("room-alpha", "  Buy   milk ")
    k3 = _voice_task_request_key("room-alpha", "Buy eggs")
    k4 = _voice_task_request_key("room-beta", "Buy milk")
    assert k1 == k2
    assert k1 != k3
    assert k1 != k4

    # Default allow_auto saves once and reports verified completion.
    auto_dir = tmp_path / "auto"
    auto_db = auto_dir / "host.db"
    upgrade_schema(auto_db)
    auto_engine = create_host_engine(auto_db)
    try:
        with auto_engine.begin() as conn:
            seed_local_task_policy(conn, tenant_id="local", user_id="local-user", now=BASE_TIME)
    finally:
        auto_engine.dispose()

    first = _stage_spoken_task("Buy milk", room_name="room-alpha", data_dir=auto_dir)
    second = _stage_spoken_task("  Buy   milk ", room_name="room-alpha", data_dir=auto_dir)
    assert first == "I saved 'Buy milk' to your tasks."
    assert second == "'Buy milk' is already saved in your tasks."
    check_auto = create_host_engine(auto_db)
    try:
        assert len(list_tasks(check_auto, tenant_id="local", user_id="local-user")) == 1
    finally:
        check_auto.dispose()

    # Approval-required policy stages without claiming saved.
    app_dir = tmp_path / "approval"
    app_db = app_dir / "host.db"
    upgrade_schema(app_db)
    app_engine = create_host_engine(app_db)
    try:
        with app_engine.begin() as conn:
            seed_local_task_policy(
                conn,
                tenant_id="local",
                user_id="local-user",
                tasks_create_effect="needs_approval",
                now=BASE_TIME,
            )
    finally:
        app_engine.dispose()

    staged = _stage_spoken_task("Buy milk", room_name="room-alpha", data_dir=app_dir)
    assert staged == "I staged 'Buy milk' for your approval in the app."
    check_app = create_host_engine(app_db)
    try:
        assert list_tasks(check_app, tenant_id="local", user_id="local-user") == []
    finally:
        check_app.dispose()
