# ADR-011 — One ongoing conversation and proactive assistance

| Field | Value |
| --- | --- |
| Status | Partially accepted: single ongoing chat implemented (2026-12-31); proactive assistance and rolling summaries deferred |
| Date | 2026-12-30 (updated 2026-12-31) |
| Related work | [Vision](../01-foundation/vision.md), [ADR-008](ADR-008-personal-context-and-daily-guidance.md), [ADR-009](ADR-009-conversation-persistence-and-retention.md) |
| Supersedes | Multiple-chat navigation and multi-thread creation in the UI and `POST /api/conversations`; retention rules in ADR-009 remain in force |

## Context

The owner wants Life Agent to feel like an ongoing personal assistant: understand
earlier discussion, help the person act and offer useful help at appropriate times.
The owner prefers one ongoing conversation instead of a multiple-chat interface.
They described Dots as the experience to study for natural conversation and
proactive assistance, and named OpenDots, OpenClaw and agent harnesses as further
research candidates. These names express research interests, not verified claims
about those products or a choice to adopt their code.

The owner asked to keep this direction as a decision for now. Recording it does
not begin research or replace the working chat implementation.

## Options and evidence

| Option | Current position |
| --- | --- |
| Continue developing a multiple-chat product | Existing implementation; no longer the preferred future interface |
| Replace the chat immediately | Deferred until research and an implementation plan establish the design |
| Record the direction, verify the current real workflow, then research | Recommended sequence; preserves a working baseline for comparison |

Automated checks and live synthetic model comparisons have passed. The original
real-app planning conversation with actual history and connected Calendar still
needs verification. Synthetic Calendar results do not verify the real connector.

## Recorded direction

- One ongoing conversation as the intended user experience; no multiple-chat
  navigation in the future design.
- Natural replies that understand the thread, use relevant records and ask
  focused questions. Research the whole system rather than copying prompts or
  adding fixed reply templates.
- Proactive assistance as a future capability. Triggers, timing, user controls
  and permission boundaries require design before implementation.
- Research before developing the replacement. Start research after the current
  real-app planning check passes or its blocking defects are resolved.

## Research scope and open choices

Confirm the exact products and repository links intended by Dots, OpenDots,
OpenClaw and relevant harnesses before inspecting them. Investigate publicly
available prompts, conversation handling, personality, memory updates/corrections,
tool selection and verification, proactive triggers, background execution,
recovery, privacy, cost and applicable licences. Separate source-code evidence
from documentation, demo behaviour and assumptions. Private prompts may not be
available; their contents must not be guessed.

Open choices include history summarization, context limits, topic boundaries,
reset/delete behaviour, proactive consent, quiet hours, pause/disable controls,
notification channels and how suggestions differ from permission to act. One
ongoing interface does not mean sending unlimited history to the model.

## Consequences

Keep current chat, history, deletion and 10-day retention behaviour until a later
review explicitly changes the relevant decisions. This record does not authorize
data migration, deletion of existing conversations, new background messages or
changes to tool permissions. Existing architecture choices remain in force.

The research should produce an evidence-based comparison, a focused chat design,
any necessary ADR revisions, and an implementation plan with acceptance tests.

## Implementation update (2026-12-31)

The owner chose to move immediately to one ongoing chat and clear existing chats
while keeping ADR-009 retention rules intact:

- `POST /api/conversations` now calls `ConversationStore.get_or_create_active_conversation()`
  under SQLite's `BEGIN IMMEDIATE` write lock, returning `200` with the existing active
  conversation when one exists and `201` only when creating a fresh chat (for example,
  first message or after **Clear chat** / 10-day expiry).
- Desktop and mobile UIs remove the chat switcher and **New** chat controls, replace
  **Delete conversation** with **Clear chat**, and keep **Save chat** temporary mode,
  10-day inactivity expiry, and the honest separate-retention notice.
- Existing chats in the local host DB are cleared via `clear_all_conversations()` after
  taking a backup; tasks, reminders, receipts, approvals, checkpoints, and profile
  remain untouched.
- If the host later moves beyond single-writer SQLite, enforce the one-active-chat
  invariant with a partial unique index on
  `(tenant_id, user_id, account_id, agent_id) WHERE deleted_at IS NULL`.
- Bounded context limits (`6` exchanges / `8,000` chars / `16,000`-char combined budget)
  stay in place. Proactive assistance and rolling summaries remain deferred.

## Review

Recorded at the owner's request on December 30, 2026, and updated December 31, 2026 for
the single ongoing chat. Review proactive assistance and rolling summaries separately
before implementing them; no framework or reference project is selected here.
