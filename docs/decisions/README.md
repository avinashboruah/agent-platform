# Architecture decision records

Use an ADR when a choice affects multiple packages, data ownership, public contracts, trust boundaries or a costly dependency. Keep everyday implementation details in the issue or pull request.

1. Copy [the template](template.md) to the next available `ADR-NNN-short-title.md`. Start at 001.
2. Add a row below with a relative link, status and issue. Begin as **Proposed**.
3. Record the review outcome as **Accepted** or **Rejected**, with the date and reasoning.
4. Mark a retired decision **Deprecated**. If a new ADR replaces it, mark the old one **Superseded** and link both ways. Preserve the original reasoning.

| Record | Status | Issue |
| --- | --- | --- |
| [ADR-001 — LangGraph, speech and host authority](ADR-001-runtime-and-speech.md) | Accepted | [#17](https://github.com/avinashboruah/agent-platform/issues/17), [#84](https://github.com/avinashboruah/agent-platform/issues/84) |
| [ADR-002 — Mem0 for long-term AI memory](ADR-002-mem0.md) | Accepted | [#36](https://github.com/avinashboruah/agent-platform/issues/36), [#38](https://github.com/avinashboruah/agent-platform/issues/38), [#41](https://github.com/avinashboruah/agent-platform/issues/41) |
| [ADR-003 — Infrastructure libraries and host control](ADR-003-infrastructure.md) | Accepted | [#8](https://github.com/avinashboruah/agent-platform/issues/8), [#19](https://github.com/avinashboruah/agent-platform/issues/19), [#23](https://github.com/avinashboruah/agent-platform/issues/23), [#69](https://github.com/avinashboruah/agent-platform/issues/69) |
| [ADR-004 — Store hosted tool connections per user](ADR-004-hosted-user-connections.md) | Accepted | [#56](https://github.com/avinashboruah/agent-platform/issues/56) |
| [ADR-005 — Voice messages and optional local playback](ADR-005-voice-messages-and-playback.md) | Accepted | [#84](https://github.com/avinashboruah/agent-platform/issues/84) |
| [ADR-006 — Share verified skill packages and isolate routing per user](ADR-006-skill-storage-and-routing.md) | Accepted | [#28](https://github.com/avinashboruah/agent-platform/issues/28), [#65](https://github.com/avinashboruah/agent-platform/issues/65) |
| [ADR-007 — Reminder retries and duplicate creation](ADR-007-reminder-creation-identity.md) | Accepted | Reminder notification workflow |
| [ADR-008 — Personal context and useful daily guidance](ADR-008-personal-context-and-daily-guidance.md) | Accepted; initial profile implemented | User profile and connected daily workflow |
| [ADR-009 — Conversation persistence, 10-day retention, and deletion](ADR-009-conversation-persistence-and-retention.md) | Accepted | Conversation continuity (Phase B) |
| [ADR-010 — Bounded model-directed calendar context](ADR-010-bounded-calendar-context.md) | Proposed; implementation trial | Reply context selection |
| [ADR-011 — One ongoing conversation and proactive assistance](ADR-011-continuous-chat-and-proactive-assistance.md) | Proposed; research and implementation deferred | Future chat experience |
| [ADR-012 — Curated personality and bounded planning](ADR-012-curated-personality-and-planning-limits.md) | Accepted for limited implementation | OpenBot follow-up |
| [ADR-013 — Historical Calendar evidence](ADR-013-historical-calendar-evidence.md) | Accepted for limited implementation | Planning follow-up continuity |
| [ADR-014 — Agent MCP read access](ADR-014-agent-mcp-tool-access.md) | Accepted for limited repair | Shared tool wiring |
