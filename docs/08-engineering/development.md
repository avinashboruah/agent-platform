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

Speaches is a reference for improving our own worker, not a runtime dependency.
See [the research notes](speaches-reuse.md) for candidate improvements.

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


## Reminder notifications

The normal `serve` command now starts the reminder delivery worker when a local
notification destination is configured. Closing Chat or the browser does not
stop it. The backend process and laptop/server must stay running and awake.

1. Install the optional notification dependencies:

   ```sh
   uv sync --locked --extra notifications
   ```

   Include the other extras you normally use in the same command, such as
   `--extra voice`, `--extra google` or `--extra memory`; uv sync can remove
   extras omitted from its selection. No new core dependencies are needed.

2. Configure one private destination. Put its Apprise URL in `APPRISE_URL` in
   the ignored `.env`, or store it under keyring service `agent-platform`,
   username `apprise:apprise`. Never paste the destination URL into chat, an
   issue, a screenshot or a public log. An explicit environment URL takes
   priority over keyring for local serve.

   Configuring this destination opts the local account into automatic delivery
   of its authorized reminders. Missing, locked or invalid configuration is
   reported with a safe status. Typed chat and saved reminders still work.
   A missing `notifications.send` grant is seeded for that local owner only;
   an existing deny or approval requirement is preserved. Missing local task
   and reminder creation defaults are also backfilled without overwriting choices.

3. Restart your usual `serve` command. Startup prints only a safe setup status,
   such as `Notifications: configured`, never the destination. Settings shows
   whether the running worker serves your account. Only one notification worker
   may own this data directory. The current lock implementation requires Unix.

4. Create a **new** reminder a few minutes ahead, either through Chat or Plans.
   Chat creation uses the ordinary host executor; the Plans form checks the
   current creation permission in its write transaction. A creation needing
   approval must use Chat. Both entry points store `channel="apprise"`.
   Old `fake` channel records remain test records and are never silently sent;
   recreate any real reminder previously saved on that test channel.

5. Watch its status in Plans, which refreshes every 15 seconds. `scheduled`
   means saved, `accepted` means the provider accepted the send, and `delivered`
   requires actual delivery evidence. Apprise reports acceptance, not proof that
   your device displayed it. Failure, permission blocks, uncertain delivery and
   missing setup have distinct labels. A saved reminder is not a sent notification.

### Recovery and operating limits

APScheduler owns wake-ups in `scheduler.db`. `host.db` remains the authority.
Persisted jobs contain opaque identifiers, not reminder text or credentials.
The worker starts paused, discards rebuildable old callbacks, reconciles host
records, rebuilds timers and resumes. It also discovers newly saved schedules
within 15 seconds. DB and provider work run outside the async event loop.

The worker only serves the configured local tenant/user/account/agent. It checks
permissions, cancellation, expiry, quiet hours and schedule revision before
sending. It recovers expired claims made before a send. A send interrupted after
starting becomes `unknown`; it is never blindly replayed. This favors avoiding
duplicates over promising delivery after an ambiguous provider timeout.

Unsent occurrences older than 15 minutes are marked missed instead of firing
an old alert burst. Missed states are visible in Plans; no external missed-summary
notification is promised. Recent due reminders can send after restart. Daily
reminders advance after terminal outcomes, including skipped/missed occurrences,
and repair a crash between saving an outcome and creating the next occurrence.
Old skipped days are not replayed as notifications. Shutdown waits for in-flight
provider work and its state record before releasing scheduler ownership.

This is a single-user local delivery setup. A global `APPRISE_URL` must not become
a shared destination for unrelated hosted users. Hosted destinations, per-user
notification settings, browser push and device-delivery acknowledgments require
separate work. The existing permission table can disable sending immediately;
no new settings UI for those grants is claimed here.

### Verify the workflow

```sh
uv run --locked pytest -q agent_platform/tests/integration/test_notification_workflow.py agent_platform/tests/integration/test_scheduler_reminders.py agent_platform/tests/unit/test_apprise_adapter.py
```

