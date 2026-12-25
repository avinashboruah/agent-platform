# Development Setup

| Field | Value |
| --- | --- |
| Status | Active baseline (Phase 1A) |
| Last updated | 2026-12-25 |
| Related issues | [#75](https://github.com/avinashboruah/agent-platform/issues/75) |
| Related docs | [Implementation plan](implementation-plan.md) · [Architecture](../02-architecture/system-architecture.md) |

See the [clean checkout guide](development.md) for the credential-free smoke test.

## Tested environment

- **uv:** `0.12.10`
- **Python:** `3.14.4` (minor version 3.14 pinned in `.python-version`, `requires-python = ">=3.14,<3.15"`)
- **OS:** Linux (`x86_64`)

Binary wheel resolution (`uv pip compile --python-version 3.14 --only-binary :all:`) succeeded on 2026-12-25 for:
`pytest==9.2.0`, `ruff==0.17.8`, `pyright==1.1.414`, `pydantic==2.14.4`, `sqlalchemy==2.1.10`, `alembic==1.20.1`, `langgraph==1.3.6`, `apscheduler==3.11.4`, `apprise==2.4.0`, `keyring==25.7.0`, `mem0ai==2.2.1`, `qdrant-client==1.21.0`, `livekit==1.4.0` (plus `langgraph-checkpoint-sqlite`).

*Runtime behavior and optional native packages (`faster-whisper`, local embedding models) remain untested until their respective steps.*

## First-time setup

```sh
uv sync --locked
```

## Repeatable verification checks

Run these offline once dependencies are synced:

```sh
uv lock --check
uv sync --locked
uv run --locked ruff format --check agent_platform
uv run --locked ruff check agent_platform
uv run --locked pyright
uv run --locked pytest -q
uv run --locked python -m agent_platform --help
```

`reference/` and `tools/` are excluded from Ruff, Pyright, and pytest paths.

## Optional local security tools

- Install `pre-commit` and `gitleaks` locally to run [.pre-commit-config.yaml](../../.pre-commit-config.yaml).
- Run `pip-audit` against exported locked requirements when online.
- Run Semgrep locally with reviewed rules as feature code grows (not yet bundled in CI).
