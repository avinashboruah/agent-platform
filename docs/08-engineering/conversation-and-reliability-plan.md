# Conversation continuity and reliability plan

Status: implementation and local regression checks present; browser/cloud acceptance remains pending. Phase I broader forgetting and proactive coaching remain deferred (2026-12-29). Created 2026-12-29.

## Review fixes — 29 December 2026

The subsequent review found defects beyond the originally documented test gaps.
Those findings must not be treated as a completed browser or production trial.

- Task edits, completion and deletion now register operations through the host
  bridge/executor. Both the route and executor check account ownership. Defaults
  allow direct edits/completion and require deletion approval; existing explicit
  denials are preserved. Approval and retry outcomes remain visible to the UI.
- Ordinary data refresh no longer restores a chat repeatedly. Initial restoration,
  selections, sends, deletes and logout use generation checks. Persisted assistant
  IDs and suggestion request keys stay stable across reloads.
- A running single-worker request is tracked explicitly, so claim expiry alone
  cannot admit another turn while its thread still runs. Completion checks claim
  ownership and processing state before updating history. This is not distributed
  locking or multi-worker support.
- History retrieval excludes local-only exchanges before cloud routing/planning.
  A later cloud-enabled turn does not grant retrospective disclosure consent.
- Calendar context supports unambiguous ISO and month-name dates with a year,
  today and tomorrow. Unsupported/ambiguous dates ask for clarification and do not
  fetch today's calendar as a substitute. This is intentionally not a general
  natural-language date parser.
- Expiry sweeps all owners at startup and every 15 minutes while the host runs,
  using the existing APScheduler library. A stopped host sweeps on next startup.
  Operational records, backups and checkpoints retain their separate rules.
- Fallback LangChain skill routing receives bounded history and reports usage
  when available. SDK retry counts that cannot be observed are null, not zero;
  call totals describe adapter invocations, not guaranteed billable HTTP attempts.

Regression evidence is in `test_review_regressions.py`. The browser regression
suite and setup are in [frontend/browser-tests](../../frontend/browser-tests/README.md).
It covers refresh/save identity, out-of-order loads, late replies, deletion,
temporary mode and hidden polling using synthetic HTTP fixtures. It remains
unexecuted here: Playwright/browser binaries are absent, registry access failed
with EAI_AGAIN and TCP sockets are denied. Host tests complement these fixtures;
the browser suite does not prove live Gemini or Calendar behaviour.

Local verification: 53 selected tests passed across two non-overlapping runs;
Ruff lint/format, Pyright, locked uv consistency, CLI smoke and frontend build
passed. Browser test files passed syntax transpilation only. Full async/API and
browser acceptance remain pending in an unrestricted environment. The dependency
audit could not run: pip-audit is not installed/cached and network access is blocked.

This supplements the [MVP implementation plan](implementation-plan.md), [ADR-008](../decisions/ADR-008-personal-context-and-daily-guidance.md) and [accepted decisions](../decisions/README.md). It covers the nine-area audit supplied by the owner, with conversation continuity as the next product milestone. Existing issue completion states are unchanged.

## What we want the user to experience

The person asks: “What should I do now? I have 45 minutes.” The agent uses permitted, current information to suggest useful work. The person replies: “Let's do the resume.” The agent understands the reference. Refreshing the page or opening the same conversation on another authenticated device preserves that exchange.

The agent still asks a focused question if it does not know which resume or job opening the person means. Conversation history does not give it access to files, project progress or accounts. A suggestion is not a saved task. A previous command is not permission to repeat an action.

We should improve reliability alongside this workflow, in small changes. Combining every audit item into one rewrite would make failures harder to locate. A plan reduces avoidable errors; it cannot promise zero bugs or vulnerabilities.

## Evidence and corrections to the supplied audit

Evidence below comes from local source inspection on 2026-12-29. Line numbers, bundle sizes, timings and counts in the supplied audit are historical observations, not stable acceptance criteria. This was a targeted inspection, not a complete security audit or production benchmark.

| Claim | Observation and planning consequence |
| --- | --- |
| Chat lacks conversation continuity | `ClientInput` in `shared/contracts.py` has no conversation reference. `adapters/models/langchain_model.py` invokes the planning model with a system message and one current request/context message. `frontend/src/App.tsx` stores messages in React state. Add host-owned history and retrieval. |
| Normal requests block the event loop | `host/api/app.py` calls synchronous `run_life_agent_request()` inside the async normal request route. Move the complete blocking service operation off the event loop; preserve the stream route's cancellation behavior. |
| Save suggestion makes unnecessary model calls | `ChatView.tsx` sends `Add task: ...` through `onSend`. A structured save can use zero model calls. The exact current number of calls depends on routing, enabled skills, failures and retries; do not promise exactly two or fixed millisecond savings. |
| Direct task/reminder writes need a unified boundary | Reminder creation already constructs a host request/proposal and evaluates policy; it is not simply the old direct insert described in earlier audits. Task update/complete/delete routes still call storage helpers directly. Trace each operation before changing it. A direct save must retain the host policy, idempotency and receipt workflow. |
| Sessions and SSE replay buffers grow in RAM | `host/api/auth.py` uses dictionaries without TTL and scans sessions. `host/api/events.py` keeps all stream events. `app.py` also keeps `request_ops` in RAM. Bound these now, then persist only the state that requires restart/replay guarantees. |
| Router threshold and HTTP handling need work | `gemini_decision.py` stores `_save_threshold`, but outcome properties compare the module constant. The default HTTP path follows normal urllib redirect behavior, reads an unbounded response and logs sanitized exception strings. Correct these with fake HTTP tests. |
| Frontend repeats fetches | App refreshes reminders; Plans independently fetches and polls reminders/life records. Give each dataset one frontend owner and refresh policy. |
| Live context is missing | Confirmed profile context exists; the ordinary planning path does not yet retrieve current tasks and authorized calendar events. History alone will not fix this. |
| Multi-worker deployment is ready after persistence | False as a general conclusion. Authentication, SSE, cancellation lookup, operation coordination, scheduler ownership and notification ownership must all be verified together. Keep one server worker until then. |
| Hex count, bundle size and cost savings are exact | Re-measure from the current build and representative workloads. A semantic design-token cleanup is useful, but not a prerequisite for remembering the previous turn. |

