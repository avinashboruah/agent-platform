# ADR-002 — Mem0 for long-term AI memory

| Field | Value |
| --- | --- |
| Status | Accepted |
| Date | 2026-12-25 |
| Related issues | [#36](https://github.com/avinashboruah/agent-platform/issues/36), [#38](https://github.com/avinashboruah/agent-platform/issues/38), [#41](https://github.com/avinashboruah/agent-platform/issues/41) |
| Supersedes or superseded by | None |

## Context

Life Agent should recall approved personal context even when the user phrases it differently. Standalone and hosted agents need the same privacy rules. Running two memory frameworks would add storage, synchronization and deletion work.

## Options and evidence

| Option | Fit for Life Agent | Cost or limitation |
| --- | --- | --- |
| SQLite text search | Simple exact lookup in the existing store | We would build and maintain semantic retrieval ourselves. |
| [Mem0 OSS](https://docs.mem0.ai/open-source/overview) | Semantic retrieval with local vector storage | Embeddings, vector persistence and history cleanup require explicit configuration and tests. |
| [Graphiti](https://github.com/getzep/graphiti) | Useful for relationships that change over time | Requires graph storage and maintenance. The first planning workflow has no demonstrated need for temporal graph queries. |

## Decision

Use self-hosted Mem0 as the sole long-term AI memory framework behind the host's `MemoryProvider`. Start with embedded Qdrant and a dedicated SQLite history file. Exclude Graphiti, Letta and a parallel custom memory engine. A fake is for tests only.

Host SQLite owns operational facts, consent and access. [LangGraph](ADR-001-runtime-and-speech.md) checkpoints hold workflow progress. Agents and skills use the host interface in both modes.

## Consequences

One adapter serves all agents. The host must reconcile partial writes and enforce revocation across stores. Follow the [memory lifecycle and acceptance tests](../02-architecture/system-architecture.md#memory-provider-and-deletion). If validation fails, disable recall and memory writes while keeping operational planning available. Before changing providers, verify scoped export, restore, deletion and rollback with synthetic records.

## Review

Implementation note (2026-12-31): memory recall now carries request privacy to the
host service, with local-only disclosure blocked before cloud search/cache use.
Mem0 calls include entity/tenant/approved-ID filters. Host metadata is rebound on
restart; the fake remains development-only. Local SDK/Qdrant persistence is tested
with offline embedding/model doubles. Live embedding verification is still open.
See [verification steps](../08-engineering/memory-and-skill-verification.md).

The project owner accepted this choice on 2026-12-25. Performance and privacy tests are pending. Review if isolation or deletion cannot be guaranteed, resource use exceeds the deployment budget, or real planning cases require historical relationship queries. Compare replacements using the same test set.
