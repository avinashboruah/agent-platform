# 07 — Comparison: GPT Dots vs OpenDots vs Agent Platform

Back to [index](README.md).

There are two separate open-source GitHub projects named **OpenDots** — don't confuse them! Both were inspired by the "always-on Dots" idea, and both sit alongside our existing `reference/OpenBot` and `reference/OpenMausBot` references.

## Side-by-side comparison

| Dimension | OpenAI **GPT Dots** *(closed)* | **CopilotKit/OpenDots** *(open template)* | **Shashankss1205/OpenDots** *(local runtime)* | **Our Agent Platform** *(this repo)* |
| --- | --- | --- | --- | --- |
| **Core focus** | Consumer + enterprise always-on AI coworker with cloud VM | Self-hostable multi-channel AI coworkers template | Local developer runtime around goals & CLI agents | Personal life-planning assistant with strict safety & receipts |
| **Open source?** | No (closed service) | MIT template (server/Intelligence parts external) | Open source on GitHub | Our repo (Python / FastAPI / LangGraph / React) |
| **Compute per user** | Dedicated cloud Linux VM + Chrome + Codex Cloud | Persistent cloud containers via OpenBot + CopilotKit Intelligence | Local machine + Bubblewrap sandbox | Single lightweight Python host + SQLite + local Qdrant |
| **Models** | Closed GPT-6 family (`Astra`, `Terra`, `Sol`) | External / configurable (via AG-UI / TanStack AI) | CLI agents (Claude Code/Codex), cloud, or local Ollama | Configurable BYOK (Gemini, OpenAI, Anthropic, Ollama, offline scripted) |
| **Memory** | Shared ChatGPT Memory + opaque private background notes | CopilotKit Intelligence (external/licensed) | Local goal/event state | Explicit confirmed profile + consent-gated Mem0 + 10-day single chat |
| **Proactivity** | Read-only proactive research across connected apps | Multi-channel coworking & schedules | Scheduled "heartbeats" + local/GitHub event listeners | Deferred ([ADR-011](../../decisions/ADR-011-continuous-chat-and-proactive-assistance.md)); scheduled reminders work today |
| **Channels** | Web, Desktop, Mobile, Voice, Apple Watch, Slack, Teams, Email/`@dotmail`, iMessage/RCS beta | Text, voice calls, Slack | Local CLI / runtime events | Web (desktop + mobile), voice messages/playback, owner-only LiveKit voice, Apprise/bell inbox |
| **Permission model** | Custom Rules (soft) + Auto-review (LLM) + app permissions | OpenBot/server policies (see [OpenBot audit](../../08-engineering/openbot-audit-report.md)) | Bubblewrap sandbox + user config | **Deterministic Python host policy** (`allow_auto` / `needs_approval` / `deny`) + provenance downgrade + verified receipts |
| **Cost to run** | $20–$500/mo subscription | Heavy (Docker, Postgres, S3, licensed Intelligence) | Free / your model API costs | Very low (1 process, SQLite, BYOK keys) |

## What we SHOULD borrow from GPT Dots (ideas only)

1. **One named ongoing assistant** — Already done! ([ADR-011](../../decisions/ADR-011-continuous-chat-and-proactive-assistance.md) single-chat update.)
2. **Read-only background research rule** — When we add proactive daily check-ins later, background runs should **only read and suggest**, never modify tasks/reminders or send messages automatically.
3. **Clear "Needs Attention / Activity" hub** — We already have the bell icon + Activity receipts; keep surfacing *paused approvals*, *due reminders*, and *permission fixes* in one calm spot.
4. **Never store passwords/screenshots in model context** — Matches our keyring + OAuth separation rule.
5. **Honest deletion boundaries** — Deleting a chat/dot clears its context without pretending to erase separate files, tasks, receipts, or external copies (already matches our [ADR-009](../../decisions/ADR-009-conversation-persistence-and-retention.md)).
6. **Take-over UX for complex actions** — For OAuth/sign-in or ambiguous steps, ask the user clearly or hand them the exact toggle (like *"enable Calendar agent reads in Tools"*) instead of retrying blindly.

## What we should SKIP (for our current stage)

- **Dedicated cloud VM + Chrome browser per user** — huge cost, security surface, and maintenance burden for a personal planning app.
- **`@dotmail`, Slack, Teams, Apple Watch, iMessage/RCS** — nail core web + daily planning + Google reads first.
- **Prompt-only "Custom Rules" replacing host code** — our deterministic permission + receipt layer is a major safety strength.
- **Opaque "memory black-box"** — keep explicit, inspectable, editable profile + consented Mem0 records.
- **Adopting CopilotKit/OpenDots stack** — pulls in heavy multi-service infrastructure and licensed CopilotKit Intelligence (see [OpenBot audit](../../08-engineering/openbot-audit-report.md)).

## Recommended next step (smallest experiment, not a rewrite)

Before building any Dots-style proactivity, fix the high-value issues confirmed in our own audit first:
1. Fix Calendar double-read / `"unavailable"` overwrite bug.
2. Make `mcp_catalog` compact + on-demand `describe` (don't repeat 5.5K chars every turn).
3. Persist sanitized metrics & tool failure categories.
4. **Then** design one small, read-only, opt-in **Morning Brief** (once per day, zero automatic writes, clear pause button, quiet hours) using our existing APScheduler + bell icon!