## Architecture rules to keep

- LangGraph owns workflow steps; the host owns authentication, authorization, writes and verified receipts. Keep the existing executor and approval system.
- SQLAlchemy/Alembic and host SQLite own operational records. Mem0 stays behind the host interface for approved long-term memory. Chat history, profile, operational records, checkpoints and Mem0 have different jobs.
- Keep Life Agent independently runnable. Give it typed optional context/history interfaces; do not import host storage into the standalone agent. Missing history means useful single-turn behavior.
- Keep LiveKit for live speech-to-speech. First prove text and submitted voice-message continuity. Native live sessions require their own authenticated conversation binding and reconciliation tests; they are not automatically covered.
- Use existing dependencies first. No Redis, Postgres, second memory framework, automatic model-generated summaries or new manager agent for this slice.
- Never keep a database write transaction open during model or provider calls. Permission decisions occur again at execution, not only when context is gathered.

## Trust boundaries and failure rules

Relevant actors are another signed-in user, an unauthenticated caller, malicious external content and a failing/retrying client or provider. The assets are private conversation text, credentials, operational records, permission state and delivery evidence. Public hosting details and production traffic are not yet specified; do not assume they are solved.

| Boundary | Main risk | Required control and check |
| --- | --- | --- |
| Browser to API | Spoofed identity, oversized requests, duplicate writes | Authenticate first; derive owner from principal; origin/JSON checks; measured byte limits; durable request identity. Test foreign IDs, chunked bodies and retries. |
| API to conversation storage | Cross-user reads or edits, races | Scope every query by tenant/user/account/agent; immutable server sequence; revision/claim checks; no client-supplied trusted roles. Test simultaneous sends and cross-account access. |
| Stored chat or external data to model | Injection, stale claims, unwanted disclosure | Preserve provenance, apply privacy rules and deletion filters; bound context; keep external text as data. No stored text can become a system instruction or tool permission. |
| Model proposal to executor | Old commands executed again, approval bypass | Latest request and explicit referenced action determine intent; execution policy and immutable approval snapshot remain authoritative. Test quoted and repeated old commands. |
| Provider HTTP to host/logs | Credential forwarding, large response, private-text leak | Reject redirects; fixed endpoint policy; response/time limits; fixed diagnostic codes. Test without real credentials or messages. |
| Server process to replaying client | Duplicate actions or false success after disconnect | Persist terminal outcomes independently of SSE; receipt-backed status; bounded replay with explicit expired-history response. Reconnect must never re-execute. |

Private/local-only requests must not fetch cloud calendar data or send context to cloud routers, planners, memory extraction or summary services. Explain unavailable sources without silently changing the privacy setting. Host storage encryption at rest is not established by storing conversations in SQLite; document existing file permissions and deployment storage protections honestly.

## Phase order and acceptance gates

Each phase is a separately reviewable change, or a few small changes. Run its checks before starting the next dependent phase. Do not close an issue because a plan names it.

### A. Establish the baseline and fix immediate request hazards

**Status (2026-12-29):** Implemented and verified (`test_phase_a_reliability.py`, Ruff, Pyright, CLI smoke, full pytest). Baseline commit: `24f707d`; frontend assets at baseline: `index-PSr3wTR0.js` (`983K` / `272.53 kB` gzip) and `index-CwkA47F0.css` (`36K` / `7.30 kB` gzip). No live cloud calls or browser polling traces were run.

Goal: a slow model does not stop unrelated API requests, and router failures do not leak private text.

1. Record the current commit, checks, representative call counts, request duration, initial JS transfer size and visible/hidden polling counts. Use synthetic messages. Record environment and samples; no invented performance targets.
2. Offload the normal route's blocking service work with the existing threadpool facility. Resolve model/store work inside the appropriate service boundary. Bound concurrent expensive requests and reject excess work predictably rather than creating an unlimited queue.
3. Define disconnect/cancellation semantics. Cancelling an await does not stop a running thread or undo a write. Preserve host cancellation/reconciliation and return uncertain results truthfully. Do not blindly rerun on reconnect.
4. Harden the decision HTTP client: disallow redirects, require the intended HTTPS destination, bound response bytes while reading, retain timeouts, validate response shape and reject non-finite/out-of-range confidence values. Log fixed error categories, never exception bodies or request text.
5. Validate the configured threshold and give it one owner. Pass it explicitly to the decision evaluation or outcome; remove the unused copy. A confidence score never overrides a denied permission or untrusted source.

Acceptance: while a fake model is deliberately blocked, health/auth requests still complete; cancellation and duplicate-request tests do not duplicate effects; redirects receive no forwarded secret; oversized/malformed responses fail safely; two threshold settings produce the expected different decisions. Privacy-denied routing makes no HTTP call.

