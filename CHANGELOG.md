# Changelog

Notable changes to Agent Platform are listed newest first. Changes stay under Unreleased until a version is published.

## Unreleased

### Added

- Shared, scoped MCP read access for agent planning across Workspace and
  host-configured stdio tools. Tools now separates connection state from explicit
  agent read grants and reports unavailable writes/model support. Added bounded
  schema discovery/read steps, live argument checks, revocation checks, sanitized
  metrics and durable external-source provenance (migration 0016). See
  [MCP wiring](docs/08-engineering/mcp-agent-wiring.md).

- Bounded, dated Calendar read metadata now follows its saved conversation turn
  (migration 0015), preserving earlier host observations even when the assistant
  omitted them. No event content is stored in that field. Deletion, privacy and
  existing context limits apply; historical reads never imply live availability.
  Strengthened general task-selection/continuation guidance and synthetic review
  cases. See [ADR-013](docs/decisions/ADR-013-historical-calendar-evidence.md).

- Saved curated personality and tone per user/agent (migration 0013), passed to
  both chat-model phases. Split prompt responsibilities into bounded sections.
  Added cooperative planning limits, privacy-safe memory recall timings and
  follow-up/personality regression coverage. Offline reply review now has twelve
  synthetic cases; live reply quality remains unverified. See
  [ADR-012](docs/decisions/ADR-012-curated-personality-and-planning-limits.md).

- Repaired memory SDK scoping, privacy, expiry, concurrency and restart handling;
  moved memory API work off the event loop and report the actual backend mode.
  Installed skills now persist verified guidance snapshots in the agent's catalog
  (migration 0012), with administrator pins and per-user enablement preserved.
  Added real offline Mem0/Qdrant, API, restart and trust regression checks.

- Privacy-safe phase timings and timeout/HTTP-status diagnostics for routing,
  initial planning, calendar reads and final planning. Added a bounded synthetic
  comparison runner; live verification was blocked by connection failure in the
  development environment. Provider timeout/retry defaults remain unchanged.

- Restricted the model's final-answer schema to replies/tasks/reminders, removing
  the calendar-read field after the allowed read or when no reader is available.
  Added schema-aware regression coverage for both paths.

- Bounded model-directed calendar context reads replace keyword-based selection.
  The host validates one requested day; only the final draft can propose writes.
  Read requests use at most two planning calls. Live selection quality remains
  unverified; see [ADR-010](docs/decisions/ADR-010-bounded-calendar-context.md).

- Offline synthetic reply-evaluation baseline with ten conversation cases, real
  context/adapter probes and ungraded answer-review criteria. Reports distinguish
  missing context from answer quality; no provider calls or personal data are used.
  See [evaluation instructions](agent_platform/evaluation/README.md).

- Optional five-question personal setup and an editable Your profile page, with
  private drafts, review, skipping and clearing. Confirmed answers reach new
  Life Agent host requests; goals and routines link to existing records.
  Check-in preferences do not enable delivery. See [ADR-008](docs/decisions/ADR-008-personal-context-and-daily-guidance.md).

- Connected reminder notifications to the server lifecycle with APScheduler and
  optional Apprise delivery. Added owner-scoped recovery, a single-worker lock,
  automatic permission seeding that preserves denials, and visible delivery status.

- **Phase 1C** — Added SQLite task storage, migrations, backup and restore, owner-scoped operations, approval checks and receipts. Replaying an approved request returns the saved result. Reusing its key for a different task raises a conflict.
- **Phase 1D** — Added a local LangGraph workflow and scripted model. The CLI can approve or decline a task and resume after restarting. A replay returns the existing receipt without creating another task.