These tests use synthetic data and fake destinations. They cover actual APScheduler
wake events, lifecycle wiring, Chat/Plans creation, permission denials, restart,
expired claims, uncertain sends, cancelled reminders, daily rollover and owner
isolation. The async API harness includes a test-only heartbeat for environments
that restrict thread-to-event-loop wakeups; it does not change the server runtime.

For real acceptance, create a reminder a few minutes ahead, close Chat and verify
one device notification. Repeat with a restart before its due time. Cancel another
before its due time and verify no notification. Test provider failure, then check
that `unknown` is not resent on restart. Do not claim real-device delivery from
a fake-provider test or the `accepted` status alone.

Verification on 2026-12-28: 53 focused tests passed across notification workflow,
scheduler, Apprise, permissions, task replay, speech, LiveKit and CLI checks.
Repository Ruff lint/format, Pyright, frontend production build and Git whitespace
checks passed. Local destination validation returned `configured` without sending.
The existing Step 7 demo using synchronous TestClient stalled in this environment;
the broader run containing it timed out after 45 seconds, so full-suite success is
not claimed. Real-device delivery has not been tested by this change.


## Reminder creation and duplicate prevention

See [ADR-007](../decisions/ADR-007-reminder-creation-identity.md) for the accepted
identity, permissions and migration rules.

Both Chat and Plans now use host operations, permission checks, the single
executor and read-back receipts. Direct `POST /api/reminders` clients must send
`request_key` with the reminder fields. Create that key once per action and keep
it during network retries. The response includes `operation_id`, `replayed`,
`duplicate` and an honest message. Reusing a key with different arguments returns
409. Changing meaningful settings on an occupied identity also returns 409;
it does not silently overwrite the existing reminder.

A repeated title/time with equivalent settings returns the existing reminder.
One-time identities use an exact UTC instant. Daily identities use local clock
minute plus timezone, so moving the next occurrence forward cannot break the
unique index. New daily schedules require whole minutes. Repeating an existing
daily rule with a different start date reuses the series and reports its stored
next time. A snooze preserves that series' regular daily clock time.

Paused reminders reserve their identity too. Repeating failed or uncertain sends
does not create a fresh notification. To intentionally replace a reminder, cancel
it and submit a new action/key. A retry of its original operation still returns
its historical result. Different titles or times remain separate reminders;
similar wording does not trigger fuzzy matching.

### Apply upgrade 0009 safely

1. Stop the existing backend, including its notification worker. Do not start
   another worker against the same directory during the upgrade.
2. Start the backend normally. The migration runner saves a `0600` backup under
   the data directory's `backups/pre-upgrade-*.db` before a version change.
   Backups contain private user data; keep them local and manage retention.
3. The migration keeps one exact legacy copy, preferring an already-attempted
   delivery and otherwise the oldest. It cancels redundant copies and pending
   occurrences, records `duplicate_of` and preserves rows, receipts and past
   delivery evidence. It sends no notification. Differing settings/pause state
   cause a clear review error before schema changes, rather than silent merging.
4. The worker rebuilds timers from the resulting host records. Plans shows an
   archive note for cancelled duplicate copies. Already-sent alerts cannot be
   withdrawn from the receiving device by this cleanup.
5. Test one reminder through Chat, repeat it, then try Plans with the same title
   and time. Expect one active record and one notification. Try a different
   message/settings and verify that a conflict is shown. Repeat after restart.

A private-copy rehearsal of the local database on 2026-12-28 retained all four
reminder records and archived one duplicate. This rehearsal did not modify the
original database or send notifications. The new UI guards/build have automated
checks; a browser interaction trial remains part of live acceptance.


Creation-fix verification on 2026-12-28: 72 focused tests passed, including 18
identity/migration cases and existing notification, scheduler, permission, replay,
backup, speech, LiveKit and CLI checks. Ruff lint/format, Pyright and the frontend
production build passed. A full-suite attempt with a temporary selector heartbeat
advanced through API/graph/voice checks but stalled at the MCP stdio boundary;
full-suite success is not claimed. No application behavior or assertions were
patched by that temporary test runner, and it was not added to the repository.
The live worker was still running at handoff, so the original database remains
unchanged until backend restart. No live notifications were sent by these tests.