### B. Save and resume one conversation

**Status (2026-12-29):** Implemented and verified (`0011_conversations`, `ConversationStore`, `conversation_routes.py`, `ChatView`/`App` UI, `test_conversations.py`, frontend build, Ruff, Pyright). Decision accepted in [ADR-009](../decisions/ADR-009-conversation-persistence-and-retention.md): persistence ON by default with opt-out temporary chat, 10-day inactivity auto-deletion, immediate Delete conversation button, honest separate-retention notice, and no automatic memory/profile promotion.

Depends on A. Goal: conversation state survives refresh and server restart with correct ownership.

Before implementation, record a proposed ADR for conversation ownership, persistence, privacy and deletion. The following is the recommended design, not a claim that a new contract has already been accepted or shipped.

1. Add an Alembic migration using the next available revision at implementation time. Do not assume `0011` remains free. Back up and test upgrade from the current schema with synthetic records.
2. Add host-owned conversations and turns. A conversation stores ID, tenant/user/account/agent, timestamps and revision. A turn stores conversation ID, durable scoped request identity, sequence, user text, final displayed reply, timestamps and explicit state such as processing/completed/awaiting approval/failed/unknown. Reference operations/receipts separately rather than treating prose as evidence.
3. Preserve source/provenance and privacy metadata. Store only necessary display/context fields; no raw audio, credentials, hidden reasoning or full provider payload. Client JSON cannot inject an assistant/system/tool role.
4. Add authenticated create/list/read/delete conversation APIs with bounded cursor pagination. Add an optional validated `conversation_id` to requests; ownership is always checked server-side. Legacy CLI/API clients may omit it and retain existing single-turn behavior.
5. Atomically claim a turn before model work, then commit the final result after it. Reuse the durable request key on retry. Same key and same input returns the existing state; changed input conflicts. Do not repeat the model call or execution when merely reopening a conversation.
6. Allow one active turn per conversation initially. Concurrent tabs/devices receive a clear busy/conflict response and can retry after refresh. Different conversations may run concurrently within bounded limits. Crash recovery must reconcile any uncertain operations before allowing a replacement turn; do not strand an infinite busy flag or expire a live claim blindly.
7. Frontend loads messages from the host after sign-in and refresh. Keep local optimistic pending state separate from committed messages. Handle pending, failed, uncertain and approval outcomes. Clear displayed private state on logout/account switch and ignore stale responses from the previous login.
8. New chat creates a new conversation. Another authenticated device can select that conversation from a minimal list. Conversation identity must not equal the login session or request key.
9. Define deletion and storage notice before enabling persistence. Delete user-visible/context history without deleting tasks or falsifying receipts. Explain separately retained approvals, checkpoints, backups and provider copies. Define whether any transcript fields in checkpoints require redaction; do not label this global erasure. In-flight deletion needs a tombstone/revision check so completion cannot resurrect content.

Acceptance: same conversation survives refresh/restart/device switch; foreign user/account/agent cannot enumerate or access it; pagination is stable; duplicate submits create one turn/effect; simultaneous sends are serialized/rejected clearly; crash recovery does not replay writes; deleting while a model is running does not restore the chat. Standalone CLI still works without the store.

### C. Give the model bounded conversation continuity

**Status (2026-12-29):** Implemented and verified (`context.py`, `ConversationStore.get_context_exchanges`, router/planner continuity, `test_conversation_continuity.py`, Ruff, Pyright, full pytest). No commits pushed yet.

- **Changes made:**
  - `agent_platform/agents/life_agent/context.py` (no DB imports): added `ConversationExchange`, `format_conversation_history()` (up to 6 whole newest eligible exchanges, max `8,000` chars, oldest first, provenance + `ops=` marker so unverified assistant claims are never treated as saved), and `bound_supplemental_context()` enforcing a combined `16,000`-char budget prioritizing confirmed profile facts > skill guidance > recent history > older memory notes.
  - `agent_platform/host/conversations/store.py`: added owner-scoped `get_context_exchanges(..., before_sequence)` pruning expired (>10 days idle) chats first, excluding deleted/failed/unknown/processing turns, and never appending the current turn twice.
  - `agent_platform/adapters/models/gemini_decision.py` & `langchain_model.py`: pass bounded `history_context` into both routing (`action_intent` instructions explicitly treat history as reference-only, never re-firing old commands; still strictly blocked under `local_only`) and planning (`profile_context`, `skill_guidance`, `history_context`, `memory_notes` rendered as distinct data-only sections; `select_skill` accepts optional `history_context`).
  - `agent_platform/agents/life_agent/agent.py`, `host/runtime.py`, `host/api/app.py`: wired optional `conversation_history` end-to-end with single-turn fallback on context-fetch error; standalone `LifeAgent` and legacy `TaskModel` doubles stay compatible.
  - `agent_platform/tests/integration/test_conversation_continuity.py`: verifies whole-exchange truncation, provenance/ops markers, `16,000`-char priority budgeting, follow-up continuity in the same conversation without duplicate current input, new-chat isolation, deleted/10-day-expired context exclusion, `local_only` cloud-router block, and standalone execution.

Depends on B. Goal: “Let's do the resume” refers to the prior exchange without sending the entire lifetime transcript.

