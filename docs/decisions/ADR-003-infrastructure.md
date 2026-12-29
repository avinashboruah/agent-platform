# ADR-003 — Reuse infrastructure libraries and keep host control

| Field | Value |
| --- | --- |
| Status | Accepted |
| Date | 2026-12-25 |
| Related issues | [#8](https://github.com/avinashboruah/agent-platform/issues/8), [#19](https://github.com/avinashboruah/agent-platform/issues/19), [#23](https://github.com/avinashboruah/agent-platform/issues/23), [#30](https://github.com/avinashboruah/agent-platform/issues/30), [#56](https://github.com/avinashboruah/agent-platform/issues/56), [#69](https://github.com/avinashboruah/agent-platform/issues/69), [#76](https://github.com/avinashboruah/agent-platform/issues/76) |
| Supersedes or superseded by | [ADR-004](ADR-004-hosted-user-connections.md) replaces the keyring-only choice for hosted provider connections. Local standalone mode remains on keyring. |

## Context

A reminder must survive a closed voice session and respect a cancellation after restart. Libraries can calculate the next wake-up, validate requests and contact a provider. The host has the information needed to authorize delivery and recover interrupted work.

## Options and evidence

| Need | Choice and rationale | Alternative or limit |
| --- | --- | --- |
| Contracts and storage | [Pydantic v2](https://docs.pydantic.dev/latest/concepts/strict_mode/) validates inputs. [SQLAlchemy Core](https://docs.sqlalchemy.org/en/20/core/) exposes transactions. [Alembic](https://alembic.sqlalchemy.org/en/latest/batch.html) manages SQLite schema changes. | A unified SQLModel layer would couple API and persistence models unless kept separate. |
| Model access | [LangChain Chat Models](https://docs.langchain.com/oss/python/langchain/models) supplies provider integrations behind the existing LangGraph workflow. | Use direct SDKs as a benchmark. Revisit LiteLLM if centralized routing or accounting becomes necessary. PydanticAI would overlap the current workflow and validation roles. |
| Scheduling | [APScheduler 3.x](https://apscheduler.readthedocs.io/en/3.x/userguide.html) handles triggers and recurrence without a custom timer loop. | [Multiple processes sharing a job store](https://apscheduler.readthedocs.io/en/3.x/faq.html) risk missed or duplicate executions. |
| Delivery | [Apprise](https://github.com/caronc/apprise) provides a common interface for Telegram, ntfy and email. | Verify each channel's delivery evidence. Browser Web Push needs a separate compatibility test. |
| External tools | The [official MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) handles protocol clients. | Keep local tools native. Defer a separate FastMCP dependency until a server use case requires it. |
| Local credentials | [keyring](https://keyring.readthedocs.io/en/latest/) delegates secret storage to the operating system. | Hosted per-user provider tokens are covered by [ADR-004](ADR-004-hosted-user-connections.md). |
| Search | [FTS5](https://www.sqlite.org/fts5.html) can rank operational keywords if needed. | Avoid custom scoring and a second copy of [Mem0](ADR-002-mem0.md) records. |
| Verification | [pytest](https://docs.pytest.org/en/stable/) fixtures isolate clocks, adapters and temporary stores. | Keep live-service tests opt-in. |

## Decision

Adopt these libraries in the [MVP build order](../01-foundation/mvp.md#build-order). Add and pin each dependency when its feature is implemented. Check license, supported versions and installation cost at that point. Keep framework objects inside adapters so standalone and hosted Life Agent use the same contracts.

## Consequences

The host remains responsible for consent, validation of business rules, execution, reconciliation and receipts. The scheduler store is rebuildable from host records. Protect its files as trusted application state because the [SQLAlchemy job store](https://apscheduler.readthedocs.io/en/3.x/modules/jobstores/sqlalchemy.html) serializes jobs using pickle. Never load job store files supplied by skills or users.

## Review

Local notification rollout: `serve` owns one APScheduler instance and a separate
trusted `scheduler.db`. Durable callbacks emit wake events containing opaque IDs;
the runtime listener uses injected host/provider dependencies to claim and send.
An APScheduler interval job reconciles new schedules and expired claims every
15 seconds. There is no additional custom timer loop. A local process lock
prevents two workers sharing this store. This implementation currently uses
Unix file locking and one explicitly configured local user's destination.
Hosted per-user destinations and a separately deployed worker remain future work.

The owner accepted these choices during architecture review. No integration results are claimed. Before enabling each feature, test the [architecture boundaries](../02-architecture/system-architecture.md#implementation-boundaries) and [failure cases](../02-architecture/system-architecture.md#failure-modes-and-acceptance-tests). Include migration and restore, duplicate triggers, cancellation during downtime, a locked keyring, revoked MCP access and a streamed tool call interrupted mid-argument. Revisit a library if its behavior breaks host policy, portability or recovery guarantees.
