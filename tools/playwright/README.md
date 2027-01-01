# Local Playwright browser testing tool

Isolated browser test environment kept separate from the main app `.venv` and `frontend/node_modules`.

## Setup

```bash
uv sync --project tools/playwright
PLAYWRIGHT_BROWSERS_PATH=/home/avinash/projects/agent-platform/.local/ms-playwright \
  tools/playwright/.venv/bin/playwright install chromium
```

The Chromium binary lives under `.local/ms-playwright/` (gitignored).

## Run the 8-scenario conversation browser check

This runs against a temporary SQLite database, a synthetic user, and a deterministic fake model. It does **not** touch `.local/data/host.db`, call paid APIs, or send real notifications.

```bash
PLAYWRIGHT_BROWSERS_PATH=/home/avinash/projects/agent-platform/.local/ms-playwright \
  tools/playwright/.venv/bin/python tools/playwright/verify_conversation_flows.py
```

Note: This verifies real browser UI state, persistence, idempotency, race guards, and prompt-context delivery end to end, **not** live Gemini phrasing or real Google Calendar OAuth responses.
