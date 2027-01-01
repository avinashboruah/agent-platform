# Find which request stage is slow

Status: implemented diagnostics; live Google comparison blocked in the development
environment on December 30, 2026. The earlier 504 cause remains unconfirmed.

The saved failed turn took about 24.26 seconds. Our model-call limit is 20 seconds.
That is a useful clue, not proof that a larger timeout fixes the problem.

## What the app records

Restart the backend to load the diagnostics. Reproduce the request once. While
signed in, open `/api/metrics/requests?limit=30` on the same app host. Match entries
by `request_id`; list results are newest first. The store is bounded and held in
memory, so inspect the entries before another restart.

| Phase | Meaning |
| --- | --- |
| `intent_routing` | Existing Google Decision skill/action-intent call |
| `skill_routing` | Model-based skill selection when used |
| `initial_planning` | First main-model call, whether it answers or requests context |
| `calendar_read` | Calendar read/denial/unavailable result, timed separately |
| `final_planning` | Main-model call after the calendar result |
| `memory_recall` | Scoped host memory recall, including its backend work |

Each entry includes elapsed milliseconds, model/provider, configured timeout,
numeric HTTP status when exposed, and error category. Google model entries also
record the configured attempt count. Actual hidden SDK retry counts remain null
when unavailable. With the installed integration, `max_retries=1` maps to one
attempt; do not interpret it as one extra retry.

Model entries include per-section character counts, system-instruction length,
output-schema length and provider-reported token usage when available. Character
counts are diagnostic proxies, not exact tokens or serialized HTTP payload size.
Unavailable token counts stay null. Raw questions, replies, event names, secrets
and provider error bodies are not recorded in these metrics. Calendar entries do
not inflate model-call counts or missing-token counts; summary `calendar_reads`
counts calendar-context attempts, including denied/unavailable results.
Memory entries likewise do not inflate model-call or missing-token counts;
`memory_recalls` counts recall attempts. Their completed status means the recall
method returned, not proof of a healthy backend or complete results. Internal
embedding/provider calls are not individually metered here. See the
[planning limits](../decisions/ADR-012-curated-personality-and-planning-limits.md)
for cooperative limits between steps; these are not hard SDK cancellation.

A 504 now reports whether the first or final model call timed out. The configured
limit is shown without exposing the provider's response body. A calendar timeout
remains a calendar context status and does not establish free time.

## Controlled comparison

The runner uses three questions: a small explanation, task planning, and calendar
planning. It runs the real host workflow against temporary databases, a confirmed
synthetic profile, four synthetic tasks and a synthetic calendar. No personal DB,
real Google Calendar or notification delivery is used. Skills are not installed
in the test host. Reports contain timings/configuration/counts, not raw prompts
or replies. This is a diagnostic sample, not a p50/p95 benchmark or quality grade.

Offline check, with no provider calls:

```sh
uv run --locked python -m agent_platform.evaluation.latency \
  --output .local/evaluations/latency-offline.json
```

On a machine that can reach Google, compare the current model and 20-second limit:

```sh
uv run --locked --extra google python -m agent_platform.evaluation.latency \
  --live --model gemini-3.1-flash-lite --timeout-seconds 20 \
  --output .local/evaluations/latency-live-20s.json
```

Live mode reads `GOOGLE_API_KEY` from the environment or local `.env`, never from
chat. It may incur provider charges. Each run permits at most nine adapter/HTTP
invocations: three routing calls and up to six main-model calls. Actual SDK
attempts are not independently counted; the current Google configuration permits
one attempt per model invocation. It stops early on connection failures. A failed
run exits nonzero and still saves its diagnostic report. Offline mode never
loads credentials. Results belong in ignored `.local/`.

Only if the live run reproduces a 504, repeat with the same model and fixtures at
`--timeout-seconds 45`, writing to `latency-live-45s.json`. This changes only the
test client; it does not change the app's default. Compare which phase failed,
whether it was near the configured limit, context sizes and exposed token usage.
Do not add another retry layer while diagnosing deadlines.

The initial attempt here failed at connection setup: routing recorded
`network_error`, and the first model call recorded `ConnectError`, with no HTTP
status. It stopped after the first case. This is not a reproduction of the user's
Google 504, and it provides no evidence for increasing the app timeout.

## Choose a fix from the evidence

- If the tiny question also times out, investigate provider/network/model latency.
- If only larger context fails, compare context/schema size and generation settings.
- If only the final call fails, inspect that phase's context and timeout separately.
- If the calendar read is slow, investigate the connector; changing the model
  timeout does not make that read faster.
- If 45 seconds succeeds consistently where 20 fails, consider a configurable
  provider-specific limit with a bounded overall request budget. One successful
  run is not enough evidence of reliability.

Production timeout, thinking and retry defaults remain unchanged. Live Calendar
timing must be captured through the app; this runner intentionally uses a fake
calendar. Broader deployment changes remain deferred.