## Personal setup and editable profile

Restart the backend through its usual `serve` command after this change. Normal
startup upgrades `host.db` through migration `0010_personal_profiles`; the
existing upgrade backup mechanism still applies. Stop the old server before
upgrading so its notification worker releases the database worker lock. Run
`uv sync --locked --inexact` to install the locked timezone data dependency while
keeping optional packages already installed. No model download, Mem0 configuration
or new environment setting is required. Python uses packaged `tzdata` when system
timezone files are missing, including browser names such as `Asia/Calcutta`.

Open **Your profile** in the frontend. New users are offered optional setup.
Enter an optional name and check the detected time zone, then answer five short
questions about your situation, goals, usual day, obstacles and desired support.
Review before confirming. **Save and continue later** keeps unfinished answers out of
agent context. Return to Your profile to resume, edit, skip or clear.

Goals and routines are saved in their existing sections at confirmation. Removing
one from the profile does not delete that separate record. Clearing removes the
profile and its draft, not saved goals, routines, separate memories, historical
requests or database backups. Check-in choices are preferences only; this setup
does not schedule notifications or change tool permissions.

### Synthetic automated checks

```bash
uv run pytest -q agent_platform/tests/integration/test_personal_profile.py
cd frontend
npm run build
```

The profile tests exercise draft persistence, linked records, atomic saves,
revision conflicts, account separation, authentication/origin checks, clearing,
migration from 0009 and fresh context in a host-run Life Agent request. They use
synthetic identities and fake models, with no external writes.

### Browser and real-use acceptance still needed

1. Start setup, skip a question, go back and review; use keyboard navigation too.
2. Save a partial draft and reload. Resume it; the chat agent must not use its
   unconfirmed answers. Confirm, then check the readable overview and native
   goal/routine records.
3. Ask “What should I do now?” Change the main goal in Your profile and ask again
   with a new request. Check that the agent uses the correction. This verifies
   context, not full live-calendar planning.
4. Edit from two tabs. Save the first, then the second. The second must report a
   conflict and keep local answers until you choose to reload.
5. Clear the profile. Its overview must be empty; saved goals/routines remain.
   Verify an existing reminder still follows its normal permission/delivery path.
6. Try a second signed-in account and verify it cannot see the first profile.
7. Try the phone layout, a changing day, an unknown routine, a non-default time
   zone and an incomplete custom check-in preference. Check useful validation.

See [ADR-008](../decisions/ADR-008-personal-context-and-daily-guidance.md) for scope.
Full current-task/calendar-aware planning, automatic check-ins and native live
call personalization are subsequent work, not established by these tests.

### Natural guidance acceptance after prompt cleanup

The main chat prompt defines behavior and action intent. Schema limits,
validation, permissions, idempotency and write coordination remain backend-owned.
The Daily Planning skill contains planning steps without a compulsory reply
layout. Restart the backend to reload both the prompt and catalog skill version
1.0.1. No frontend build or database migration is needed for this cleanup.

The system prompt shrank from 2,264 to 1,385 characters. This is a character
measurement, not provider-reported token usage. Profile, memory, schema and
routing inputs remain additional context; exact token tracking is still open.

Use synthetic data for these model-quality checks. Fake model tests verify the
request/response plumbing and safety boundaries, not the quality of real replies.

| Request and supplied context | Expected behavior |
| --- | --- |
| “What should I do now? I have 45 minutes.” Only a broad project goal is known. | Ask which part is current or where work stopped. Do not invent project tasks or fill the answer with generic focus advice. |
| Same request with a known next task and a realistic estimate. | Suggest a concrete first step that fits. A clock range and closing offer are optional. |
| “Plan my afternoon” with supplied tasks, estimates and fixed commitments. | Use a timetable if helpful, preserve fixed duties, explain any shortfall and identify work that must wait. |
| “Help me plan” with no request to save work. | Provide advice; task/reminder proposal lists stay empty. |
| “Remind me at 9 tomorrow.” | Interpret the time using the supplied timezone/current time; propose a reminder and leave saving/verification to the host. |

