# Changelog

Notable changes to Agent Platform are listed newest first. Changes stay under Unreleased until a version is published.

## Unreleased

### Added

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
