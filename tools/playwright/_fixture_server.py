"""Isolated temporary fixture server for Playwright browser verification.

Never touches `.local/data/host.db`, paid model APIs, or real notification providers.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import uvicorn

from agent_platform.adapters.models.gemini_decision import DecisionOutcome
from agent_platform.adapters.models.scripted import ModelPlan
import agent_platform.host.api.app as app_mod
from agent_platform.host.api.app import create_app
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.permissions.policy import set_permission
from agent_platform.host.profile.models import GoalAnswer, ProfileAnswers, ProfileWrite
from agent_platform.host.profile.store import ProfileStore
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.shared.contracts import HostRequest, ProposedAction

TOKEN = "tok_playwright_fixture"
USER_ID = "pw-user"


def _setup_fixture(tmp_dir: Path, port: int) -> tuple[Any, Any, list[dict[str, Any]]]:
    db_path = tmp_dir / "host.db"
    cp_path = tmp_dir / "checkpoints.db"
    upgrade_schema(db_path)
    engine = create_host_engine(db_path)
    now = datetime(2026, 12, 29, 10, 0, tzinfo=UTC)

    with engine.begin() as conn:
        set_permission(
            conn,
            tenant_id="local",
            user_id=USER_ID,
            agent_id="life-agent",
            account_id="local",
            tool_name="tasks.create",
            effect="allow_auto",
            now=now,
        )

    profile_store = ProfileStore(engine)
    profile_store.write(
        tenant_id="local",
        user_id=USER_ID,
        account_id="local",
        change=ProfileWrite(
            expected_revision=0,
            action="confirm",
            answers=ProfileAnswers(
                timezone="Asia/Kolkata",
                goals=[GoalAnswer(title="Finish my resume this week", main=True)],
            ),
        ),
        now=now,
    )

    observations: list[dict[str, Any]] = []
    obs_lock = threading.Lock()

    class FixtureModel:
        def plan(
            self,
            request: HostRequest,
            *,
            memory_notes: tuple[str, ...],
            profile_context: str | None = None,
            current_records: str | None = None,
            history_context: str | None = None,
            skill_guidance: str | None = None,
        ) -> ModelPlan:
            del memory_notes, skill_guidance
            lower = request.text.casefold()
            with obs_lock:
                observations.append(
                    {
                        "text": request.text,
                        "has_profile": bool(profile_context),
                        "current_records": current_records,
                        "history_context": history_context,
                    }
                )
            if "slow reply" in lower:
                time.sleep(2.5)
                return ModelPlan(
                    reply="Delayed reply from the first chat.",
                    proposal=None,
                )
            if "45 minutes" in lower:
                return ModelPlan(
                    reply=(
                        "With 45 minutes and your goal to finish your resume, "
                        "start by tightening your resume bullet points. "
                        "Calendar isn't connected, so double-check your schedule first."
                    ),
                    proposal=ProposedAction.from_args(
                        operation_id="op_suggest_cv",
                        revision=1,
                        tool_name="tasks.create",
                        provider="local",
                        account_id=request.account_id,
                        sources=("user",),
                        args={
                            "title": "Review resume bullet points",
                            "timezone": request.timezone,
                        },
                    ),
                )
            if "resume" in lower:
                has_prior = bool(history_context and "resume" in history_context.casefold())
                reply = (
                    "Continuing our resume plan: paste the job description or pick one role "
                    "so we can tailor your bullet points."
                    if has_prior
                    else "I don't see an earlier resume note in this chat yet."
                )
                return ModelPlan(reply=reply, proposal=None)
            if "january 5, 2027" in lower:
                date_seen = (
                    "2027-01-05" if (current_records and "2027-01-05" in current_records) else "missing"
                )
                return ModelPlan(
                    reply=(
                        f"For January 5, 2027 (lookup date={date_seen}): calendar isn't connected "
                        "here, so I can't confirm free slots yet. What must fit that day?"
                    ),
                    proposal=None,
                )
            return ModelPlan(reply="Acknowledged (fixture).", proposal=None)

    principal = AuthenticatedPrincipal(
        tenant_id="local",
        user_id=USER_ID,
        actor_id=USER_ID,
        account_id="local",
        session_id="sess_pw",
        is_admin=True,
    )
    class FakeDecisionRouter:
        configured = True

        def decide(
            self,
            *,
            text: str,
            enabled_skills: Any,
            privacy_policy: str,
            history_context: str | None = None,
        ) -> DecisionOutcome:
            del text, enabled_skills, privacy_policy, history_context
            return DecisionOutcome(
                action_intent="none",
                action_confidence=0.95,
                skill_id=None,
                model_name="fixture-decision",
            )

    app_mod.GeminiDecisionRouter = FakeDecisionRouter  # type: ignore[misc,assignment]
    sessions = SessionStore(access_tokens={TOKEN: principal})
    app = create_app(
        engine=engine,
        checkpoints_path=cp_path,
        sessions=sessions,
        allowed_origins=frozenset({f"http://127.0.0.1:{port}", f"http://localhost:{port}"}),
        clock=lambda: now,
        model=FixtureModel(),
        privacy_policy="cloud_allowed",
        model_name="fixture-deterministic",
    )

    @app.get("/__fixture/observations")
    async def fixture_observations() -> dict[str, Any]:
        with obs_lock:
            return {"observations": list(observations)}

    return app, engine, observations


def main() -> None:
    port = int(os.environ.get("FIXTURE_PORT", "18765"))
    with tempfile.TemporaryDirectory(prefix="agent_pw_") as raw_tmp:
        app, engine, _ = _setup_fixture(Path(raw_tmp), port)
        print(json.dumps({"ready": True, "url": f"http://127.0.0.1:{port}"}), flush=True)
        try:
            uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
        finally:
            engine.dispose()


if __name__ == "__main__":
    sys.exit(main() or 0)