1. Introduce a typed optional conversation-context interface at the agent boundary. Host retrieval supplies only authorized turns before the current turn's server sequence. Never append the current input twice.
2. Start with the latest six eligible completed exchanges, maximum 8,000 history characters, with a hard combined supplemental-context budget of 16,000 characters. These are initial tunable limits, not token guarantees. Preserve user/assistant pairs and provenance; discard older whole exchanges rather than cutting important action qualifiers mid-sentence.
3. Cap the latest input separately using the existing contract. Avoid duplicating profile facts, selected skill guidance and history in multiple prompt sections. Prioritize current request, current confirmed facts, relevant current records, recent dialogue, then older optional notes. Reserve space for higher-priority sections; omit empty sections.
4. Distinguish previous assistant suggestions from verified actions and user-confirmed facts. Preserve necessary bounded receipt references/status. A previous reply saying “saved” is not sufficient evidence. Recheck mutable facts and approvals from their canonical stores.
5. Extend routing as well as planning: a router seeing only “yes, add it” cannot resolve the reference safely. Supply the minimum relevant bounded conversation context or use a structured suggestion reference. Ambiguous approval/action references require clarification. Do not classify old quoted instructions as a fresh command.
6. Filter context before transmission for current permissions, privacy, deletion and correction state. Do not turn every chat line into Mem0 memory or a permanent profile fact. Start without model-generated rolling summaries; evaluate those only after measured context pressure.
7. Preserve tool-output provenance across any history rendering. Quoted email/web text remains untrusted even inside a user message; clicking Save approves a selected operation, not every instruction inside that text.

Acceptance: resume follow-up resolves correctly; new chat does not inherit another chat; private request makes no cloud call; old “send this email” is not repeated; deleted/corrected background is excluded where identifiable; huge history remains bounded and recent references survive. If required context falls outside the limit, ask rather than invent. Voice-message submissions use the selected text conversation; native live calls remain explicitly outside this phase.

### D. Use current records to offer a useful next action

**Status (2026-12-29):** Implemented and verified (`host/context/assembler.py`, calendar `status` filter, `bound_supplemental_context`, `app.py`/`runtime.py` wiring, `test_phase_d_context.py`, Ruff, Pyright, full pytest). No commits pushed yet.

- **Changes made:**
  - `agent_platform/host/context/assembler.py`: single host context assembler loading open tasks (cap `10`, ordered by priority/due/created), upcoming reminders (cap `5`), and optional calendar reads (cap `12`, `3.0s` timeout). Skips calendar when unneeded, blocks cloud calendar under `local_only` (`blocked_by_privacy`), excludes cancelled events, flags all-day events, marks >12 events `partial`, and isolates timeout/error failures without erasing tasks or reminders.
  - `agent_platform/adapters/calendar/workspace_calendar.py`: accepts optional `status` and filters out `cancelled` events.
  - `agent_platform/agents/life_agent/context.py`, `agent.py`, `adapters/models/langchain_model.py`, `host/runtime.py`, `host/api/app.py`: prioritized `current_records` inside the `16,000`-char combined budget (profile > current records > skill > history > max `5` memory notes) and wired the `workspace`-backed calendar fetcher with `3.0s` timeout in `app.py`.
  - `agent_platform/tests/integration/test_phase_d_context.py`: verifies task/reminder/calendar/memory caps, deterministic priority ordering, non-scheduling calendar skip, `local_only` calendar block, timezone alias (`Asia/Calcutta`), cancelled event exclusion, all-day flag, partial status, error isolation, missing `next_action` staying `None`, and end-to-end `CURRENT RECORDS` delivery.

Depends on C. Goal: guidance reflects remaining work and real commitments, as required by ADR-008.

1. Build one host context assembler, not a prompt builder for every tool. Fetch relevant confirmed profile/goals/routines, open tasks, upcoming reminders and authorized calendar data. Keep timestamp, source and availability status with each section.
2. Use bounded indexed queries, deterministic ordering and per-source timeouts. Initial caps: 10 open tasks, 5 active reminders, 12 calendar events and 5 relevant memory notes; fit all supplemental sections inside C's combined budget. Profile/skill caps must also fit. Tune using fixtures and measured token usage.
3. Read calendar only for requests that need scheduling/availability and only with a valid permitted connection and compatible privacy policy. Bound the date window to the requested day/time span; handle pagination or explicitly report incomplete results. Do not silently infer free time from a partial calendar response.
4. Respect provider timezone, all-day events, overlapping busy periods, cancelled events and buffers. Usual work hours alone never establish availability. Missing estimates or next actions stay unknown; do not invent project internals from a goal title.
5. For “I have 45 minutes,” offer one concrete available task that fits known constraints. If useful detail is missing, ask one focused question. Advice alone saves nothing. Rescheduling or check-ins require their existing permission flow.
6. Keep source errors isolated: unavailable calendar or memory does not erase known tasks. Disclose the limitation in plain language. Do not retry providers without bounds or label stale data current.

Acceptance: synthetic 20-minute CV task fits before a meeting while a 90-minute task does not; main-goal correction changes recommendations; denied/disconnected calendar receives no read; unavailable data is explained; DST, all-day events, timezone aliases and stale/completed tasks behave correctly. Run ADR-008 PG-2 through PG-9 where relevant, then a voluntary real-use trial.

### E. Make structured saves cheap and consistent

**Status (2026-12-29):** Implemented and verified (`POST /api/tasks`, `ChatView` `+ Save:` direct call, `test_phase_e_structured_saves.py`, frontend build, Ruff, Pyright, full pytest). No commits pushed yet.

