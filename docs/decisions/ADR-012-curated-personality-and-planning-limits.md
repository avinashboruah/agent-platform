# ADR-012 — Curated personality and bounded planning

| Field | Value |
| --- | --- |
| Status | Accepted for this limited implementation |
| Date | 2026-12-31 |
| Related work | [Vision](../01-foundation/vision.md), [OpenBot audit](../08-engineering/openbot-audit-report.md), [ADR-010](ADR-010-bounded-calendar-context.md) |
| Supersedes | None; [ADR-011](ADR-011-continuous-chat-and-proactive-assistance.md) remains deferred |

## Context

The owner approved the next improvements after reviewing OpenBot: connect curated
personality settings to reasoning, keep prompt responsibilities clear, strengthen
follow-up checks and bound planning. The existing Personality page offered choices,
but the store was temporary and the main model did not receive the choice.

OpenBot is a reference for ideas, not a replacement backend. Its checkout at
`7fadaed3dc12d61be3f395b118f0735eab1390ca` does not contain the core backend or
Intelligence internals. This implementation adds no OpenBot service or framework.

## Options and evidence

| Approach | Effect |
| --- | --- |
| Repeated reply templates or phrase bans | Can hide failures without improving understanding; rejected |
| User-written system prompts | Outside the agreed curated-personality scope; rejected |
| Small sections, curated settings and behavioral review cases | Keeps facts, style and authority separate; selected |
| Background threads to terminate blocked SDK calls | Cannot safely guarantee cancellation; excluded from this change |

## Decision

Store each selection in `host.db`, scoped by tenant, user and agent. Offer the
existing Calm Planner and Direct Supervisor choices and their allowed tones.
Both preset and tone remain selected until changed. Default to Calm Planner.
No previous RAM-only selection can be recovered after a process restart.

Resolve style on each new planning request. Pass a small curated guidance section
to the shared chat-model adapter in both initial and final calendar phases.
Do not cache a user's prompt in the shared client. Standalone LifeAgent accepts
optional guidance and remains usable without a database. Normal host/CLI runs
use the persistent store. Existing LiveKit conversational speech instructions
are separate and are not redesigned by this change.

Organize instructions into core facts, conversation, action authority, style and
calendar capability. Bound system instructions to 4,096 characters and personality
guidance to 512. These are character limits, not token estimates. Keep the actual
final output schema free of the calendar-read field. No exact answer template,
phrase blacklist or automatic response rewrite is added.

Apply a cooperative planning budget in the host: 60 seconds by default, shortened
by an earlier host request deadline. Check between steps and before returning a
plan to the write workflow. Per request, permit at most one memory recall, two
routing invocations, two planning invocations and one model-requested calendar
read. Routing has two slots because a failed decision call can fall back to the
existing enabled-skill selector. These limits do not introduce extra calls.

Time host memory recall separately without logging its text or query. Keep those
entries separate from model-token totals. A successful recall method can still
return an empty or degraded result; this metric does not prove backend health.

## Consequences

Migration `0013_personality_settings` adds the selection table. Normal server
startup applies it with the existing pre-upgrade backup. No dependency, tool grant,
background process, history retention change or memory auto-promotion is added.
To roll back, restore the pre-upgrade database together with compatible code;
downgrading drops saved selections. Tasks and permissions have separate owners.

The main model receives a short extra style section; there are no extra LLM calls
for personality. Existing token metrics measure actual exposed usage; character
counts are only proxies. Supplemental context keeps its existing independent cap.

The time budget cannot interrupt a blocked SDK/database call. It prevents a late
result from starting further planning or reaching write registration when the
boundary check detects expiry. It is not an end-to-end response SLA, a hard money
cap, a bound on hidden provider attempts or a timeout for all execution. Provider
20-second timeouts and existing retry configuration remain unchanged. Already
started execution remains governed by the executor and its receipts.

## Review

Authorization: the owner requested the recommended next steps and development
skills on December 31. Regression checks cover restart, owner isolation, denied
writes, both model phases, prompt bounds, expiry and legacy model compatibility.
Twelve offline review cases include follow-ups with firm and gentle styles.
Offline checks do not establish natural reply quality; review live conversations
before claiming that improvement. Revisit the limits using measured timings.

Verification on December 31: 73 selected regression tests passed, including the
new settings/budget cases and existing workflow, replay, memory, storage, metrics,
calendar-schema, permission and CLI checks. Ruff lint, Python formatting, Pyright,
offline locked uv checks and Git whitespace checks passed. The repository-wide
format check still flags a pre-existing Python example in
`docs/02-architecture/threebot-patterns.md`; it was left unchanged. No browser or
live provider test was run for this change. The synthetic review packet is saved
locally at `.local/evaluations/openbot-followup-baseline.json`.

Single ongoing chat, proactive reviews, rolling summaries and broader forgetting
remain separate decisions. This change does not accept the entire OpenBot report
or claim that its private backend behavior is available for reuse.
