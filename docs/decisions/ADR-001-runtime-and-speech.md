# ADR-001 — LangGraph, native speech and host authority

| Field | Value |
| --- | --- |
| Status | Accepted by the project owner on 25 December 2026 |
| Related issues | [#17](https://github.com/avinashboruah/agent-platform/issues/17), [#18](https://github.com/avinashboruah/agent-platform/issues/18), [#84](https://github.com/avinashboruah/agent-platform/issues/84), [#85](https://github.com/avinashboruah/agent-platform/issues/85) |
| Supersedes | The provisional harness shortlist in the MVP guide. No previous ADR. |

## Context

Life Agent must continue working after a call ends. An approval, interrupted reply or model retry must never cause a second unreviewed action.

## Options and evidence

A custom loop would require our own workflow recovery logic. Letting a voice session own all reasoning couples durable work to media availability. A separate general agent harness could duplicate execution. [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) supports resumable workflow state. [LiveKit realtime models](https://docs.livekit.io/agents/models/realtime/) support conversational media. Actual latency and recovery behavior remain untested here.

## Decision

Use LangGraph behind a replaceable harness for task workflows. Use native speech-to-speech over LiveKit for calls. Conversation can stay in the realtime model. Actions must go through the authenticated host. The host owns authorization, scoped memory access, durable operation IDs, effects, evidence and scheduled work. Text remains independent of LiveKit.

## Consequences

Keep checkpoints distinct from the operational ledger. Recheck access on resume. Keep call cancellation separate from job cancellation. A speech or graph provider can be replaced without moving the user's task records. This requires explicit adapters, privacy checks and recovery tests. No model vendor, external memory framework or hosting plan is selected by this decision.

## Review

The owner confirmed both choices during architecture review. Run the [MVP tests](../01-foundation/mvp.md#pass-conditions) and [failure cases](../02-architecture/system-architecture.md#failure-modes-and-acceptance-tests). Revisit if bounded latency, standalone text, data controls or safe replay cannot be achieved. Record results separately from the selection.