- **Changes made:**
  - `agent_platform/host/api/app.py`: added `POST /api/tasks` going through the existing `LocalHostBridge` (`register_and_check` → `execute`), honoring `allow_auto` (`200 verified`), `needs_approval` (`202 awaiting_approval`, approval staged, previously staged rows never auto-executed), and `deny` (`403`), with `request_key` replay/conflict protection and zero model calls. Preserves ADR-007 distinction: two legitimate tasks with the same title and different `request_key`s both succeed; reminders keep semantic deduplication.
  - `frontend/src/api.ts` & `frontend/src/components/ChatView.tsx`: `+ Save:` now calls `api.createTask()` directly with a stable per-chip `requestKey` reused on retry, per-chip `Saving…` disabling, `Added` strictly after `status === "verified"`, `Approval needed` when `awaiting_approval`, and inline error display on denial/failure.
  - `agent_platform/tests/integration/test_phase_e_structured_saves.py`: verifies `model_calls == 0`, `allow_auto`/`needs_approval`/`deny`, replay idempotency, `409` payload conflict, two legitimate same-title tasks allowed, and indirect-source downgrade.
- **Note:** existing task update/complete/delete routes remain untouched in this minimal slice and can be unified behind the same command service in Phase I refactoring.

Can follow A independently, but finish B/C integration before claiming conversation actions work end to end.

1. Trace create/update/complete/delete for tasks and reminders across UI, chat, voice and approvals. Reuse or extract one host command service around existing operations/executor semantics. Keep storage helpers as storage helpers; do not create a second permission engine.
2. A Save suggestion button submits a validated structured action through that service, with a stable request key reused during retry. It needs no routing or planning call. A changed payload under the same key conflicts. Preserve source references and selected suggestion revision when relevant.
3. Display Added only after a verified receipt. Awaiting approval, denied, duplicate, failed and unknown outcomes need distinct labels. Disable only the in-flight action; offer safe retry/reconciliation for uncertain results.
4. Keep existing reminder semantic duplicate rules from ADR-007. Do not deduplicate every same-title task globally: two legitimate tasks can have the same title. Operation identity and semantic reminder identity solve different problems.

Acceptance: button saves invoke zero model calls under a fake counted model; auto/approval/deny policies agree across entry points; double-click/retry has one effect; indirect-source cases stay restricted; no false Added label; existing reminder recurrence/deduplication tests pass.

### F. Measure tokens, latency and cost honestly

**Status (2026-12-29):** Implemented and verified (`host/metrics.py`, `include_raw=True` fallback extraction, `DecisionOutcome` usage fields, `GET /api/metrics/requests`, `test_phase_f_metrics.py`, Ruff, Pyright, full pytest). No commits pushed yet.

- **Changes made:**
  - `agent_platform/host/metrics.py`: thread-safe bounded `RequestMetricsStore` (`max_entries=200`), owner-scoped `list_for_owner()` and `summary_for_owner()`, and `extract_usage_counts()` preserving unavailable usage as `None` (never fabricating `0`), rejecting bools/negatives, and keeping `cached_tokens` labeled as a subset of input tokens.
  - `agent_platform/adapters/models/gemini_decision.py`: added `model_name`, `elapsed_ms`, `input_tokens`, `cached_tokens`, and `error_category` to `DecisionOutcome` (zero extra callbacks).
  - `agent_platform/adapters/models/langchain_model.py`: uses `with_structured_output(TaskDraft, include_raw=True)` with automatic fallback for fake stubs without `include_raw`; records `section_chars` separately from token usage and captures partial usage on structured-output parse errors without storing prompts or secrets.
  - `agent_platform/agents/life_agent/agent.py`, `host/runtime.py`, `host/api/app.py`: wired optional `metrics_store` / `metric_sink` and added authenticated `GET /api/metrics/requests` (`Cache-Control: no-store`).
  - `agent_platform/tests/integration/test_phase_f_metrics.py`: verifies `None` handling, bool/negative rejection, router + planner attribution, zero prompt/secret leakage, cross-user isolation, and partial usage on parse failures.

Start baseline counters in A; complete provider usage integration after C changes the prompt.

- Collect request-scoped model call count, purpose, provider/model identifier, elapsed time, reported input/output/cached tokens and retry count. Cover routing and planning, including failed/partial calls when usage is available.
- Use supported provider/LangChain metadata at the adapter boundary. Prototype structured-output raw metadata with fakes before changing parsing; preserve `TaskDraft` validation and provider compatibility. Record unavailable usage as unknown, not zero.
- Keep payload contents and credentials out of logs and metrics. Expose metrics only to the owning user or authorized operator. Do not store full prompts merely to count them.
- Record section character counts separately from actual token usage. Cached tokens may be a subset of input tokens, not an extra total. Currency estimates need dated model pricing and must be labelled estimates; this plan selects no new provider or price.
- Make bounded context/call limits configurable within safe host bounds. Set any paid per-user budget policy explicitly before billing enforcement; avoid introducing hidden charges or retries.

Acceptance: fake metadata is attributed to the right owner/request/purpose; missing usage stays unknown; retries are counted; structured parsing still works; privacy tests find no prompt text in diagnostics. Compare the same fixtures before/after; report p50/p95 only with sample counts and environment.

### G. Bound state and prepare for hosted use

**Status (2026-12-29):** Single-node hardening implemented and verified (`auth.py`, `events.py`, `scheduler/ownership.py`, streamed JSON limits, `test_phase_g_bounds.py`, Ruff, Pyright, full pytest). Multi-worker coordination, Windows scheduler locking, and hosted per-user encrypted notification destinations remain explicitly unimplemented/future work before hosted multi-user release. No commits pushed yet.

