# Run the Phase 1B CLI

This guide covers [issue #75](https://github.com/avinashboruah/agent-platform/issues/75). The CLI supports help, version and request previews. It does not store tasks or contact a provider.

## Clean checkout

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git. Use Python 3.14. The first sync may download Python and the locked packages. Start in an empty parent directory with access to the repository.

```sh
git clone https://github.com/avinashboruah/agent-platform.git
cd agent-platform
uv python install 3.14
uv lock --check
uv sync --locked
```

For a pull request, check out its branch before syncing. Run commands from the repository root. The local environment is `.venv/`. The smoke tests need no application credentials, configuration files, sibling repositories or personal data.

## Verify the setup

```sh
uv run --locked python -m agent_platform --help
uv run --locked python -m agent_platform --version
uv run --locked pytest -q
uv run --locked ruff format --check agent_platform
uv run --locked ruff check agent_platform
uv run --locked pyright
```

Expect CLI usage, the package version, passing smoke and contract tests and no lint or type errors. The CLI and tests can run offline after setup. Pyright also needs a working Node.js runtime. Install Node.js ahead of time for an offline check.

## Preview a request

```sh
uv run --locked python -m agent_platform request --text "Start the job application" --request-key demo-1 --timezone Asia/Kolkata
```

The default mode is `preview`. Expect exit code 0, one proposal and no receipts. A completed preview leaves storage untouched. Add `--mode execute` to exercise the blocked path. It returns exit code 1, a failed result and a blocked receipt. Invalid request fields produce an error with a request ID. Reusing a key with changed content will require the Phase 1C ledger.

## Decisions and limits

- Commit `.python-version`, `pyproject.toml` and `uv.lock`. A locked sync rejects a stale lockfile. Review dependency changes before updating it.
- The Python 3.14 minor pin keeps contributors on the same minor version. Patch versions can vary. The first verification used Linux x86-64 and Python 3.14.4. Other platforms still need testing.
- Keep local data and secrets out of commits. The optional local hooks require pre-commit and Gitleaks. Inspect [the hooks](../../.pre-commit-config.yaml) before enabling them with `pre-commit install`.
- The [CI workflow](../../.github/workflows/ci.yml) also checks for leaked secrets and audits dependencies. Local smoke tests do not establish the results of these checks.
