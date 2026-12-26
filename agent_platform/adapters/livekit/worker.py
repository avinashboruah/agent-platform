"""Optional LiveKit Agents 1.9.x worker powered by Gemini Live native speech-to-speech.

Run alongside `serve`:
  uv run --locked python -m agent_platform.adapters.livekit.worker dev

All task writes go through the existing host runtime (`run_life_agent_request`) with
`mode="execute"`, so spoken requests STILL require explicit user approval before saving.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from uuid import uuid4

from agent_platform.host.config import load_dotenv_file
from agent_platform.host.runtime import run_life_agent_request
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request

DEFAULT_GEMINI_LIVE_MODEL = "gemini-3.1-flash-live-preview"
DEFAULT_DATA_DIR = Path(".local/data")

_VOICE_INSTRUCTIONS = (
    "You are Life Agent, a calm, concise personal planning assistant on a live voice call. "
    "Keep spoken replies short (1-2 sentences). "
    "When the user wants to save a task, call propose_task with a clear task title. "
    "Never claim a task is saved — explain that it is waiting for their approval in the app."
)


def _stage_spoken_task(title: str, *, room_name: str, data_dir: Path) -> str:
    """Delegate a spoken task request safely to the host approval flow."""
    cleaned = title.strip()
    if not cleaned:
        return "I need a clear task title before staging it."
    host_db = data_dir / "host.db"
    cp_db = data_dir / "checkpoints.db"
    upgrade_schema(host_db)
    engine = create_host_engine(host_db)
    try:
        ctx = HostContext(
            tenant_id="local",
            user_id="local-user",
            actor_id="local-user",
            agent_id="life-agent",
            account_id="local",
            session_id=f"voice-{room_name}",
            source="livekit",
            privacy_policy="cloud_allowed",
        )
        req = bind_host_request(
            ClientInput(
                text=cleaned,
                request_key=f"voice-{room_name}-{uuid4().hex[:8]}",
                timezone="Asia/Kolkata",
                mode="execute",
            ),
            ctx,
        )
        outcome = run_life_agent_request(
            engine=engine,
            checkpoints_path=cp_db,
            request=req,
        )
        if outcome.result.status == "awaiting_approval":
            return f"I staged '{cleaned}' for your approval in the app."
        return outcome.result.reply
    finally:
        engine.dispose()


async def entrypoint(ctx: Any) -> None:
    """Top-level LiveKit job entrypoint (must be picklable for forkserver multiprocessing)."""
    load_dotenv_file(Path(".env"))
    from livekit.agents import Agent, AgentSession, function_tool
    from livekit.plugins.google.realtime import RealtimeModel

    live_model_name = os.environ.get("GEMINI_LIVE_MODEL", "").strip() or DEFAULT_GEMINI_LIVE_MODEL
    data_dir = Path(os.environ.get("AGENT_PLATFORM_DATA_DIR", "").strip() or DEFAULT_DATA_DIR)

    await ctx.connect()
    room_name = ctx.room.name or "voice-room"

    @function_tool()
    async def propose_task(title: str) -> str:
        """Stage one task for explicit user approval in the Life Agent app."""
        return _stage_spoken_task(title, room_name=room_name, data_dir=data_dir)

    model = RealtimeModel(
        model=live_model_name,
        voice="Puck",
        instructions=_VOICE_INSTRUCTIONS,
    )
    session = AgentSession(
        llm=model,
        tools=[propose_task],
        allow_interruptions=True,
    )
    await session.start(
        room=ctx.room,
        agent=Agent(instructions=_VOICE_INSTRUCTIONS),
    )
    await session.generate_reply(
        instructions="Greet the user briefly in one short sentence and ask how you can help."
    )


def main() -> None:
    """Launch the LiveKit Agents worker using Gemini Live realtime audio."""
    load_dotenv_file(Path(".env"))
    from livekit.agents import WorkerOptions, cli

    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))


if __name__ == "__main__":
    main()
