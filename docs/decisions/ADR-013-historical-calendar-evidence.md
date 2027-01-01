# ADR-013 — Carry dated Calendar read metadata with conversation history

| Field | Value |
| --- | --- |
| Status | Accepted for limited implementation |
| Date | 2026-12-31 |
| Related work | [ADR-009](ADR-009-conversation-persistence-and-retention.md), [ADR-010](ADR-010-bounded-calendar-context.md), [ADR-012](ADR-012-curated-personality-and-planning-limits.md) |
| Supersedes | None; extends the saved conversation context in ADR-009 |

## Context

A real conversation read Calendar successfully, but its reply did not mention the
result. Later turns received only the user/assistant text and a fresh
`not_requested` Calendar status. The earlier host-observed date and result were
therefore lost. The owner approved improving this continuity and the planning
review cases after a read-only investigation.

The same investigation corrected the reported reminder failure: both active
parent records referred to December 28 occurrences, while the test ran December
31. One occurrence was provider-accepted and one missed. They were correctly
excluded from upcoming work. No reminder-selection repair follows from that test.

## Options and evidence

| Approach | Trade-off |
| --- | --- |
| Re-read Calendar on every message | Adds network calls and disclosure even for unrelated follow-ups |
| Depend on assistant text to repeat read results | Already failed in the observed conversation |
| Persist raw events/tool responses | More private data and context than this gap requires |
| Save bounded host result metadata with its turn | Preserves observed facts without storing event content; selected |

## Decision

Migration `0015_calendar_read_evidence` adds nullable `calendar_read_json` to each
saved conversation turn. It follows the workspace's reminder archival migration
0014. Existing chats remain valid with no evidence field populated.

Only a host-executed Calendar context read can supply this metadata. It contains
the requested date, timezone, host observation time, result status, number of
non-cancelled events returned to the model (at most twelve), and truncation flag.
No event titles, descriptions, tokens, provider errors or raw response bodies are
saved in this field. Failure counts remain unknown (`null`), never a fabricated
zero. Partial results remain partial. An unread/invalid-day result is not captured.

The host persists metadata when completing a saved turn. Temporary chats do not
store it. On subsequent requests, the conversation store attaches it to that same
exchange, subject to existing tenant/user/account/agent/conversation isolation,
turn eligibility, privacy policy and context limits. A previously local-only
exchange is still excluded from later cloud context. The public request schema
cannot accept client-supplied trusted observations.

Render the metadata as historical data with its observation time, never as current
availability or a permission grant. Keep `current_records.calendar` unread until
this request actually performs a read. Historical results do not bypass privacy,
connection checks, permissions or the one-read limit. A changed meeting may need
a fresh read even if the earlier result was empty. Existing saved history can
retain earlier metadata after disconnection; that grants no new connector access.

Keep the current six-exchange/8,000-character history and 16,000-character combined
supplemental cap. The observation stays inside its whole exchange and drops with
that exchange when bounded. It shares the conversation's deletion, tombstones
and ten-day inactivity expiry; backups and external copies retain their existing
separate policies. It is not promoted to Mem0 or a permanent user profile.

Clarify general planning guidance: when asked to choose, recommend a supported
next action with a short reason; use relevant thread candidates and acknowledge
missing information without restarting the same question. Offer a useful step
that does not depend on the missing answer when appropriate. No query-specific
matching, fixed reply template, forced fallback or automatic retry is added.

## Consequences

This adds no dependency or model call. It adds a small bounded metadata block to
eligible history. Date/status/count metadata cannot identify a meeting or prove
current free time; a fresh authorized read may still be needed. The model can
still mishandle context. Offline transport checks are not proof of reply quality.

Normal startup applies the migration with the existing pre-upgrade backup. No
personal database is migrated as part of development tests. Roll back code and a
compatible backup together, or downgrade the migration and lose only this field.
Single ongoing chat, rolling summaries, broader forgetting and proactivity remain
deferred. LiveKit conversation redesign remains outside this implementation.

## Review

The owner approved the recommendation on December 31. Regression checks cover
metadata capture, restart, old chats, scope/privacy isolation, failure/partial
states, deletion/expiry and late completion, corrupt metadata, context bounds,
follow-up delivery without an assistant mention and later refreshes. The API
worker test is explicitly skipped where the sandbox denies asyncio wakeups.

Verification: 91 selected tests passed and one API worker test was skipped for
that sandbox restriction. Python formatting, Ruff lint, Pyright, locked offline
uv checks and Git whitespace checks passed. The twelve synthetic context cases
passed with reply quality explicitly ungraded. Their local packet is
`.local/evaluations/calendar-evidence-baseline.json`. No live provider or browser
test was run for this implementation.

Existing synthetic review cases now include an earlier empty Calendar read with
an observation time. They judge useful selection and continuation separately
from mechanical context delivery. Finish the real firm/gentle comparison and
repeat the moved-meeting sequence before claiming natural conversation improved.
