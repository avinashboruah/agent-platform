# Run the local Life Agent demo

This guide covers [issue #75](https://github.com/avinashboruah/agent-platform/issues/75). The CLI supports stateless previews and a persistent local task flow. The demo uses a scripted model, local SQLite and explicit approval. It needs no provider credentials.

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

## Run and approve a local task

Create a temporary private folder for the demo. The folder contains local tasks and checkpoints. Do not point it at shared or production data.

```sh
DEMO_DIR=$(mktemp -d)
uv run --locked python -m agent_platform run --data-dir "$DEMO_DIR" --text "Start the job application" --request-key demo-1 --timezone Asia/Kolkata
```

The first result is `awaiting_approval`. Replace `apr_replace_with_id` with the `approval_id` from the first result. Use its revision number, shown as 1 in this example, then approve explicitly.

```sh
uv run --locked python -m agent_platform approve --data-dir "$DEMO_DIR" --approval-id apr_replace_with_id --revision 1 --decision approve
uv run --locked python -m agent_platform tasks --data-dir "$DEMO_DIR"
```

Repeat the original `run` command with the same request key. The result should set `replayed` to true and the task list should still contain one entry. `approve --decision decline` exercises the denied path. Use a fresh temporary folder to repeat the demo from the start.

## Decisions and limits

- Commit `.python-version`, `pyproject.toml` and `uv.lock`. A locked sync rejects a stale lockfile. Review dependency changes before updating it.
- The Python 3.14 minor pin keeps contributors on the same minor version. Patch versions can vary. The first verification used Linux x86-64 and Python 3.14.4. Other platforms still need testing.
- Keep local data and secrets out of commits. The optional local hooks require pre-commit and Gitleaks. Inspect [the hooks](../../.pre-commit-config.yaml) before enabling them with `pre-commit install`.
- The [CI workflow](../../.github/workflows/ci.yml) also checks for leaked secrets and audits dependencies. Local smoke tests do not establish the results of these checks.


## Connect Google Calendar locally

The Tools tab uses a Google **Web application** OAuth client. The older desktop client in `.local/google_credentials.json` belongs to the standalone flow and cannot substitute for this setup. A Gemini API key is also separate from account authorization.

1. Open your project in [Google Cloud Console](https://console.cloud.google.com/). Enable the Google Calendar API in the API Library.
2. Configure the Google Auth Platform consent screen (branding and audience). For an external app in Testing, add your Google account as a test user. Configure Calendar permissions under Data Access as needed. The current adapter requests `openid`, `email`, `https://www.googleapis.com/auth/calendar.readonly` and `https://www.googleapis.com/auth/calendar.events`.
3. In Clients, create an OAuth client with type **Web application**. Add this exact authorized redirect URI:

   ```text
   http://127.0.0.1:8000/api/connections/google/callback
   ```

4. Copy the client ID and client secret into `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET` in your private repository-root `.env`. Do not paste secrets into chat or commit them. Set `GOOGLE_OAUTH_REDIRECT_URI` to the URI above.
5. Set `AGENT_PLATFORM_CONNECTION_ACTIVE_KEY_ID=local-v1` and `AGENT_PLATFORM_CONNECTION_KEYS_JSON` to a JSON object mapping `local-v1` to a base64-encoded random 32-byte key. This workspace's initial setup generated that key privately in `.env`. Keep it stable across restarts; losing it prevents reading stored connections. For a new checkout, generate it locally with Python's `secrets.token_bytes(32)` and `base64.b64encode`, and save it directly to your private configuration. Production requires deployment secret management.
6. Restart the backend from the repository root:

   ```sh
   uv run --locked python -m agent_platform serve --port 8000
   ```

7. Open `http://127.0.0.1:8000`, sign in to Agent Platform, then choose **Tools → Google Calendar → Connect**. Use the same hostname throughout; switching between `localhost` and `127.0.0.1` loses the browser session required by the callback. If running Vite on port 5173, start the backend with `--allowed-origin http://127.0.0.1:5173` and use that hostname for both frontend and callback.
8. Approve Google consent. Tools should show your connected account; Calendar should read that account's events. Calendar writes remain disabled pending host approval and retry protection.

A redirect mismatch means the configured URI differs from the Google client registration. An access-denied message may mean your account is missing from the app's test users. If the host still says unconfigured, check startup diagnostics and that all five settings are populated, then restart. `.env` is loaded by the CLI; other server launch methods must explicitly supply the environment.

Reference: [Google's web-server OAuth setup](https://developers.google.com/identity/protocols/oauth2/web-server).


## Connect additional Google Workspace services

The same Google account now supports separate Calendar, Gmail, Drive, Docs, Sheets and Tasks cards in Tools. The callback URL stays `http://127.0.0.1:8000/api/connections/google/callback`. Keep the same client ID, client secret and credential encryption keys.

For the selected service, enable its API and MCP service in the same Cloud project as the OAuth client. In Google Auth Platform, select **Use this client for an AI-powered agent**. Add the relevant read scopes under Data Access if needed. For example, Gmail needs `gmail.googleapis.com`, `gmailmcp.googleapis.com` and `https://www.googleapis.com/auth/gmail.readonly`. Calendar uses `calendar-json.googleapis.com` and `calendarmcp.googleapis.com`. Drive, Docs and Sheets each need their product API and companion MCP service; Tasks needs `tasksmcp.googleapis.com` without a separate Tasks API. Confirm project requirements in [Google's setup guide](https://developers.google.com/workspace/guides/configure-mcp-servers).

Restart the host to apply migration `0007_workspace_services`. Existing Calendar consent remains encrypted and usable. Its card starts unverified: click Connect to verify it through MCP. If permissions are already present, this verifies discovery without another sign-in. Otherwise Google asks for the additional scopes. Always choose the existing linked Google account; disconnect the whole account before switching accounts.

A green connected card means consent, local enablement and MCP discovery succeeded. A failed MCP probe leaves the card unverified, with a setup/retry message; successful Google sign-in alone cannot turn it green. Verify connection can recheck a connected card. Disconnect on a card disables that service locally. Disconnect Google account revokes the shared grant and disables all Google cards.

Only read tools are enabled in this rollout. Google's limited self mode can omit approval-protected content. Writes and protected reads need the future Google approval UI integration. Hosted Calendar reads use MCP; the standalone Calendar CLI remains on its existing local adapter. The host exposes authorized read tools at `POST /api/mcp/connectors/{connector_id}/read/{tool_name}` with a JSON object of arguments; the agent workflow has not yet been extended to choose these new tools automatically.

Offline regression checks:

```sh
uv run --locked pytest -q agent_platform/tests/unit/test_workspace_mcp.py agent_platform/tests/unit/test_google_calendar_connections.py agent_platform/tests/unit/test_google_calendar_mcp.py agent_platform/tests/integration/test_storage_backup.py
```

Live acceptance: enable the required services in Google Cloud, connect Calendar and Gmail separately, verify the displayed account, inspect Calendar events, disable Gmail and verify Calendar remains enabled, then revoke the whole account. Check a missing service, denied consent and a second app user. Automated fake-service tests do not establish that a live project or account policy permits access.

## Local voice messages and optional playback

Chat now has two controls: the **microphone** records a voice message and the **phone** starts a LiveKit call. Voice messages use local STT; Listen on an assistant reply optionally uses local TTS. Playback is off until clicked. These controls are independent of LiveKit configuration.

The local speech worker has its own uv environment because Kokoro 0.9.4 requires Python below 3.14. Keep the main application on Python 3.14. Run commands from the repository root:

1. Install `espeak-ng` with your operating system package manager. On Debian/Ubuntu the command is `sudo apt install espeak-ng`; run it yourself if administrator permission is required. This is a prerequisite for pronunciation support.
2. Create the isolated CPU speech environment:

   ```sh
   UV_PYTHON_INSTALL_DIR="$PWD/.local/python" UV_CACHE_DIR="$PWD/.local/uv-cache" uv sync --project tools/speech-worker --python 3.12
   ```

   The first run needs network access for Python and libraries. It creates `tools/speech-worker/uv.lock`; review and commit that lockfile once resolution succeeds. Subsequent deployments should use `uv sync --locked --project tools/speech-worker`. This session could not produce the lockfile because Python download DNS resolution failed; the proposed inference dependencies have not been installed or resolved here. CPU-only PyTorch is explicitly selected in the worker project.

3. Download the models and pronunciation resources explicitly:

   ```sh
   tools/speech-worker/.venv/bin/python -m agent_platform.adapters.speech.worker prepare --cache .local/speech-models
   ```

   Expect roughly 0.8–0.9 GB for Whisper small and Kokoro weights plus the selected voice; Python libraries, pronunciation resources and caches require additional disk space. The ready marker is written only after both engines load and pass a synthetic speech round trip. Files are cached below `.local/speech-models/`, which Git ignores. Serving is offline and does not download missing assets. Preparation records a synthetic smoke-test timing; it does not replace real-user accuracy, latency and memory benchmarks.

4. Restart the ordinary backend and refresh the app. Default paths need no `.env` edits. Custom installations may set `AGENT_PLATFORM_SPEECH_PYTHON` to the worker's Python executable and `AGENT_PLATFORM_SPEECH_CACHE` to the model cache directory. Use absolute paths for custom deployments. Keep the cache accessible to the host and worker account.
5. Click the microphone, record a short English request, and press **Send**. Recording stops immediately, transcription runs, and the transcript follows the existing Preview/Execute setting. **Stop & review** instead fills the composer without sending; edit it and send normally. Cancel discards a pending recording or transcription. The microphone requires browser permission and HTTPS or a local origin.
6. Click **Listen** on an assistant reply to generate and play Kokoro audio. Click Stop to cancel generation/playback. No audio is generated just because a reply arrived. Replies over 2000 characters cannot be played in this first version.

Limits: 60 seconds and 5 MB per voice message; one inference job per host; 120-second worker deadline; at most 120 seconds of output. The worker loads models lazily, so the first request is slower. The host keeps the worker warm for subsequent jobs, kills it on timeout/cancel, and closes it on shutdown. A busy worker returns a retry message rather than storing a queue of private recordings.

Audio exists in memory during processing and is not written to persistent recording files. TTS responses are marked no-store; the frontend releases their Blob URLs. Transcripts submitted to the agent follow the same configured privacy policy as typed messages, including any explicitly enabled cloud task model. This subprocess is a resource/isolation boundary, not an OS sandbox or a production multi-tenant inference service.

Checks without models:

```sh
uv run --locked pytest -q agent_platform/tests/unit/test_speech.py
uv run --locked python -m agent_platform.adapters.speech.worker --help
```

Real acceptance after setup: transcribe several English recordings, confirm Stop & review never creates a task, verify Send respects Preview/Execute, test silent/corrupt/overlong audio, cancel during transcription, play and stop replies, navigate away during recording, and use Live call separately. Measure cold/warm delay and RAM. Test Chrome/Firefox and Safari recording formats. Check that a missing worker leaves text chat working. The current implementation has no real-model or browser-microphone benchmark yet.
