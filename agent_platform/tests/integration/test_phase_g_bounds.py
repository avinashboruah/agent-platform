"""Phase G acceptance tests: session digests/expiry, login throttling, byte caps, and EventLog."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import (
    AuthenticatedPrincipal,
    LoginRateLimiter,
    SessionStore,
)
from agent_platform.host.api.events import EventLog
from agent_platform.host.storage.db import create_host_engine, upgrade_schema

BASE_TIME = datetime(2026, 12, 29, 10, 0, tzinfo=UTC)
LOGIN_TOKEN = "tok_phase_g_valid"


def _principal(uid: str = "user-a") -> AuthenticatedPrincipal:
    return AuthenticatedPrincipal(
        tenant_id="local",
        user_id=uid,
        actor_id=uid,
        account_id="local",
        session_id=f"sess_{uid}",
    )


def test_session_store_digest_keys_idle_absolute_expiry_and_cap() -> None:
    now_box = {"now": BASE_TIME}
    store = SessionStore(
        access_tokens={LOGIN_TOKEN: _principal()},
        clock=lambda: now_box["now"],
        idle_ttl=timedelta(minutes=30),
        absolute_ttl=timedelta(hours=2),
        max_sessions=2,
    )
    tok = store.create_session(_principal())
    # Raw issued token is never stored as a key.
    assert tok not in store._sessions  # noqa: SLF001

    # Active use before idle TTL keeps session alive.
    now_box["now"] = BASE_TIME + timedelta(minutes=20)
    assert store.resolve_session(tok) is not None

    # Idle expiry invalidates session.
    now_box["now"] = BASE_TIME + timedelta(minutes=55)
    assert store.resolve_session(tok) is None

    # Absolute expiry invalidates session even with continuous activity.
    tok2 = store.create_session(_principal())
    for step in (20, 40, 60, 80, 100, 115):
        now_box["now"] = BASE_TIME + timedelta(minutes=55 + step)
        assert store.resolve_session(tok2) is not None
    now_box["now"] = BASE_TIME + timedelta(minutes=55 + 125)
    assert store.resolve_session(tok2) is None

    # Capacity cap evicts oldest session.
    a = store.create_session(_principal("u1"))
    b = store.create_session(_principal("u2"))
    c = store.create_session(_principal("u3"))
    assert store.resolve_session(a) is None
    assert store.resolve_session(b) is not None
    assert store.resolve_session(c) is not None


def test_login_rate_limiter_ignores_spoofed_forwarded_for_and_bounds_body(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "host.db"
    cp_path = tmp_path / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    now_box = {"now": BASE_TIME}
    try:
        sessions = SessionStore(
            access_tokens={LOGIN_TOKEN: _principal()},
            clock=lambda: now_box["now"],
        )
        limiter = LoginRateLimiter(
            clock=lambda: now_box["now"],
            max_attempts=2,
            window=timedelta(minutes=5),
        )
        app = create_app(
            engine=engine,
            checkpoints_path=cp_path,
            sessions=sessions,
            clock=lambda: now_box["now"],
            login_limiter=limiter,
            trusted_proxies=frozenset(),
        )

        async def _scenario() -> None:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://testserver"
            ) as ac:
                # Two failed attempts with spoofed X-Forwarded-For headers still share peer key.
                r1 = await ac.post(
                    "/api/auth/login",
                    json={"token": "wrong-1"},
                    headers={"X-Forwarded-For": "203.0.113.1"},
                )
                r2 = await ac.post(
                    "/api/auth/login",
                    json={"token": "wrong-2"},
                    headers={"X-Forwarded-For": "203.0.113.2"},
                )
                assert r1.status_code == 401
                assert r2.status_code == 401

                # Third attempt blocked with 429 despite rotating spoofed header.
                r3 = await ac.post(
                    "/api/auth/login",
                    json={"token": LOGIN_TOKEN},
                    headers={"X-Forwarded-For": "203.0.113.3"},
                )
                assert r3.status_code == 429

                # After window passes, valid login succeeds.
                now_box["now"] = BASE_TIME + timedelta(minutes=6)
                ok = await ac.post("/api/auth/login", json={"token": LOGIN_TOKEN})
                assert ok.status_code == 200

                # Oversized chunked/raw JSON payload returns 413 before JSON parsing.
                huge_body = b'{"text":"' + (b"x" * (70 * 1024)) + b'"}'
                too_big = await ac.post(
                    "/api/requests",
                    content=huge_body,
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {LOGIN_TOKEN}",
                    },
                )
                assert too_big.status_code == 413
                assert too_big.json()["code"] == "payload_too_large"

        asyncio.run(_scenario())
    finally:
        engine.dispose()


def test_event_log_bounds_streams_events_and_age_without_losing_monotonic_seq() -> None:
    now_box = {"now": BASE_TIME}
    log = EventLog(
        clock=lambda: now_box["now"],
        max_streams=2,
        max_events_per_stream=2,
        max_age=timedelta(minutes=10),
    )
    e0 = log.append(
        tenant_id="local", user_id="u", request_id="r1", event_type="activity", payload={"n": 0}
    )
    e1 = log.append(
        tenant_id="local", user_id="u", request_id="r1", event_type="activity", payload={"n": 1}
    )
    e2 = log.append(
        tenant_id="local", user_id="u", request_id="r1", event_type="done", payload={"n": 2}
    )
    assert (e0.sequence, e1.sequence, e2.sequence) == (0, 1, 2)
    replayed = log.replay_since(tenant_id="local", user_id="u", request_id="r1", after_seq=-1)
    assert replayed is not None
    assert [e.sequence for e in replayed] == [1, 2]

    # Adding 2 more streams evicts oldest r1.
    log.append(tenant_id="local", user_id="u", request_id="r2", event_type="done", payload={})
    log.append(tenant_id="local", user_id="u", request_id="r3", event_type="done", payload={})
    assert log.replay_since(tenant_id="local", user_id="u", request_id="r1") is None

    # Age expiry evicts r2 and r3 cleanly.
    now_box["now"] = BASE_TIME + timedelta(minutes=11)
    assert log.replay_since(tenant_id="local", user_id="u", request_id="r2") is None
    assert log.replay_since(tenant_id="local", user_id="u", request_id="r3") is None