- **Changes made:**
  - `agent_platform/host/api/auth.py`: thread-safe `SessionStore` keyed by SHA-256 token digest (O(1) lookup, `4h` idle / `24h` absolute expiry, `500` capacity cap); `LoginRateLimiter` (single-worker sliding window, `10` failures / `5m`, `trusted_proxies`-gated `X-Forwarded-For`); and `read_bounded_json()` enforcing streamed byte limits before JSON parsing (blocks chunked floods).
  - `agent_platform/host/api/events.py` & `host/api/app.py`: bounded `EventLog` (`500` streams, `100` events/stream, `2h` max age, monotonic sequence preserved) and bounded `request_ops` (`500` entries); wired `LoginRateLimiter` (`429`) and streamed byte limits (`4 KiB` login, `64 KiB` requests/stream, `16 KiB` tasks/reminders).
  - `agent_platform/host/scheduler/ownership.py` & `service.py`: extracted Unix `fcntl.flock` behind `SchedulerLock` / `FileProcessLock` (raises `NotImplementedError` on non-POSIX hosts instead of crashing on import).
  - **Retention summary:** conversations auto-delete after `10d` idle; `EventLog` expires after `2h` / `500` streams; issued sessions expire after `4h` idle / `24h` absolute; durable `operations`/`receipts`/`approvals` are intentionally **not** auto-pruned to preserve replay and idempotency safety.
  - `agent_platform/tests/integration/test_phase_g_bounds.py`: verifies digest-keyed sessions, idle/absolute expiry, capacity eviction, spoofed `X-Forwarded-For` immunity, `429` login throttle, `413` streamed oversized JSON rejection, and `EventLog` bounds + monotonic sequences.

Subdivide this work. Authentication and input safeguards are prerequisites before broader exposure, not a cosmetic backlog item.

1. Replace session scanning with lookup by a standard token digest; use established hashing APIs without custom cryptography. Add explicit absolute/idle expiry, revocation, capacity limits, synchronized access and a fake clock. Login credentials and issued sessions are separate paths; configured static token count is usually small.
2. Add login throttling and bounded expensive-request admission. Use established application/proxy controls where appropriate. Trust forwarded client IPs only from configured proxies; do not let spoofed headers choose the rate-limit key. In-memory throttles are single-worker only.
3. Enforce streamed request-byte limits before JSON parsing, including requests without trustworthy Content-Length. Define route-specific limits: JSON, audio and OAuth callbacks have different needs. Do not buffer uploads/SSE responses inside a blanket middleware or bypass speech/profile limits.
4. Bound EventLog and request lookup by age/count/bytes. Preserve active workflows and sequence monotonicity; expired replay returns a resync response, never a rerun. Persist the minimal request-to-operation mapping if restart cancellation/recovery needs it; durable receipts remain authoritative.
5. Before multiple workers, implement shared session/replay/operation coordination or an explicitly limited deployment mode and test it. Do not claim a repository interface alone solves it. SQLite can serve the current single-node mode; Postgres/Redis are future decisions driven by measured needs.
6. Keep APScheduler as accepted in ADR-003. Isolate the Unix lock implementation behind the scheduler ownership interface. Windows support needs a real alternative and tests. Multiple hosts require coordinated scheduler ownership, not just replacing `fcntl`.
7. Per-user notification destinations require encrypted owner-scoped connection storage and execution-time checks. Do not expose the current single-owner Apprise URL as a multi-user destination. Follow ADR-004's established credential storage boundaries.
8. Define retention per data class: conversations, replay buffers, model metrics, operations, approvals, receipts, checkpoints and backups. Never auto-prune durable idempotency evidence without a documented replay horizon and safe expiry behavior; pruning it can re-enable duplicate writes.

Acceptance: expired/revoked sessions fail with a fake clock; login limits cannot be bypassed with an untrusted forwarded header; chunked oversized JSON returns a bounded error; speech limits still work; expired SSE reconnect refreshes state without writes; pruning preserves in-flight approvals and retry safety. Hosted multi-user release remains blocked until owner isolation, notification routing and deployment-mode checks pass.

### H. Improve frontend loading, reuse and accessibility

**Status (2026-12-29):** Implemented and verified (`tsc --noEmit && vite build`, `git diff --check`). Incremental CSS token conversion and dynamic `livekit-client` import remain optional follow-ups; no frontend browser test harness exists yet. No commits pushed yet.

- **Changes made:**
  - `frontend/src/utils/reminders.ts`: consolidated `formatShortTime()` (removed duplicate copies in `App.tsx` and `ChatView.tsx`) and added shared `summarizeApproval()` plain-language helper.
  - `frontend/src/components/PlansView.tsx` & `frontend/src/App.tsx`: made `App.tsx` the single owner of `reminders` (eliminated duplicate `/api/reminders` fetch on mount), paused `PlansView` 15s polling when `document.hidden === true` with one refresh on `visibilitychange`, and guarded async state updates against unmount.
  - `frontend/src/App.tsx`: lazy-loaded 8 non-default tabs (`ActivityView`, `CalendarView`, `MemoryView`, `PersonalityView`, `ProfileView`, `SettingsView`, `SkillsView`, `ToolsView`) via `React.lazy()` + `<Suspense>`. Measured main chunk moved from `1,013.53 kB` (`274.46 kB` gzip) to `947.87 kB` (`260.68 kB` gzip); `livekit-client` remains statically imported by `ChatView.tsx`.
  - `frontend/src/components/ApprovalsView.tsx` & `frontend/src/components/ChatView.tsx`: added `dir="auto"` to messages, chat input, and alert/approval titles, and switched approvals to plain-language summaries first with expandable raw JSON (`<details>`), keeping account, source, revision, and expiry visible.

