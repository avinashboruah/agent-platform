# System Architecture

| Field | Value |
| --- | --- |
| Status | Accepted · Frozen v1.0 baseline · future major changes require an ADR · implementation pending |
| Version | 1.0.0 |
| Last updated | 2026-12-26 |
| Related issues | [#8](https://github.com/avinashboruah/agent-platform/issues/8) System architecture · [#11](https://github.com/avinashboruah/agent-platform/issues/11) Standalone vs. hosted modes · [#12](https://github.com/avinashboruah/agent-platform/issues/12) Communication contracts · [#17](https://github.com/avinashboruah/agent-platform/issues/17) Harness · [#18](https://github.com/avinashboruah/agent-platform/issues/18) LangGraph · [#84](https://github.com/avinashboruah/agent-platform/issues/84) LiveKit boundary |
| Related docs | [Project vision](../01-foundation/vision.md) · [Purpose](../01-foundation/purpose.md) · [MVP guide](../01-foundation/mvp.md) · [Threebot patterns](threebot-patterns.md) · [OpenMausBot patterns](openmausbot-patterns.md) · [Life Agent](../../agents/life-agent/README.md) |
| Decision records | [ADR-001 — LangGraph, speech and host authority](../decisions/ADR-001-runtime-and-speech.md) · [ADR-002 — Mem0](../decisions/ADR-002-mem0.md) · [ADR-003 — Infrastructure](../decisions/ADR-003-infrastructure.md) · [ADR-004 — Hosted user connections](../decisions/ADR-004-hosted-user-connections.md) |

## Objective

Build Life Agent first. Run the same planning workflow from a terminal, web app or optional voice session. The first proof is a local task that survives a restart, resists a duplicate request and cannot be written without authorization.

**Reading order.** This document defines the target behavior. The [MVP guide](../01-foundation/mvp.md) defines the build sequence. Threebot and OpenMausBot are reference designs. Where they differ, the host rules below take precedence.

> **Freeze rule (v1.0.0 — 2026-12-25).** Major architectural decisions in this document and in [ADR-001](../decisions/ADR-001-runtime-and-speech.md), [ADR-002](../decisions/ADR-002-mem0.md) and [ADR-003](../decisions/ADR-003-infrastructure.md) are **frozen** for the MVP build: modular Python monolith, host-owned state/permissions/single executor, LangGraph task workflows, LiveKit native speech-to-speech, Mem0 behind `MemoryProvider`, separated SQLite stores, and reused infrastructure libraries. Any change to a frozen boundary, public contract, data owner, or major dependency requires a new or superseding ADR in [docs/decisions/](../decisions/README.md). Small reversible implementation details within these boundaries may change in normal pull requests.

## Core architectural rules

1. **Modular Python monolith first.** One host process, one persistent worker and one operational SQLite database for the local MVP. The host manages Mem0 storage separately. Clear module boundaries allow splitting later only when real usage demands it.
2. **The host owns the truth.** Persistent state (tasks, deadlines, calendar links, reminders, receipts), permissions, approvals, and background jobs live in deterministic host code — never in a chat transcript, Markdown note, or LiveKit room.
3. **One executor per action.** Every read and write (CLI, Web UI, voice, skill, background job) passes through the same host permission gate and tool executor.
4. **LangGraph for workflow execution.** Use LangGraph behind a thin `Harness` interface for multi-provider execution, durable checkpoints, and approval pause/resume — while the host keeps ownership of SQLite, permissions, tool execution, and scheduling.
5. **Multi-provider by default.** Never lock to one model vendor. Route OpenAI, Anthropic, Gemini, and local **Ollama** through one replaceable adapter layer.
6. **Adapters are optional.** Life Agent must still plan a day when the web app, LiveKit room, Life Management skill, external calendar, or a second agent is missing or offline.

## Stack and delivery stages

Use maintained libraries for infrastructure. Add each dependency when its feature enters the build. Keep product decisions, authorization and recovery in the host. [ADR-003](../decisions/ADR-003-infrastructure.md) records alternatives and validation criteria.

| Layer | Choice | Notes & boundaries |
| --- | --- | --- |
| Core host & API | **Python + FastAPI** | Modular monolith (`REST + SSE/WebSocket`) + persistent worker |
| Contracts | **Pydantic v2** | Validate external input and model arguments strictly. Reject unknown action fields. Check permissions separately. |
| Database access | **SQLAlchemy 2 Core + Alembic** | Use explicit transactions for host records. Test migrations on a copy before upgrading. |
| Operational storage | **SQLite (WAL mode)** | Owns tasks, deadlines, plan blocks, reminders, approvals, assignments, receipts, audit log |
| AI memory | **Mem0 OSS behind `MemoryProvider`** | Approved long-term context. Use embedded Qdrant and a separate SQLite history file. |
| Agent harness | **LangGraph** | Runs Life Agent workflows behind a thin adapter. Use a scripted model first. Keep one workflow loop. |
| Task model access | **LangChain Chat Models** | Load only the selected provider integration behind the host adapter. Candidates include OpenAI, Anthropic, Gemini and local Ollama. LiveKit handles realtime speech separately. |
| Keyword search | **SQLite FTS5 when needed** | Search authorized operational text such as task titles. Keep semantic recall in Mem0. |
| Credentials | **keyring locally; encrypted host store when hosted** | Local mode uses the user's OS keyring. Hosted tool connections are per-user and tenant-scoped; encrypt refresh tokens with a deployment-managed key service. See [ADR-004](../decisions/ADR-004-hosted-user-connections.md). |
| Tests | **pytest** | Start with a scripted model, fake clock, temporary databases and fake delivery channels. |
| Web UI | **Reference Threebot UI** | Design/UX patterns (and optional MIT components) from gitignored `reference/threebot/web/` |
| Live sessions / voice | **LiveKit (optional)** | Start one-to-one. Defer shared rooms. Persist work outside the room. |
| Voice — call mode | **Native speech-to-speech over LiveKit** | Start with one participant and one agent. Validate a supported realtime model. GPT Live delegation and local Haru-4B remain experiments with no direct tool authority. |
| Voice — speak & stop | **Small local STT** (e.g., `faster-whisper`) | Push-to-talk / dictation; no separate TTS needed right now |
| Fast routing | Optional after MVP | Explicit agent selection first. Classify only authorized inputs and fall back only to an eligible responder. |
| Hosting | Laptop first, optional VPS later | Evaluate Lightsail and Cloudflare access or static hosting when always-on delivery becomes necessary. Verify current costs and availability before deployment. |
| Scheduled triggers | **APScheduler 3.x** | One worker owns the SQLite-backed SQLAlchemyJobStore. The host owns the schedule and occurrence ledger. |
| Notifications | **Apprise** | Start with a fake. Then validate one channel such as Telegram or ntfy. Email can follow. Evaluate browser Web Push separately. |
| MCP & tool scaling | **Native tools + official MCP Python SDK** | Revisit Cloudflare's **Code Mode** (`search()` + `execute()`) pattern once tool count grows; permission gate stays outside any sandbox |
| Browser options after MVP | Embedded CDP, extension or Playwright MCP | Select one permitted environment per task. Never escalate from an isolated profile to personal tabs automatically. |
| Personal laptop after MVP | Evaluate cua-driver | Separate device authorization, visible session and stop control. Use an isolated environment for untrusted work. |

Local-first describes where the host runs. Data may leave the machine only under the applicable disclosure policy. A remote worker cannot assume it can access a sleeping laptop or share a live SQLite file over a network.

## High-level architecture

```mermaid
flowchart TD
    CLI[CLI or web app] --> Host[Authenticated host request]
    Voice[LiveKit and speech model] -->|Structured work request| Host
    Worker[APScheduler worker] -->|Routine| Host
    Host --> Route[Authorized agent selection]
    Route --> Agent[Life Agent via LangGraph]
    Route --> Context[Policy-filtered memory and skill context]
    Context --> Agent
    Agent -->|Proposal| Gate[Host policy and action ledger]
    Worker -->|Fixed notification| Gate
    Gate -->|Needs consent| Review[Host approval API]
    Review -->|Revalidate| Gate
    Gate -->|Allowed and claimed| Exec[Single host executor]
    Exec --> Tools[Native tools, MCP, Apprise, APIs or specialist]
    Tools --> Verify[Verify or reconcile]
    Verify --> DB[(SQLite receipts and job state)]
    Gate --> DB
    DB -->|Scoped outcome| Output[Redacted host response]
    Gate -->|Preview or denied| Output
    Output --> CLI
    Output --> Voice
```

All adapters call host interfaces. The CLI needs no HTTP server. Memory retrieval, tool reads and external model calls also require scoped authorization. The diagram abbreviates those checks. Neither a client nor a checkpoint can submit a trusted approval directly to storage.

## Proposed repository / package layout

Start with clean internal boundaries in one repo; avoid network hops between local modules.

```text
agent_platform/
├── host/
│   ├── api/                 # FastAPI/HTTP + SSE/WS endpoints (REST + streaming events)
│   ├── sessions/            # Request normalization, cancellation, session state
│   ├── agents/              # Agent registry, capability discovery, failure isolation
│   ├── skills/              # Installer, validator, canonical sync + SHA-256 manifest
│   ├── permissions/         # Deterministic policy evaluator + approval scope binding
│   ├── approvals/           # reviewed_actions table, CAS claim, Needs You inbox
│   ├── tools/               # Tool registry, argument validation, single executor, receipts
│   ├── scheduler/           # Persistent worker, job claim, duplicate guard, gates, fallbacks
│   ├── memory/              # MemoryProvider, Mem0 adapter, consent, review queue, deletion
│   ├── operations/          # Durable intent, operation IDs, attempts, recovery
│   ├── checkpoints/         # Scoped LangGraph persistence and expiry
│   ├── observability/       # Redacted events, latency, budget enforcement
│   ├── security/            # MCP token broker, streaming secret masker, reveal tokens
│   ├── vault/               # AES-256-GCM vault + strict domain matcher (post-MVP)
│   ├── orchestration/       # Assignment runtime, fast router, future Rooms turn engine
│   └── storage/             # SQLite connection, WAL mode, migrations, repositories
├── agents/
│   └── life_agent/          # Standalone-capable Life Agent package
│       ├── agent.py         # Entrypoint, curated personality preset, workflow selection
│       ├── harness.py       # LangGraph harness (multi-provider, checkpoints, approvals)
│       ├── scheduling.py    # Deterministic slot/overlap/conflict math (no LLM guesswork)
│       └── prompts/         # Minimal base instructions
├── adapters/
│   ├── cli/                 # Standalone terminal interface (no web or LiveKit needed)
│   ├── livekit/             # Optional LiveKit room adapter (audio, turn-taking, interrupts)
│   ├── models/              # Replaceable LLM adapters (scripted fake + real providers)
│   ├── notifications/       # Local console/test adapter first; push/webhook later
│   ├── mcp/                 # External MCP server clients (Calendar/Tasks/Gmail later)
│   ├── browser/             # 3-tier browser (Embedded CDP / Extension / Playwright MCP)
│   ├── computer/            # Host-owned cua-driver MCP proxy + isolated VM provider (later)
│   └── specialists/         # Dummy specialist test double for failure/isolation tests
├── shared/
│   └── contracts.py         # Typed public schemas (HostRequest, ProposedAction, etc.)
└── tests/
    ├── unit/                # Deterministic scheduling, policy, lock, masking, manifest tests
    ├── contract/            # Life Management beta + standalone/hosted parity tests
    └── integration/         # Restart recovery, duplicate triggers, LiveKit disconnect tests
```

---

## Standalone vs. hosted modes (`#11`)

The **same** Life Agent package runs in all three surfaces by injecting host interfaces instead of importing globals.

```text
Standalone CLI → local host → Life Agent → optional Life Management skill
Hosted web or LiveKit → platform host → same Life Agent → same optional skill

Both paths return a proposal to the active host
  → check permission → get required approval → execute once → verify
  → store task and receipt in SQLite → worker delivers scheduled reminder
  → on uncertain writes, reconcile before retrying and report status to the user
```

| Aspect | Standalone CLI | Hosted Web App | Hosted + LiveKit Room |
| --- | --- | --- | --- |
| Entry surface | `adapters/cli/` | `host/api/` + React PWA | `adapters/livekit/` + Web App |
| Request schema | `HostRequest` | Same `HostRequest` | Same `HostRequest` |
| State & jobs | Local SQLite + worker for alerts | Same SQLite + persistent worker | Same SQLite + persistent worker |
| Auth & policy | Local single-user policy store | Host session + policy store | Same host session + policy store (media consent separate) |
| Voice/media | None | Optional | Room handles audio, turn-taking, barge-in only |
| If surface closes | Plan & reminders survive in SQLite | Plan & reminders survive | **Call ends; plan, approvals & reminders survive** |

> **Portability check:** Skills (such as the private `../life-management` beta) remain separately installable packages. Installing a skill grants **zero** permissions and never creates a second task database.

---

## Core communication contracts (`#12`)

Use versioned, validated messages. Keep separate schemas for the client request, host context, beta wire format and UI. Reject unknown versions. Never send raw internal records to clients.

| Contract | Fields and rules |
| --- | --- |
| Client input | Text or structured intent, request key, time zone and requested mode. Default to preview. Reject an invalid time zone or unknown mode. |
| HostRequest v1 | Host binds request and correlation IDs, session, authenticated tenant, user, actor, agent, account, source, mode, deadline, privacy policy and cancellation handle. Include parent request, workflow, job or assignment ID where applicable. A caller cannot assert these privileges. |
| ProposedAction v1 | Host binds an operation ID to a validated proposal, revision, provider, account, expected resource version and host-tracked sources. Store an immutable canonical snapshot. A frozen wrapper around a mutable dictionary is insufficient. |
| ActionReceipt v1 | Store operation ID, trusted state, reason, next step, evidence type, target and opaque version. Derive verified status from checked evidence. Preserve uncertainty. |
| AgentResult v1 | Request ID, status (completed, awaiting approval, partial, failed or cancelled), scoped proposals, receipts, unresolved items and safe reply. A completed preview has no saved effects. |
| HostEvent v1 | Request ID, sequence number and type. Stream text deltas, activity, approval requests, receipts, cancellation, sanitized errors and completion. Authorize reconnects and deduplicate event sequence numbers. Never replay a command to reconstruct the UI. |

### Life Management contract adapter

Keep the existing beta contract at the boundary. Validate against the private reference workspace's `agent_contract/schemas/proposal.schema.json`, the selected operation schema and `result.schema.json`. Check the workflow and required bindings in the installed `capabilities.json`. The host chooses the account, provider and trusted adapter. The operation ID travels separately from the closed proposal schema.

This synthetic proposal moves a study block in Kolkata.

```json
{
  "contractVersion": "1.0",
  "workflow": "move_private_block",
  "operation": "calendar.event.move",
  "target": "study",
  "expiresAt": "2026-12-26T09:00:00+05:30",
  "arguments": {
    "start": "2026-12-26T10:00:00+05:30",
    "end": "2026-12-26T10:30:00+05:30",
    "eventVersion": "v1",
    "planId": "day-1",
    "planRevision": 1
  }
}
```

After authorization and read-back, the result should look like this.

```json
{
  "operationId": "move-1",
  "state": "verified",
  "reason": "event_moved",
  "next": "done",
  "receipt": {"target": "study", "version": "v2", "evidence": "read_back"}
}
```

Keep the wire states `blocked`, `needs_approval`, `conflict`, `pending`, `verified`, `failed` and `unknown`. Preserve `reason` and `next`. Only verified results carry a receipt. Check its target, version and evidence against the trusted adapter. A calendar conflict requires refresh. A pending operation waits. An unknown operation needs reconciliation. Preview and client cancellation are host events, never invented beta states. A cancelled request can still contain a verified action.

### Skill selection and isolation

1. Discover enabled capabilities for the current agent and account. Use a native tool for simple capture. Select Life Management for adaptive planning or recovery. Prefer explicit user choice when multiple skills match. Ask if ambiguity affects a commitment.
2. Load only relevant approved guidance. Missing optional reads reduce context. Missing required permissions block execution. For example, draft a plan from supplied information without calendar access. Never invent free slots.
3. Check a trusted release manifest, package source, allowed paths and compatibility. Integrity checks alone cannot establish trust. Keep helpers disabled unless explicitly allowed. Run approved helpers outside the host with isolated dependencies, limited files, no inherited secrets, no network by default, time and output limits. If isolation is unavailable, use guidance only.
4. Stage updates, stop new dispatches and reconcile active work before swapping versions. Roll back a failed update. Removing the skill preserves user records. Pause skill-dependent routines and distinguish them from independent reminders.

## Execution and permission flow

```mermaid
sequenceDiagram
    actor User
    participant Host as Authenticated host
    participant Graph as LangGraph
    participant Store as Host action ledger
    participant Exec as Host executor
    participant Tool as Provider
    User->>Host: Preview or execute request
    Host->>Graph: Scoped request and permitted context
    Graph-->>Host: Validated proposal candidate
    Host->>Store: Bind stable ID and exact snapshot
    alt Preview or denied
        Host-->>User: Draft or blocked, no dispatch
    else Execution requested
        opt Needs approval
            Host-->>User: Show target, effect, expiry and revision
            User->>Host: Approve ID and revision or decline
            Host->>Store: Validate actor and record decision
        end
        Host->>Store: Recheck policy and conditionally claim once
        alt Claim denied, declined or stale
            Host-->>User: Stop or return existing scoped outcome
        else Claim succeeded
            Host->>Exec: Revalidate and check cancellation
            Exec->>Tool: Conditional dispatch if still allowed
            Tool-->>Exec: Evidence, refusal or uncertain outcome
            Exec->>Store: Record verified, failed or unknown
            Store-->>Host: Scoped result
            Host-->>User: Report verified effects and unresolved work
        end
    end
```

### Authority and replay safety

- The host derives provenance from authenticated inputs and tracks mixed sources through transformations. Rendered source labels are hints only. Web pages, emails, sibling messages, skill instructions and model responses cannot issue grants.
- Scope request keys to the authenticated principal and bind them to normalized intent. Reject reuse with changed contents. Each logical action gets a durable slot within the request. A host-generated operation ID survives retries, graph replay and channel switches. Bind it to a unique (tenant, user, request, action slot, revision) tuple. For a deliberate repeat issue a fresh request key. An edited action gets a new ID and revision. Keep the old outcome.
- Preview cannot dispatch effects, even with standing permission. For manual approval, accept only an ID, expected revision and decision. Resolve the exact target, arguments, account, owner, agent, expiry and provider from the stored snapshot. Reject replacement content. Recheck current authorization and target version, including on resume.
- In one short transaction validate the live grant or explicit consent, expected state, expiry, revision, cancellation and snapshot. Claim a fresh action once and write the attempt before I/O. Zero rows changed means stop. A standing grant uses the same ledger. A repeat cannot claim a sending, unknown or completed operation. See [claim example](threebot-patterns.md#1-reviewed-drafts--idempotent-approvals).
- Recheck stop requests, policy and preconditions directly before dispatch. For local writes commit the effect and receipt together. For remote changes use provider version checks and the same idempotency key if supported. Never hold SQLite locks over remote I/O.
- A confirmed pre-commit refusal can fail. A lost response or crash after possible dispatch means unknown. Reconcile by lookup under current read permission. If unavailable, keep unknown for review. Only retry with renewed authorization and proof of non-commit or a documented provider deduplication guarantee covering that key and retry window.

### LangGraph checkpoints

Use separate planning, proposal registration, approval wait, execution and verification nodes. [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) resume at the start of the interrupted node. Keep the wait node free of side effects. Persist the logical action binding before waiting. Only an authenticated host decision can resume the corresponding request. Reload the authoritative operation on every resume. A checkpoint cannot grant permission or prove delivery.

On restart, return existing verified receipts, wait on a live claim or reconcile a stale claim. Never regenerate an ID for the same effect because a checkpoint was lost. Resume planning only where the original inputs are still permitted and current. If the graph and ledger disagree, reconcile against the ledger and provider before continuing.

## Data ownership split

Use separate tables and interfaces even when one database holds them. Scope every read, search, export, background task and receipt to its authorized owner.

| Owner | Records | Limit |
| --- | --- | --- |
| Operational store | Tasks, deadlines, plan blocks, calendar links, jobs, assignments and enforceable settings such as quiet hours | A conversation summary cannot update a deadline. Remote providers remain authoritative for their own records. |
| Action ledger | Protected intent, approvals, revisions, attempts, receipts and minimal audit events | Only the executor changes effect state. Keep sensitive payloads out of audit logs. |
| Workflow store | Host-scoped LangGraph thread, graph version, pending operation IDs and checkpoint expiry | Keep minimal references. Validate identity and current access on every load. Migrate compatible versions or stop for review. |
| Host memory controls (SQLite) | Ownership, grants, consent, source IDs, revisions, deletion markers and expiring suggestions | Pending suggestions stay outside search. The host decides which IDs and revisions are visible. |
| Mem0 | Approved preferences, personal facts, notes and learned patterns | No operational writes, job triggers or grants. History is for maintenance only. |
| Session store | Temporary dialogue and corrections | Raw recordings and long-lived transcripts require separate consent and retention limits. |
| Credential store | Host-only credentials and scoped broker handles | Keep secrets out of prompts, graphs and skill environments. A future fill-only vault can return a result without exposing the value. |

### Memory provider and deletion

**Use self-hosted [Mem0 OSS](https://docs.mem0.ai/open-source/overview) as the only long-term AI memory framework.** One replaceable `MemoryProvider` offers scoped lookup, search, propose, confirm, revise, share, forget and export. The host supplies authenticated scope, enforces policy and records consent. Providers cannot decide who may read or change a fact.

**Local setup**

- Keep embedded Qdrant and Mem0's SQLite history in separate persistent paths under the application data directory. Never use temporary storage for durable memory. Pin the SDK version and explicitly configure the embedding model, model access and storage paths.
- One host process owns the [embedded Qdrant directory](https://github.com/qdrant/qdrant-client/blob/master/qdrant_client/local/qdrant_local.py). Standalone mode uses the same adapter in its local host. A second client or worker requests memory through the active host. If unavailable, skip recall, disclose the gap and defer memory changes. Tasks and reminders still work from SQLite.
- Use local embeddings by default. Apply disclosure checks before sending any query, note or extraction input to a remote service. Disable telemetry and implicit cloud fallbacks. Never auto-ingest chats, voice transcripts or tool results.

**Memory lifecycle**

1. **Identity and ownership.** Store tenant, user, record ID, private agent namespace or explicit sharing grants, owner lock, revision, source, timestamps and optional validity interval. Default to private. A shared record has one owner and an access list. A Markdown marker such as `<!-- yours -->` may display a lock. Only authenticated owner actions can change it.
2. **Writes.** Keep inferred, imported and external suggestions in a separate expiring review queue. Filter sensitive values before retention. Show source and proposed scope. Require explicit confirmation before promoting them. Save only the confirmed wording without a second inference pass. Stage the operation in host SQLite, verify the Mem0 write, then activate the approved ID and revision. Reconcile interrupted writes by operation ID before retrying. Hide unverified records. Keep content as data even after confirmation. Never treat a saved note as authority.
3. **Corrections.** Use a conditional write on owner and expected revision. A stale write returns a conflict. A confirmed correction supersedes the prior value. For example, after switching from evening to morning study, use morning for new plans. Do not silently move existing calendar events. Ask about contradictory evidence.
4. **Retrieval.** Filter by tenant, user, agent or explicit share, purpose, consent, validity and deletion before ranking or generating snippets. Apply the same checks on cached results. Restrict the vector search to allowed IDs and revisions. If filtering cannot be guaranteed, skip recall. Recheck each result against current host grants before use. Preserve original text and test accented words and Indian scripts. Bound the prompt by relevance and token budget.
5. **Deletion.** In one transaction deny future reads, advance a per-user memory revision and enqueue cleanup. Use content-free deletion markers keyed to record and source IDs. Purge the Mem0 record, Qdrant vectors, SQLite history copies, pending copies, cached snapshots and summaries. Verify each purge separately. Purge obsolete versions under the retention policy. Invalidate affected checkpoints and rebuild context from allowed references before resuming. Keep receipts separate so forgetting a preference cannot repeat a payment or erase a task.
6. **Recovery.** Reject stale imports and restored snapshots until deletion markers have been reapplied. Keep a protected deletion journal recoverable independently of the backup being restored. If that journal is missing or older than the restore point, quarantine restored memory until reviewed. Retain suppression metadata through the longest supported restore window. Retry failed external purges and report outstanding copies. Do not claim permanent erasure from backups before expiry. Revoke shared access immediately and test a former reader's cached query.

**Before using personal data**, run the same contract tests against a fake and the pinned Mem0 adapter. Use two synthetic users and two agents. Test private and shared records, corrections, ambiguous names, denied writes, revoked shares, deletion, restart, concurrent clients and backup restore. Block network access and verify local operation. One unauthorized result or resurrected fact fails the test.

Measure paraphrase recall, stale answers, latency, RAM, disk use, model calls and token cost. Test export, migration and rollback with stable IDs and revisions. Keep real memory disabled if the adapter fails a privacy check. [ADR-002](../decisions/ADR-002-mem0.md) defines when to revisit the selection.

### Implementation boundaries

- **Models.** Normalize chat responses, streamed tool calls and errors at the adapter. Validate complete arguments before dispatch. The host sets retry budgets and permitted providers. Never switch providers without checking disclosure policy.
- **MCP.** Use the SDK client for connection, discovery and calls. Treat tool metadata as untrusted. Validate inputs and results locally. Recheck authorization at execution. Invalidate bindings on disconnect, schema changes or revoked access.
- **Search.** Check FTS5 availability before enabling keyword search. Apply ownership and access constraints before limiting results or showing snippets. Update indexes on edits and deletion. Keep ordinary structured lookup available without FTS5.
- **Secrets.** Store opaque credential references in host records. Resolve only inside the authorized adapter. Keep provider URLs with embedded tokens out of scheduler jobs, prompts, receipts and logs. Test the worker's access after a locked or headless restart.

### SQLite operating rules

Use [WAL](https://www.sqlite.org/wal.html) on one machine. Give each worker its own connections, enable foreign keys per connection, set a bounded busy timeout and serialize short writes. Retry lock contention within a deadline, never a remote effect as part of a transaction retry. Track checkpoint progress, WAL growth and disk space. Use versioned migrations, a consistent SQLite backup and a tested restore before upgrading. Start a restored host with dispatch disabled until pending operations and deletion records are reconciled.

## Scheduler, background worker and LiveKit

### Persistent worker

Run APScheduler in one persistent worker. API processes, CLI clients and voice sessions submit schedule changes through the host. Commit the schedule revision and an instruction to refresh its trigger together in host SQLite. Wake the worker after commit. Use stable trigger IDs and replace existing registrations on edits.

The worker alone manages the SQLite job store in a separate scheduler-owned table. Register only trusted callbacks with opaque IDs and revisions. On startup, reconcile pending changes and rebuild missing triggers from host schedules before resuming dispatch. Run a bounded reconciliation job for missed wake-ups. A stale trigger cannot authorize delivery.

A saved schedule survives shutdown. The machine or a separate authorized delivery service must be running to send an alert. Fixed reminders require no model call.

1. Give each recurring occurrence a unique key scoped by user, job, schedule revision and intended instant. Keep local recurrence rules and time zone. Define how skipped or repeated local times behave. Track each delivery channel separately.
2. Atomically claim one due, eligible occurrence by ID and expected state. Record worker ID, lease expiry and a monotonically increasing claim generation. Reject stale worker transitions. Renew long claims. An expired lease permits reclaim only before a dispatch attempt.
3. Before dispatch, check the lease, current job revision, consent, quiet hours, expiry, budget and cancellation. Commit a dispatch attempt with a stable operation ID. Route fixed notifications through the same executor as other writes.
4. Track scheduled, claimed, dispatching, provider accepted, delivered, failed, blocked and unknown separately. Provider acceptance is not proof the user received or read the alert. Record delivery only with sufficient evidence.
5. Reconcile interrupted attempts through provider lookup. When lookup and deduplication are unavailable, preserve unknown and surface it for review. A local unique key prevents duplicate local records. It cannot guarantee exactly-once delivery to an external service.
6. Summarize eligible missed work after downtime. Avoid a burst of expired alerts. For optional AI routines, run a deterministic eligibility check first. Skip ineligible jobs without invoking a model. On gate errors fail closed. Manual invocation still requires authorization.

Use Apprise behind the notification adapter. Send to one approved destination per attempt so the ledger can distinguish a partial failure. Keep blocking calls off the event loop. Treat an ambiguous timeout as unknown. Never retry blindly or switch to a different channel without permission.

### Voice and session boundaries

**Native speech-to-speech is the call mode.** [LiveKit](https://docs.livekit.io/agents/models/realtime/) carries media and session events. The realtime model handles conversation. LangGraph handles delegated task reasoning. The host alone performs operations.

1. The host authenticates the participant and binds the room to a user and session. Obtain media consent separately from model disclosure, recording, retention and tool permissions. Keep long-lived keys on the host. Use a host-controlled provider connection for privileged contexts. Permit only a validated hang-up signal on the untrusted client media control channel. Send privileged events on an authenticated host channel.
2. Answer ordinary conversation directly. For work, send a bounded structured request to the authenticated host. Bind a stable request key to the finalized turn and persist it across reconnects. Partial transcripts cannot trigger actions. The speech model has no direct write tools.
3. Host checks identity and permitted data, routes once to Life Agent and returns a restricted outcome. Narrate progress and confirmed results only. Unknown outcomes stay unknown. Show exact approvals through a trusted authenticated channel for consequential actions. Room membership, a sound or a transcript alone cannot approve a write.
4. Barge-in stops audio playback. Explicit cancellation stops undispatched work and reconciles anything already dispatched. Cancelling a saved reminder is a separate operation. Disconnect stops media capture, preserves recorded commitments and permits text resume after authentication.
5. Run blocking work off the media event loop. Keep the MVP one-to-one. Shared rooms later need per-speaker authorization and audience checks before any result is spoken. Dictation via local STT is a separate optional input path.

Benchmark the intended GPT Live delegation path and local Haru-4B independently for supported audio, interruption, hardware, latency and data handling. Validate provider-specific control channels before deployment. Where a client sends media directly to a provider, a host text masker cannot intercept that audio. Disable such paths for restricted sessions.

### Privacy, fallback and diagnostics

- Apply the disclosure policy before a provider receives any content, including classifier inputs, embeddings, speech, transcripts, screenshots and tool results. Local-only stays local. If no permitted route exists, continue with local tools or explain the limitation.
- On transient capacity failures, filter configured fallbacks by authorized provider, data class, capability, context size, modality, tool schemas, deadline and cost. Recheck before each switch. Never route around a denial. Use the configured root limit with a ceiling of six fallback models across three provider families. Preserve the same operation ledger. Disclose a switch in session events.
- Minimize inputs before prompt construction. Sanitize before persistence, checkpoints, logs, traces, errors and output. Redact across streaming chunk boundaries. If safe output cannot be established, suppress it. Masking is a secondary safeguard.
- Correlate sanitized request, assignment, operation and attempt IDs. Measure model calls, token use, estimated spend, time to first text or audio, interruption latency, policy denials, duplicate suppression, unknown outcomes and worker lag. Enforce limits for turns, tool calls, tokens, spend, elapsed time and delegation depth at the root.

### Later integrations

Keep the [OpenMausBot patterns](openmausbot-patterns.md) as reference material. Introduce these after validating local execution.

- **Browser and computer.** Choose an isolated embedded Chromium view where the client supports it, an explicitly selected extension tab or a dedicated Playwright MCP profile. A PWA alone cannot supply a native browser host. Partition profiles by user, agent and account. Keep laptop control through a local authenticated bridge such as cua-driver. A VPS cannot directly use a laptop socket. Limit device, target, duration and actions. Provide revocation, stop and human handoff. Keep isolated VM or cloud desktop work separate.
- **Routing.** Resolve explicit mentions first. A classifier such as Workers AI, Jev or a local model may suggest an eligible responder using a minimized authorized input. On low confidence use the lead only if already allowed. Otherwise ask or stop. Never widen the audience or change permissions.
- **Hosting.** Keep the laptop as the first host. Consider a VPS for always-on jobs. Choose one scheduler authority during migration and fence the previous worker. Compare Telegram, ntfy and Web Push for consent, metadata, reliability and reconciliation. Keep alert content minimal. Verify changing prices, credits and provider limits separately.

## Failure modes and acceptance tests

| Test | Required result |
| --- | --- |
| Replay the same request through CLI and web | One operation per logical action. Reusing the key with changed intent fails. |
| Submit the same approval twice, edit arguments or revoke access while paused | One successful claim at most. Stale or unauthorized calls cannot dispatch. |
| Resume a graph after a provider write but before its checkpoint | Look up the original effect. No duplicate. Preserve unknown if evidence is missing. |
| Crash a worker before and after dispatch, then replay a trigger | Reclaim only the safe pre-dispatch case. One delivery with a deduplicating fake. No blind resend to an uncertain provider. |
| Disable the skill, calendar or dummy specialist | Native tasks still work. Unavailable calendar data stays unknown. Unfinished delegated work remains visible. |
| Delete a preference while paused and restore an old checkpoint | The removed preference stays unavailable. A previous task receipt survives. |
| Query another user's notes or a revoked share | No text, snippet, count or cached model context leaks across scopes. |
| Local model rate-limited, cloud fallback configured | Local-only request remains local. No cloud call or silent policy change. |
| Split a synthetic secret across chunks | No exposure in traces, stored context, provider requests or rendered output. |
| Disconnect voice during dispatch | Stop audio, obtain the outcome through the original operation ID and resume by text. |
| End a session after registering a reminder | Worker still runs. Registration and actual delivery remain distinguishable. |

## Growing to multiple agents later

Register a specialist with its own identity, private memory scope and explicit grants. A Finance Agent can analyze permitted ledger rows while Life Agent records expenses. Give each write one owner. Shared facts expose the minimum useful information, such as a busy interval without private calendar details.

For a delegated assignment store root, parent, requester, assignee, scope ceiling, budget and status together with an append-only event in one transaction. Recheck current grants on every execution. No child inherits authority merely from its parent. Reconcile existing children and operations before resuming after a crash. An incomplete activity log cannot prove no effect happened. Require review when the outcome is uncertain. Bound repeated failures, continuation count and depth across the whole assignment tree.

## Open decisions (remaining)

1. **Web UI implementation:** Build a small custom React/Vite app inspired by `reference/threebot/web/` vs. directly porting selected MIT components.
2. **Exact MVP push channel:** **Telegram bot** vs. **`ntfy`** (before adding PWA Web Push).
3. **Computer-use Linux/VM path (post-MVP):** When to add an isolated Local VM / cloud Linux desktop alongside `cua-driver` (especially for Ubuntu Wayland environments).
4. **Tool scaling (post-MVP):** Whether/when to wrap large MCP servers with a Python equivalent of Cloudflare's **Code Mode** (`search()` + `execute()`), keeping permission enforcement outside the sandbox.
5. **Autonomy defaults & licensing:** Exact Level 3 (automatic) vs. Level 2 (ask first) actions, repo license, and whether research is a shared skill or specialist agent.

## Next action

Follow [MVP Step 1](../01-foundation/mvp.md#build-order). Start with pytest, Pydantic v2 contracts, SQLite via SQLAlchemy Core and Alembic, host policy and ledger, a CLI, a minimal LangGraph workflow with a scripted model and one task adapter. Prove restart, denied-write and replay behavior before adding the skill, worker, FastAPI UI or voice integration. Keep browser control, external vault, classifier routing, multi-agent rooms and the real Mem0 adapter out of this first step. Use a fake for memory contract tests, then validate Mem0 with synthetic data before enabling personal memory.

### Voice messages and optional playback

[ADR-005](../decisions/ADR-005-voice-messages-and-playback.md) adds local voice messages alongside the accepted LiveKit speech-to-speech calls. The speech subprocess handles only STT/TTS; transcripts return to the ordinary text request path. Optional Listen playback never executes tools. Model caching, Python isolation, resource limits and privacy controls are described in the decision and [setup guide](../08-engineering/development.md#local-voice-messages-and-optional-playback). Real inference remains pending environment setup and benchmarks.