Conversation history, bounded current-record retrieval and provider-reported usage
now have implementation and synthetic regression checks. Live reply quality and
provider metadata remain unverified. A shorter prompt cannot supply missing project context.

### Conversation reliability regression checks

For memory privacy/restart checks and trusted installed-skill routing, follow
[memory and skill verification](memory-and-skill-verification.md). Restart after
updating to apply the verified-package snapshot migration.

For model or calendar delays, follow
[request-stage timeout diagnostics](model-timeout-diagnostics.md). It explains
the phase timings, safe metadata endpoint and bounded synthetic comparison.

For saved next-task recommendations, run
`uv run --locked pytest -q agent_platform/tests/unit/test_task_recommendations.py agent_platform/tests/integration/test_phase_d_context.py`.
Task context keeps IDs, titles, priorities and next actions in separate records.
The context states once that canonical task duration estimates are unknown.
The shared chat adapter preserves the model's reply; it does not classify wording,
force the highest-priority task or replace advice with a template. Concise guidance
asks the model to use those records consistently, respect current needs and avoid
unsupported duration claims. There is no extra recommendation generation call or
unused recommendation field in the output schema. Permission, ownership and
verified-result checks at the action boundary remain unchanged.

The fake-provider tests verify context delivery, natural-reply preservation across
varied wording, a single invocation without a read and unchanged save proposals. They do not
prove that a live model reasons correctly or never mixes task details. Evaluate
these cases with the configured model separately:

| Situation | Expected behaviour |
| --- | --- |
| Two tasks with different next actions | Choose relevant work; keep its own details together. |
| A 45-minute budget without a task estimate | Avoid asserting that the whole task fits. |
| Current priority changes, fatigue or a request for rest | Adapt the advice; do not mechanically choose the largest priority number. |
| Missing next action | Ask a focused question or clearly propose a new step rather than calling it saved. |
| Calendar unavailable or a meeting coming up | Explain the actual evidence and limits without inventing free time. |

Restart the backend to load the updated adapter and bundled Daily Planning 1.0.3,
then repeat the real next-task question. No database migration is needed.

Calendar context now uses a bounded model-directed read rather than matching
words in the question. Run
`uv run --locked pytest -q agent_platform/tests/unit/test_calendar_context_read.py`
for the read protocol. The model may request one ISO day from the host; after
date/privacy/connection checks it receives the result and makes one final draft.
Intermediate task/reminder drafts are discarded. This adds one planning call
and its tokens when a read is requested; usage metrics record both calls.
Unrelated replies keep one planning call. See
[ADR-010](../decisions/ADR-010-bounded-calendar-context.md) for the trial boundaries.

After restarting the backend, compare “Help me decide what to work on” with
“What should I do now?”, then try “Help me plan January 5” followed by “Continue
planning that day.” Check the chosen date, calendar-read result, no unsolicited
writes and provider-reported usage. Test an unrelated question too: it should
not trigger a calendar read. These live checks remain to be run; scripted probe
success does not establish semantic selection or answer quality.

Run `uv run --locked pytest -q agent_platform/tests/integration/test_review_regressions.py`
for synthetic ownership, approval, retry, claim, privacy, date and retention checks.
These tests use temporary databases and fake services, never your personal host DB.
For ten controlled conversation cases, use the
[offline reply evaluation](../../agent_platform/evaluation/README.md). Its local
packet separates context delivery checks from answer-quality criteria; fake
responses are never graded as live-model quality.
Task deletion defaults to approval; a confirmation button does not bypass a denied
permission. Restart `serve` to apply missing default grants without replacing
existing user choices. No new schema migration or Python dependency is needed
for these review fixes.

See [browser regression setup](../../frontend/browser-tests/README.md) for the
synthetic UI workflow. Run it before claiming browser acceptance. This restricted
environment cannot install Playwright or open TCP sockets. Live cloud calls,
Calendar reads, latency benchmarks and a voluntary daily-use trial remain separate.