1. Give reminders/life records one fetch owner or shared hook. Pause interval polling when the document is hidden; refresh once on return. Cancel/ignore stale requests after logout, unmount or account change. Mutations invalidate affected datasets rather than triggering every fetch unnecessarily.
2. Lazy-load heavy tabs and voice-specific imports. Use fallback/error states and measure initial assets as well as async chunks. Moving code to another chunk is not proof that total code shrank.
3. Consolidate reminder display formatting in the existing utility location while preserving timezone and locale behavior.
4. Replace repeated colors incrementally with semantic CSS variables by component family; verify dark/light contrast and focus states. Do not make an exact historical hex count the target.
5. Add `dir="auto"` to message/input content where appropriate, visible focus rings, touch-accessible actions and modal Escape/focus containment/restore. Approvals show a plain action summary first, with safe expandable structured details; preserve all facts needed for informed approval.

Acceptance: hidden-tab polling pauses and one refresh occurs on return; stale user data never reappears after logout; heavy tabs are deferred in the build manifest; keyboard-only dialog navigation works; denial/approval/retry states remain understandable on mobile. Add a small frontend test harness when behavioral changes need automated regression checks; the current package only has build/typecheck scripts, not browser tests.

### I. Refactor only behind verified behavior

**Status (2026-12-29):** Safe-refactor slice implemented and verified (`tasks_routes.py`, owner-scoped `honest_reply_corrections`, `test_phase_i_refactor.py`, Ruff, Pyright, CLI smoke, full pytest `209 passed` + `test_phase_i_refactor.py` `2 passed` = `211`). `"forget"` suppression scope and proactive overdue/missed coaching review loop remain deferred pending user decisions and a proposed ADR for `"forget"`. No commits pushed yet.

- **Changes made:**
  - `agent_platform/host/api/tasks_routes.py` & `app.py`: extracted `/api/tasks` CRUD and structured creation routes (`GET`, `POST`, `PUT`, `POST /{id}/complete`, `DELETE`) out of `app.py`, preserving the single `LocalHostBridge` executor boundary and adding streamed JSON byte limits (`16 KiB` on `POST`/`PUT`, `4 KiB` on `complete`).
  - `agent_platform/host/metrics.py`, `agents/life_agent/agent.py`, `agents/life_agent/harness.py`, `host/runtime.py`: added sanitized, owner-scoped, bounded `honest_reply_corrections` counter (`MAX_CORRECTION_OWNERS=500`, allowlisted `"unverified_write_claim"` with unknown categories collapsed to `"other"`) wired through `ensure_honest_reply()` and exposed under `summary.honest_reply_corrections` in `GET /api/metrics/requests`. No reply text or PII is stored or logged, and standalone `ensure_honest_reply()` works without a sink.
  - `agent_platform/tests/integration/test_phase_i_refactor.py`: verifies sanitized single-counted owner-scoped correction tracking, standalone compatibility, extracted `/api/tasks` CRUD parity, `400` unconfirmed delete, and `413` streamed body limits on `PUT`/`complete`.
- **Deliberately deferred:**
  - Forgotten/replaced-fact suppression across profile, history, Mem0, and future summaries (needs an agreed scope and proposed ADR before shipping).
  - Overdue/missed coaching review loop (needs an agreed cadence, quiet hours, and opt-out policy).
  - Further router splits (`reminders`, `skills`, `memory`, `calendar`) left for when those flows change, per plan rules.

### Post-Phase I Calendar & reliability follow-up (2026-12-29)

- **Calendar empty-day root cause (verified live read-only):** Google Workspace Calendar MCP omits the `events` key on days with zero events (`['accessRole', 'defaultReminders', 'summary', 'timeZone', 'updated']`). `CalendarPage` required `events`, raising `ValidationError`, which both `/api/calendar/events` and chat surfaced as `calendar_unavailable`. Live reads also measured `1.89s–2.06s` against chat's prior `3.0s` timeout. *(Note: the earlier scratch `live_check.py` queried `/api/connectors` instead of `/api/mcp/connectors`, causing a false `connectors: []` report.)*
- **Fixes applied:**
  - `adapters/calendar/workspace_calendar.py`: accept omitted `events` as `[]` only on a valid calendar metadata envelope (`timeZone` + metadata key, no `error`); malformed/error dicts still fail validation.
  - `host/mcp/workspace.py` & `host/connections/workspace.py`: added `WorkspaceBindingChangedError` so only tool removal/schema-hash changes clear verified bindings; transient `WorkspaceMcpError` read failures preserve bindings.
  - `host/context/assembler.py` & `host/api/app.py`: raised bounded `CALENDAR_TIMEOUT_SECONDS` from `3.0` to `8.0` and distinguished `invalidated` (`unavailable` / re-verify note) from `disconnected` (`not_connected`).
  - `agents/life_agent/agent.py`: preserved, validated, and deduplicated direct `ModelPlan.suggested_tasks`/`suggested_reminders` alongside proposal-downgraded suggestions in both branches without auto-execution.
  - `frontend/src/App.tsx` & `ChatView.tsx`: replayed task saves say `Already saved`; pending sends/live steps track per conversation; chat switch clears save notice/error; cold load checks `api.getMeta()` once before the other 11 private requests (`1` `401` instead of `12`); accessible label renamed to `Chat conversation`.
