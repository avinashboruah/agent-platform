# ADR-009 — Conversation persistence, 10-day retention, and deletion

| Field | Value |
| --- | --- |
| Status | Accepted |
| Date | 2026-12-29 |
| Related work | [Conversation continuity and reliability plan](../08-engineering/conversation-and-reliability-plan.md), [ADR-008: personal context](ADR-008-personal-context-and-daily-guidance.md) |
| Existing decisions | [ADR-001: runtime and speech](ADR-001-runtime-and-speech.md), [ADR-002: Mem0](ADR-002-mem0.md), [ADR-003: infrastructure](ADR-003-infrastructure.md) |
| Supersedes | None |
| Implementation evidence | Phase B migration (`0011_conversations`), `ConversationStore`, API routes, and UI implemented separately from this record. |

## Context

Refreshing the browser or switching devices currently clears chat messages because the React client holds them only in memory. Users need conversations to survive refreshes and restarts while staying in control of what is stored, how long it is kept, and how to delete it immediately.

## Decision

1. **Persistence is ON by default for signed-in users**, backed by host-owned tables in `host.db` (`conversation_settings`, `conversations`, `conversation_turns`), strictly scoped by `(tenant_id, user_id, account_id, agent_id)`.
2. **Clear notice and opt-out toggle.** The Chat UI clearly states that chats are saved by default for 10 days of inactivity and lets the user turn saving off. Turning persistence off starts a **temporary chat** that is not written to `conversations` or `conversation_turns`.
3. **10-day inactivity auto-deletion.** Any conversation with no activity for 10 days (`last_activity_at <= now - 10 days`) is eligible for deletion (all turn rows removed and conversation row tombstoned). The host sweeps every 15 minutes and at startup, independently of UI activity. If the host is stopped, cleanup runs when it next starts. Conversation reads also apply expiry.
4. **Immediate Delete conversation button.** Deleting a conversation removes its turns immediately and writes a deletion tombstone so an in-flight request finishing later cannot resurrect deleted text. Deleted and expired conversations are excluded from all future conversation context.
5. **Separate operational retention (honest notice).** Deleting or expiring a chat does **not** delete tasks, reminders, receipts, operations, approvals, LangGraph checkpoints, backups, or external provider copies. Those keep their own retention rules. The UI must never claim that deleting a chat erases them.
6. **No automatic memory or profile promotion.** Chat messages are never automatically turned into permanent profile facts or long-term Mem0 memories. Existing explicit consent rules apply.

Calendar read metadata saved with turns now follows [ADR-013](ADR-013-historical-calendar-evidence.md): dated host result metadata, without event content, shares these context limits, privacy rules, deletion and expiry.

## Storage and security notes

- `host.db` uses SQLite with owner-only file permissions (`0600`) on local hosts. Storing conversations in SQLite does not by itself provide encryption at rest; hosted deployments must supply disk/database encryption and access controls.
- Clients cannot supply trusted `assistant`, `system`, or `tool` roles. Only validated user input is accepted; assistant replies and operation/receipt references are written by the host.
- One active turn claim per conversation prevents concurrent corruption. Stale claims expire after a bounded window and recover as `unknown` rather than blindly re-executing writes or stranding a conversation.
- A running worker is tracked in the supported single-worker process and cannot
  be replaced merely because its claim timestamp expires. Completion must match
  the current claim. Crash recovery and distributed ownership remain different cases.
- A local-only exchange is excluded from subsequent cloud context even if the
  host's current setting changes to cloud-allowed. It remains visible to its owner
  in saved history; this restriction controls disclosure, not storage retention.
- Legacy CLI/API callers may omit `conversation_id` and keep single-turn behavior.

## Accepted trade-off

After a conversation expires (10 days without activity) or is deleted, the agent can no longer recall its details unless they were separately saved through an approved memory or record workflow (tasks, reminders, goals, routines, or confirmed profile answers).

## Review conditions

Revisit this decision if hosted multi-user storage encryption, configurable per-user retention windows, or transcript redaction inside LangGraph checkpoints become required.
