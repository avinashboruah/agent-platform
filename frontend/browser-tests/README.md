# Conversation browser regressions

These tests drive the real React app with synthetic, intercepted HTTP responses.
They cover conversation switching, late replies, Save retry identity across reload,
delete/temporary chat controls and hidden-tab polling. They complement the Python
host/executor tests; they do not prove a live Gemini or Google Calendar integration.

From `frontend`, on a machine with registry access and browser support:

```sh
npm ci
npm install --no-save --package-lock=false @playwright/test
npx playwright install chromium
npx playwright test --config browser-tests/playwright.config.ts
```

The install is an optional local test tool; it does not change the application's
runtime dependencies or lockfile. The config starts a dedicated Vite server on
127.0.0.1:4173 and refuses to reuse an existing server. No real backend, API keys,
calendar, personal database or paid calls are used. Traces may contain synthetic
chat content; inspect them locally.

Status on 2026-12-29: authored, not executed in the restricted environment.
Playwright is absent, registry access failed with EAI_AGAIN, and opening a TCP socket
failed with PermissionError. Run these checks before claiming browser acceptance.