- **Verification:** `pytest -q` (`229 passed`), Ruff clean, Pyright `0` errors, `git diff --check` clean, `agent_platform 0.1.0`, `npm --prefix frontend run build` (`3.15s`), Playwright `tools/playwright/verify_conversation_flows.py` (`9/9 passed`, `0` page errors, `1` cold-load `401`), and read-only live Calendar check (`2026-12-29`: `1979.8ms`, `1` event; `2027-01-05`: `1871.4ms`, `0` events).
- **Deferred (unchanged):** multi-worker deployment, broader `"forget"` scope/ADR, and proactive coaching review loop. No commits pushed.

- Extract focused request, task, reminder, skill, memory and calendar routers from `app.py` as those flows are changed. Share request binding/error mapping for normal and streamed requests without changing their transport contracts.
- Split runtime/executor/reminder/Chat/App responsibilities only when their ownership is clear. File length is a signal to inspect, not a reason for a wholesale rewrite.
- Add a sanitized counter when honest-reply enforcement rewrites unsupported success claims. Count categories rather than logging the private sentence. Keep deterministic enforcement as the safety net.
- Add forgotten/replaced-fact suppression only after inspecting existing memory deletion/consent behavior. Use stable fact/source IDs and revisions where available; a normalized phrase blacklist alone cannot reliably suppress paraphrases. Handle corrected profile fields, conversation context, Mem0 retrieval and future summaries consistently. A proposed ADR must define the scope of “forget” before a broader deletion feature ships.
- Add the overdue/missed review loop after D: distinguish overdue from confirmed missed work, batch a calm review, respect quiet hours and opt-out, and do not schedule coaching from a profile preference alone.

Acceptance: behavior/parity tests pass across extracted routes; standalone mode still imports/runs without optional host plugins; claim corrections increment only a sanitized counter; corrected/forgotten facts are excluded in targeted fixtures; review prompts do not infer task completion or repeatedly nag.

## Coverage of the nine audit areas

| Audit area | Planned work |
| --- | --- |
| 1. Production cost | E direct saves, F accounting, C/D context limits, G bounded state, H polling |
| 2. Latency | A nonblocking requests, E deterministic actions, G session lookup, H lazy loading |
| 3. Security | A HTTP/threshold validation, B/C ownership/provenance, G sessions/throttling/body limits |
| 4. Vision | B/C continuity, D live context, I corrections and calm review |
| 5. Code quality | I focused module extraction, H design tokens, A threshold owner |
| 6. Duplication and copying | E one write boundary, H shared fetch/formatting, I shared request helpers; reliability is product value, not a technical guarantee against copying |
| 7. Scaling | G deployment/session/replay/scheduler/notification ownership; no premature database replacement |
| 8. Core logic | A configurable gate, E common command semantics, I claim counters, G safe retention |
| 9. UX | B persisted chat, H polling/loading/accessibility/approval summaries, D useful guidance |

## Verification and rollout

Use synthetic owners, a fake clock, counted fake models, fake calendar/notification providers and temporary databases. First prove one vertical slice, then broaden coverage. No paid calls, real notifications or private transcripts are required for these checks.

For each implementation change, run affected unit/integration tests, Ruff lint/format checks, Pyright, and the standalone CLI smoke check from the development guide. Run frontend typecheck/build when frontend contracts change. Use the current locked uv environment; add dependencies with `uv` only when the feature needs them. Run configured security/dependency checks for changed trust boundaries/dependencies and report tool/version/setup gaps. For this documentation-only task, check links, coverage and diffs rather than claiming product tests passed.

Migration gates: upgrade a copy of a synthetic current database; preserve existing tasks/reminders/approvals; test constraints and concurrency; exercise restart at each write boundary. Do not edit a developer's real database as a test. Migration rollback must not silently discard conversations: disable the new feature if necessary, preserve records, and restore backups only under an explicit recovery procedure.

End-to-end release script:

1. Create a synthetic profile, known tasks and a permitted fake calendar with a meeting in 45 minutes.
2. Ask what to do now; verify a concrete feasible action without naming a tool.
3. Reply “Let's do the resume”; verify continuity and no unsolicited write.
4. Save a suggestion; verify the policy outcome and exactly one receipt-backed effect with zero model calls for the button.
5. Refresh, restart and reopen from another authenticated client; verify chat and action status.
6. Retry the original request, disconnect mid-send, then reconnect; verify no duplicate effect or false success.
7. Try another user/account, revoke calendar access, switch privacy mode, correct the main goal and delete the conversation; verify isolation and honest fallback.
8. Confirm existing reminders still deliver once, pending approvals still work and standalone Life Agent runs with no conversation provider.

Keep new conversation context disabled until storage/isolation/retry tests pass. When enabled, a context-fetch failure may fall back to single-turn guidance with a clear limitation, but it must not silently grant access or repeat a command. Roll out text continuity first, current-record planning next, and native live-call continuity only after its separate identity tests.

## Decisions to settle during the relevant phase

- B: accept the conversation ADR, retention defaults and storage/deletion notice before collecting persistent chat. Persistence on/off behavior must be explicit; do not equate current local-only model policy with a no-storage promise.
- C/D: validate initial context limits against useful fixtures and measured usage. Character caps are interim controls, not exact token accounting.
- F/G: agree any paid budgets and hosted session expiry policy before enforcing them; choose deployment/proxy assumptions before opening access.
- I: agree the reach of “forget” and any proactive coaching cadence before implementing them.

These are bounded design checkpoints, not reasons to delay independent work. Start with A, then deliver B/C as the first user-visible milestone. All subsequent completion claims require actual test evidence.
