# Changelog

Notable changes to Agent Platform are listed newest first. Changes stay under Unreleased until a version is published.

## Unreleased

### Added

- **Phase 1C** — Added SQLite task storage, migrations, backup and restore, owner-scoped operations, approval checks and receipts. Replaying an approved request returns the saved result. Reusing its key for a different task raises a conflict.
- **Phase 1D** — Added a local LangGraph workflow and scripted model. The CLI can approve or decline a task and resume after restarting. A replay returns the existing receipt without creating another task.

- **Phase 1B** — The CLI can [task preview](docs/08-engineering/development.md#run-a-local-task). The `request` command returns a proposal by default and cannot save tasks. [PR #92](https://github.com/avinashboruah/agent-platform/pull/92)
- Added versioned request, proposal, receipt, result and event contracts. The host supplies identity and account details. Tests compare standalone and simulated hosted previews. [PR #92](https://github.com/avinashboruah/agent-platform/pull/92)
- **Phase 1A** — Added CLI help and version commands, a [locked uv setup](docs/08-engineering/development.md), offline smoke tests and automated checks for formatting, types, secrets and dependency vulnerabilities. [PR #91](https://github.com/avinashboruah/agent-platform/pull/91)
- Added the [implementation plan](docs/08-engineering/implementation-plan.md) and [development skills](tools/dev-skills/README.md). [PR #91](https://github.com/avinashboruah/agent-platform/pull/91)
- Documented the [problems Life Agent should solve](docs/01-foundation/purpose.md), the [MVP](docs/01-foundation/mvp.md) and the [architecture v1.0 baseline](docs/02-architecture/system-architecture.md). [PR #89](https://github.com/avinashboruah/agent-platform/pull/89) and [PR #90](https://github.com/avinashboruah/agent-platform/pull/90)

### Fixed

The [Phase 1B review](https://github.com/avinashboruah/agent-platform/pull/92) identified four issues.

- Oversized serialized proposals now return a safe error with a request ID instead of a traceback.
- Blocked execution now exits with code 1 so scripts can detect failure.
- Identifiers ending in a newline are rejected.
- Verified receipts require nonblank evidence type, target and resource version.