- **Phase 1B** — The CLI can [task preview](docs/08-engineering/development.md#run-a-local-task). The `request` command returns a proposal by default and cannot save tasks. [PR #92](https://github.com/avinashboruah/agent-platform/pull/92)
- Added versioned request, proposal, receipt, result and event contracts. The host supplies identity and account details. Tests compare standalone and simulated hosted previews. [PR #92](https://github.com/avinashboruah/agent-platform/pull/92)
- **Phase 1A** — Added CLI help and version commands, a [locked uv setup](docs/08-engineering/development.md), offline smoke tests and automated checks for formatting, types, secrets and dependency vulnerabilities. [PR #91](https://github.com/avinashboruah/agent-platform/pull/91)
- Added the [implementation plan](docs/08-engineering/implementation-plan.md) and [development skills](tools/dev-skills/README.md). [PR #91](https://github.com/avinashboruah/agent-platform/pull/91)
- Documented the [problems Life Agent should solve](docs/01-foundation/purpose.md), the [MVP](docs/01-foundation/mvp.md) and the [architecture v1.0 baseline](docs/02-architecture/system-architecture.md). [PR #89](https://github.com/avinashboruah/agent-platform/pull/89) and [PR #90](https://github.com/avinashboruah/agent-platform/pull/90)

### Fixed

- Simplified next-task advice: removed phrase matching, forced priority fallback,
  reply templates and the unused recommendation output field. Replies remain
  model-authored with separate ID-bearing task records and concise grounding
  guidance. Unknown duration is noted once in task context. Existing permission
  and write checks remain authoritative. Daily Planning updated to 1.0.3;
  synthetic transport/context tests pass, while live answer quality requires evaluation.

- Fixed Google Calendar empty-day reads failing as `calendar_unavailable` when
  Workspace MCP omits the `events` key on a valid metadata envelope (while still
  rejecting malformed or error responses). Kept verified tool bindings intact on
  transient MCP read errors (clearing only on `WorkspaceBindingChangedError`),
  distinguished `invalidated` vs `disconnected` Calendar status in chat context,
  and raised chat's bounded Calendar timeout from `3.0s` to `8.0s` after
  measuring `1.89s–2.06s` live MCP reads.
- Showed **Already saved** instead of **Added** on replayed task suggestion saves
  while keeping stable request keys and zero duplicate writes; tracked pending
  sends per conversation so sending in one chat does not block another; cleared
  chat-scoped save notices when switching chats; checked auth once via
  `api.getMeta()` before private startup requests (reducing cold-load `401`s
  from `12` to `1`); preserved, validated and deduplicated direct
  `ModelPlan.suggested_tasks`/`suggested_reminders` alongside downgraded
  proposals without auto-execution; and renamed the switcher label to
  **Chat conversation** for unambiguous accessibility/browser selection.
  Verified with `pytest` (`229 passed`), Ruff, Pyright (`0` errors), frontend
  build (`3.15s`), Playwright (`9/9 passed` in `tools/playwright/`), and read-only
  live Calendar reads (`2026-12-29` `1` event, `2027-01-05` `0` events).

- Hardened task mutations through host permissions, account checks and receipts;
  prevented chat refresh/late-response mixups and unstable suggestion save keys;
  fenced stale conversation workers; excluded local-only history from cloud
  context; corrected calendar date fallback; added scheduled chat expiry; and
  made fallback routing metrics and unknown SDK retries explicit. Added synthetic
  regression tests and a browser suite awaiting execution in a browser-capable host.

- Shortened Life Agent's main prompt and removed forced schedules and closing
  offers from the main prompt and Daily Planning skill. Guidance now calls for
  a concrete next step from known work, or one focused question when details
  are missing. Host execution and permission checks remain authoritative.

- Include packaged timezone data so valid browser aliases such as
  `Asia/Calcutta` work on hosts with incomplete system timezone files.

- Prevent duplicate reminder creation across chat and Plans, including concurrent
  requests. Added stable daily identity, replay keys, explicit conflict/duplicate
  responses, migration backups and history-preserving legacy duplicate cleanup.

The [Phase 1B review](https://github.com/avinashboruah/agent-platform/pull/92) identified four issues.

- Oversized serialized proposals now return a safe error with a request ID instead of a traceback.
- Blocked execution now exits with code 1 so scripts can detect failure.
- Identifiers ending in a newline are rejected.
- Verified receipts require nonblank evidence type, target and resource version.
