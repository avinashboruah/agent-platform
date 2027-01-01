# ADR-010 — Bounded model-directed calendar context

| Field | Value |
| --- | --- |
| Status | Proposed; reversible implementation trial authorized as the next context-selection fix |
| Date | 2026-12-30 |
| Related work | [ADR-008](ADR-008-personal-context-and-daily-guidance.md), [reply evaluation](../../agent_platform/evaluation/README.md) |
| Supersedes | Keyword-based calendar selection in the initial context assembler |

## Context

The synthetic baseline found three missing-context cases. “Help me decide what
to work on” skipped calendar reads while “What should I do now?” read the calendar.
The host classified intent from words in the latest message, losing paraphrases
and references to dates in earlier turns. This could not be fixed reliably by
adding more phrases. The owner authorized the next context-selection fix after
reviewing the baseline. This record proposes the concrete implementation for
evaluation; live reasoning quality has not been accepted as proven.

## Options and evidence

| Option | Benefit | Cost or limitation |
| --- | --- | --- |
| Grow keyword/date parsing | Cheap for covered examples | Repeats the measured paraphrase and conversation-reference failure |
| Read today on every message | Consistent baseline | Unnecessary disclosure/latency and wrong day for future-date conversations |
| Add a calendar question to the cloud decision router | Reuses an existing routing call | Does not cover standalone/local models; day selection still needs another mechanism |
| Let the main model request one day, host validates and reads | Uses the same thread and provider-independent adapter; optional host boundary | One additional planning call when a read is requested; semantic selection still needs live evaluation |

## Proposed decision and trial implementation

- Keep local tasks and reminders in the existing bounded initial context.
  Include calendar status `not_requested`; missing data must not imply free time.
- Add optional `calendar_read_date` to the structured draft. The shared adapter
  receives an optional reader callback through LifeAgent. It may request one
  `YYYY-MM-DD` date using the latest request, bounded history and local clock.
  Guidance interprets an upcoming month/day without a year as its next occurrence;
  uncertain references require clarification rather than a fabricated day.
- The host validates an actual ISO day and keeps the original request identity,
  account and timezone. Existing privacy, connection and connector checks apply.
  No fetch happens for local-only requests or invalid dates. Read errors become
  explicit unavailable/timeout states, not free time.
- After a read, bound context again and call the same model once more. Discard
  the intermediate reply, tasks and reminders. Only the final draft can become
  proposals through the existing LangGraph workflow and host executor.
  The provider's final-answer schema excludes `calendar_read_date`. A host without
  a reader uses that same restricted schema from the start. Separate cached
  structured clients keep the phase-specific schemas and raw-usage handling apart;
  a prompt instruction alone is insufficient to remove a read capability.
- No second read, read retry or third planning call. Repeated requests fail with
  a sanitized provider error and no write. Standalone without a callback cannot
  read; older/scripted models keep their existing interface and behaviour.
- Record each planning call through existing usage metrics. Do not store raw
  production prompts or private connector error strings.

The bounded read is adapter I/O inside the existing planning node, not a new agent,
workflow engine or tool executor. Native LiveKit conversation context remains
outside this slice; delegated host requests use this callback path.

## Consequences

No dependency, migration, new worker or reply template is needed. The semantic
keyword barrier is gone, but the model can still fail to request a read or choose
the wrong date. Tests with scripted choices cannot prove otherwise.

Unrelated answers remain one planning call. Read requests consume two planning
calls plus up to one existing bounded calendar fetch (host API timeout eight
seconds), in addition to any existing skill/intent routing. Thus latency and
tokens can rise for planning. The second pass reuses already-bounded context;
under a tight budget, older history can drop out. Single-day reads do not support
multi-day planning or persistent schedule reconciliation.

Rollback: stop passing the optional callback; clients keep ordinary model replies
with explicitly unread calendar context. Do not restore the keyword gate.

## Review

Accept or revise after a live synthetic comparison with an agreed call budget:
paraphrases, date references across turns, next-year January, fatigue/continuation,
unrelated questions, empty/partial calendars, privacy denial and timeout. Record
selection accuracy separately from reply quality, plus usage and latency. Revisit
if the extra call is too costly or one-day reads become limiting. More general
tool loops, broader forgetting and proactive reviews remain deferred.
