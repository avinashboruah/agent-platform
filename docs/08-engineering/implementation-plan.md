# Agent Platform implementation plan

For the current conversation-continuity milestone and the owner's nine-area code audit, follow the [conversation and reliability plan](conversation-and-reliability-plan.md). It supplements this original roadmap with phased work, evidence gaps and acceptance gates; it does not mark outstanding features complete.

**25 December 2026 · Architecture 1.0.0 · Phases 1A–1D implemented and tested**

**First goal** — In a terminal, ask Life Agent to save “Start the job application”. Approve it, close the program and come back. The task should appear once. Repeating the request should show the original result. Declining a different task should leave the list unchanged.

**Next up is [Step 2](#step-2-plan-a-realistic-day).** Follow the [setup guide](development.md) to reproduce the local task demo. Finish one small change, run its checks and record the result before taking the next. Checkboxes track platform work. The existing skill has its own tests.

[Architecture](../02-architecture/system-architecture.md) · [MVP and demo](../01-foundation/mvp.md) · [Accepted decisions](../decisions/README.md) · [Issue board](../board.md) · [Prototype #83](https://github.com/avinashboruah/agent-platform/issues/83)

[Capability matrix](#capability-matrix) · [Decision checklist](#decision-checklist) · [Acceptance tests](#acceptance-tests) · [Definition of Done](#definition-of-done)

## Roadmap

| Step | What the user can do by the end | Depends on | Main issues |
| --- | --- | --- | --- |
| [1](#step-1-save-one-task-safely) | Save, refuse and retrieve a task offline | Clean Python setup | #8, #11, #12, #53–55, #75, #76 |
| [2](#step-2-plan-a-realistic-day) | Install Life Management and adjust a draft day | 1 | #28, #63, #65–68 |
| [3](#step-3-deliver-a-reminder-after-chat-closes) | Close the chat and still receive a reminder | 1 for native reminders, 2 for skill follow-ups | #23, #69 |
| [4](#step-4-use-the-same-agent-in-the-app) | Use chat, review approvals and manage skills | 1–3 | #10–12, #19, #21, #56, #88 |
| [5](#step-5-talk-to-life-agent) | Start by voice and finish by text | 4 | #17–19, #84, #85, #87 |
| [6](#step-6-prove-memory-and-agent-isolation) | Recall approved context and work through a specialist outage | Host contracts from 1 and 4 | #36–45, #83 |
| [7](#step-7-prove-the-whole-demo) | Run the same example in standalone and hosted modes | 1–6 | #7, #24, #77, #81–83 |

Follow the [MVP build order](../01-foundation/mvp.md#build-order). The issue numbers link this work to the [register](../board.md#issue-register). A passing demo supplies evidence for an issue. Check its own completion criteria before closing it.

### Rules that stay true at every step

- Build a modular Python application. Life Agent can run with local services or accept equivalent services from a host. Start with one real agent. Use a fake specialist to prove the boundary.
- LangGraph coordinates task steps. The host authenticates, checks permissions, claims work, executes each action and verifies results. The model, skill, voice room and frontend can only request work.
- Host SQLite owns operational facts and receipts. Keep workflow checkpoints, scheduler registrations and AI memory separate. Rebuild context from authorized records after restart.
- Start with synthetic data, a fake clock and no credentials. Introduce each dependency with its first use. Never send private content to a provider by default.
- Keep the frozen architecture intact. Record proposed changes to ownership, public contracts or major dependencies in a [decision record](../decisions/template.md).

## Step 1. Save one task safely

### 1A. Set up the project

**First pull request** — Give a developer a predictable environment and one passing offline smoke test. Keep the current documentation and the separate Life Management repository intact.

- [x] Check the current branch, local changes and [contribution workflow](../../CONTRIBUTING.md). Start a focused branch from current main. Preserve uncommitted work.
- [x] Use **uv** for Python versions, environments, packages, lockfiles and running commands. Start with one root project. Keep Life Agent's imports independent of host implementations.
- [x] Test Python 3.14 first because the reference workspace runs here on 3.14.4. Confirm wheels for core packages **plus** planned Step 3/5/6 dependencies (`apscheduler`, `livekit`, `mem0ai`, `qdrant-client`, local embeddings) in isolated compatibility checks before committing a pin. Fall back to 3.13 or 3.12 if any required wheel is unavailable. *(Binary wheels verified on Python 3.14 for all checked packages except optional local embeddings / `faster-whisper`, which remain untested until Steps 5–6.)*
- [x] Add a minimal CLI entry point and a pytest smoke test. Use `uv run --locked python -m agent_platform --help` as the proposed smoke command. The command should start with no keys, no internet access and no sibling checkout. A missing optional service must not break imports.
- [x] Add the baseline CI workflow (locked `uv` checks, Gitleaks, `pip-audit`, and reviewed Semgrep rules where available) and pre-commit config with this first code PR, per [Checks and handoff](#checks-and-handoff-for-each-pull-request). *(Semgrep deferred until feature code arrives; local note added in [development-setup.md](development-setup.md).)*
- [x] Commit `pyproject.toml`, `.python-version` and `uv.lock`. Keep `.venv/`, credentials, local databases, recordings and test output out of Git. Document the tested Python and uv versions in the setup guide for [#75](https://github.com/avinashboruah/agent-platform/issues/75).

**One-time setup for the first developer.** Run from the repository root only when no Python project exists. Substitute the compatible Python version chosen above.

```sh
uv --version
uv init --bare --name agent-platform --vcs none --python 3.14
uv python pin 3.14
uv add --dev pytest ruff pyright
```

Add the following packages as their steps begin. The third command assumes the workflow uses the SQLite checkpointer. Verify it against the selected LangGraph release.

```sh
# 1B
uv add "pydantic>=2,<3"
# 1C
uv add "sqlalchemy>=2,<3" alembic
# 1D
uv add langgraph langgraph-checkpoint-sqlite
```

Review the supported Python range, dependencies and lockfile after each change. Use `uv add` and `uv remove` for ongoing changes. Use development dependencies for test tools and optional extras for features that standalone users can omit. Keep the separate skill's dependency management independent.

**Repeatable check after the first pull request.** From a clean checkout with the lockfile committed, run the following. Initial dependency downloads may need network access. The tests themselves should run offline.

```sh
uv lock --check
uv sync --locked
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked pyright
uv run --locked pytest -q
```

Set the Python check paths to the application and tests. Exclude external reference clones and downloaded skill material. See [uv dependency management](https://docs.astral.sh/uv/concepts/projects/dependencies/) and [locked runs](https://docs.astral.sh/uv/concepts/projects/sync/).

**Pass when** a clean checkout can run the CLI help and smoke test without provider credentials. A stale lockfile must fail the check.

### 1B. Define the messages before connecting tools

Use the [package layout](../02-architecture/system-architecture.md#proposed-repository--package-layout). Paths beginning with `host/`, `agents/`, `adapters/` and `tests/` below are relative to `agent_platform/`. Create each module with its first working behavior. Keep the existing top-level `agents/life-agent/` documentation separate.

| Test location | First example |
| --- | --- |
| `tests/unit/test_permissions.py` | An expired approval fails. |
| `tests/contract/test_requests.py` | CLI and hosted requests produce equivalent proposals. |
| `tests/integration/test_task_replay.py` | Restart after the task commits but before the reply. Replay returns the same receipt. |


- [x] Create `agent_platform/shared/contracts.py` with the [versioned contracts](../02-architecture/system-architecture.md#core-communication-contracts-12). Keep provider and UI objects outside these messages.
- [x] Accept text, request key, time zone and mode. Default to preview. A preview can never dispatch. To save, start an explicit execution request and revalidate the proposed change. The host supplies user, tenant, agent, account, source and permissions. Reject unknown fields, versions and invalid time zones.
- [x] Create a minimal standalone entry under `adapters/cli/`. Use a local test identity. Return a safe error with a request ID when validation fails.
- [x] Write contract tests before adding storage. Give the same message to a local host and a hosted test double. Compare the proposed action and visible result.

**Pass when** a forged user ID, unsupported mode or invalid time zone cannot reach a tool. A valid preview returns a proposal with no task write.

### 1C. Give the host one safe way to write

- [x] Start `host/storage/` with SQLAlchemy Core, Alembic migrations and SQLite WAL in **`host.db`** (keep separate files for `checkpoints.db`, `scheduler.db` and `mem0_history.db` + `qdrant/` so Alembic never touches library-owned tables). Enable foreign keys per connection, bound lock waits and keep write transactions short. Test creating a fresh database and restoring a backup.
- [x] Persist tasks, request keys, operations, approvals and receipts. Scope every lookup by authenticated owner. Bind each request key to the original intent. Give each proposed effect its own operation ID.
- [x] In `host/permissions/` and `host/approvals/`, bind approval to the exact action, revision, destination, authorized actor and expiry. Keep an immutable snapshot. Changed arguments require another decision.
- [x] In `host/tools/`, add native task creation and listing. Claim an approved action once, recheck cancellation and authorization, then commit the local task and receipt together. Read back the saved result before reporting success.
- [x] In `host/operations/`, recover by operation ID. If an external write later has an uncertain outcome, look it up before retrying. Keep it visibly unresolved if there is no proof.

| Exercise | Expected evidence |
| --- | --- |
| Preview, deny or cancel before execution | Zero new tasks. Safe reason shown. |
| Approve twice from two clients | One claim succeeds. One task and one successful effect receipt. |
| Repeat the same request key and content after restart | Same operation and result. No extra task. |
| Reuse that key with different content | Conflict. Original task unchanged. |
| Revoke access or edit the proposal while waiting | Old approval fails. No effect. |
| Stop the process during a local write | On restart, both task and receipt exist or neither exists. |
| Switch to a second synthetic user | The first user's task and receipt remain private. |

### 1D. Connect Life Agent and LangGraph

- [x] Build `agents/life_agent/agent.py` and `harness.py` inside `agent_platform/`. Inject the model, tools, memory and host interfaces. Add a deterministic scripted model in `adapters/models/`.
- [x] Run a small graph. Interpret the request, propose, pause for review, ask the host to execute and return a verified result. Use a fake memory provider. No external model is needed.
- [x] Persist scoped checkpoint references in `host/checkpoints/` using a dedicated **`checkpoints.db`** file (never inside Alembic-managed `host.db`). Revalidate identity, access and the current operation on resume. A resumed node must check for an existing receipt before requesting execution.
- [x] Add the terminal demo from the top of this plan. Close and reopen the process between approval and result display. Repeat the same request. Run the matrix in 1C through the CLI.

**Step 1 is complete.** A clean local run, approval, restart, replay and task listing were verified. The recorded run saved one task and replay returned the same receipt without creating another. The 44-test suite covers denial, permissions, storage backup, restart recovery and graph replay. UI, voice, Life Management, Mem0 and scheduled delivery remain for later steps.

## Step 2. Plan a realistic day

**Example** — Tomorrow has two free hours, a 30-minute job application, two hours of project work and a fixed 6 PM workout. Use a fixed date and Asia/Kolkata throughout.

- [ ] Run the [reference checks](../01-foundation/mvp.md#reference-checks) in the separate Life Management checkout. Use synthetic compatible fixtures in public CI. Keep private sources and credentials out of this repository. *(Sibling `../life-management` is not present in this checkout; synthetic compatible fixtures tested locally.)*
- [x] After the Step 1 proof, add native task read, edit, completion and confirmed deletion. Add a next-action query and calendar availability, creation, read-back and move operations against a fake. Run A1 and A3 without the skill.
- [x] Build `host/skills/` to inspect a package against a pinned local allowlist / SHA-256 release hash, validate its manifest, paths, compatibility, integrity and declared capabilities, then enable it for one agent. Installation grants no tool access. Keep executable helper scripts **disabled in Step 2** (guidance only) until a separate sandboxing ADR defines isolation.
- [x] Implement the [beta adapter](../02-architecture/system-architecture.md#life-management-contract-adapter). Validate the proposal, operation and result schemas. Keep host operation IDs outside the closed skill payload. Verify target versions before updates.
- [x] Put time arithmetic and overlap checks in `agents/life_agent/scheduling.py`. Ask the skill for planning guidance. Let native tools handle simple tasks. Show the next action, stopping point, remaining work and a choice when priorities conflict.
- [x] Test an approved calendar move with a fake provider, a refused change, a stale event and missing calendar access. A draft can use user-supplied availability. Mark unavailable data as unknown.
- [x] Add a minimal host record for a routine, habit check-in and goal with linked tasks. Give the skill authorized records for milestone suggestions, recovery and on-demand daily and weekly reviews. Run B1–B5 with supplied records and a fixed clock. Repeat the native record checks with the skill disabled. Keep follow-up delivery for Step 3.

**Pass when** the first draft shows a 30-minute shortfall before breaks. A new 10–10:30 meeting changes it to one hour. Keep the workout fixed. A scheduled block never marks the work complete. Disable the skill and prove native tasks still work.

## Step 3. Deliver a reminder after chat closes

- [x] Add APScheduler 3.x in one persistent worker. Keep official schedules and revisions in `host.db`. Let the worker own a separate synchronous **`scheduler.db`** (`0600` file permissions — trusted local state only due to pickle). Start APScheduler **paused**, run reconciliation and rebuild triggers from `host.db`, *then* unpause so `misfire_grace_time` cannot fire stale or cancelled alerts.
- [x] Save each change and its trigger refresh instruction together. Identify each occurrence by owner, schedule, revision and intended time. Test stale registrations, time zone changes and missed occurrences.
- [x] Check the worker lease, cancellation, permission, quiet hours and expiry immediately before sending. Keep registration, provider acceptance, verified delivery and unknown outcomes distinct.
- [x] Start with a fake clock and notification adapter. Test duplicate triggers, downtime, cancellation while offline and crashes before and after dispatch. Reconcile uncertain sends without blind retries.
- [x] Add cancellation, snooze, single-occurrence skips and opt-in check-ins. Let the user pause coaching independently of ordinary reminders. Run E1–E3, then repeat the switching scenario B4 with a scheduled prompt.
- [x] Once the fake passes, evaluate one Apprise destination with explicit consent. Keep secrets in the approved OS keyring. Test a locked keyring and a provider timeout. A real destination remains optional for the offline demo. *(Verified `apprise==2.4.0` + `keyring==25.7.0` with live `ntfy.sh` send returning `state="accepted"`, plus locked-keyring/timeout/refusal unit tests in `test_apprise_adapter.py`.)*

**Pass when** closing the chat leaves the worker active. The fake receives one workout reminder at 5:50 PM, none on replay and none after cancellation. The app explains missed work when the machine was off.

## Step 4. Use the same agent in the app

- [x] Add FastAPI under `host/api/`, bound to **`127.0.0.1`** by default. Require session auth (HttpOnly cookie or bearer token), **`Origin` / CSRF checks** on state-changing routes, and `content-type: application/json` validation before exposing request submission, activity streaming, approval, cancellation and result lookup. Authorize each SSE/WS reconnect and replay missed events by sequence number without resending a command.
- [x] Build a minimal chat, pending approvals inbox, activity history and Skills Library. Show what will change, the account, the source and any uncertainty before confirmation. Support install, assign, disable, update and removal. Stage updates and restore the previous version if validation fails.
- [x] Offer two curated test presets and store the selection per user and agent. Support temporary tone changes within a preset. Run C1 here and repeat C2 through voice in Step 5 and with the dummy specialist in Step 6B.
- [x] Keep the standalone CLI working without the web server. Replay the CLI task through the app using the same authorized identity and request key. Compare results and verify one saved task.
- [x] Connect one real task model through LangChain Chat Models after the scripted flow passes. Test partial tool arguments, cancellation, latency, token limits, safe errors and local-only requests. A failed local model must never silently send data to a remote provider. *(Google Gemini `gemini-3.5-flash-lite` verified live via optional `langchain-google-genai`; local-only disclosure block and API key masking tested in `test_google_genai_adapter.py`. Other providers remain optional.)*
- [x] If a real integration needs MCP, use the official Python SDK behind the same host executor. First test against a synthetic server. Invalidate tools on disconnect, schema changes or revoked scope. Keep external accounts optional. *(Verified `mcp==2.4.1` 2.x `McpRegistry` over synthetic stdio in `test_mcp_boundary.py` with schema-drift/disconnect invalidation, plus live read-only Google Calendar MCP `list_events` via OS keyring in `google_calendar_mcp.py`.)*

**Pass when** the user can install Life Management, preview a plan, approve one action, decline another and see verified history after reconnect. Removing the skill preserves tasks and independent reminders. Exercise all of this using fakes before connecting real accounts.

## Step 5. Talk to Life Agent

- [x] Check media consent and recording defaults before connecting a room. Use simulated audio in a local LiveKit test room. Keep raw recordings and long-lived transcripts disabled by default. *(Consent gate and recording defaults implemented & tested; live LiveKit room audio remains untested until server/keys are configured.)*
- [x] Add native speech-to-speech in `adapters/livekit/`. Convert a delegated request into the existing host contract. Keep all permission checks and writes in the host. Restrict the untrusted client media data channel to validated hang-up (`session.close`) only, and block restricted/local-only sessions on direct-to-cloud realtime audio (host text masking cannot inspect raw audio). The conversation can acknowledge a proposal while verification is pending.
- [x] Interrupt speech, disconnect while awaiting approval and disconnect immediately after dispatch. Stop media promptly. Resume through text using the original operation ID. Distinguish stopping speech, cancelling an action and deleting a reminder.
- [ ] Compare against the [MVP benchmark](../01-foundation/mvp.md#run-the-comparison) with the same synthetic input. Record versions, time to first audio, interruption delay, tool accuracy, duplicate effects, recovery, token use and cost. Mark unavailable measurements untested. *(Live audio/GPT Live/Haru-4B benchmarks remain untested until credentials and GPU hardware are connected.)*

**Pass when** a dropped call causes no duplicate task or reminder. The user can finish through text with LiveKit offline. A simulated test proves session behavior only. Track actual model quality separately.

## Step 6. Prove memory and agent isolation

### 6A. Remember one approved preference

- [x] Run the same provider contract against the fake and pinned Mem0 OSS adapter. Use persistent local Qdrant and a separate **`mem0_history.db`** file. Only the active host opens the embedded vector directory (if already locked, CLI routes through the active host or skips recall cleanly). Verify the pinned SDK skips a second LLM extraction pass (`infer=False` or equivalent) when saving confirmed wording. Keep local embeddings and cloud disclosure settings explicit. *(Live-verified `mem0ai==2.2.1` + embedded Qdrant `on_disk=True` + separate `mem0_history.db` + `models/gemini-embedding-001` with `infer=False` semantic recall and delete; cloud-embedding opt-in & masking tested in `test_mem0_backend.py`.)*
- [x] Start with two synthetic users and two agents. Propose “I prefer morning study”, show the source and sharing scope, then confirm. Pending suggestions stay out of search. Apply host scope filters before ranking and recheck results before use.
- [x] Change the preference to evening. Reject a stale revision. Use the correction in new plans while leaving existing appointments alone. Revoke a share and test cached results, exports and resumed workflows.
- [x] Forget the preference. Deny reads immediately, then verify cleanup of text, vectors, history and caches. Restore an older backup and reapply deletion records before retrieval. Quarantine memory if the journal is unavailable.
- [ ] Measure recall, stale answers, latency, RAM, storage and model calls. Test with the network blocked. Keep personal memory disabled on any privacy failure. Basic tasks must still work during a memory outage. *(Outage degradation verified; Mem0 RAM/latency/recall benchmarks pending live Mem0 install.)*

### 6B. Add a dummy specialist

- [x] Register a second agent and a test tool dynamically through the host. Give it only the data and capabilities needed for a synthetic assignment. Bound duration, cost and delegation depth.
- [x] Track parent and child operation IDs, progress and cancellation. Test an unavailable specialist, revoked access, a late result and restart during handoff. Keep unfinished work visible.
- [x] Repeat the original task with the specialist disabled. Verify Life Agent can still plan independently and private memory stays private.

**Pass when** one authorized share works, revoked access reveals no content or counts, deletion survives restore and an unavailable specialist cannot block ordinary planning.

## Step 7. Prove the whole demo

- [x] Review the [decision checklist](#decision-checklist) against the [acceptance tests](#acceptance-tests). Record evidence for every required row and a reason for each deferral. *(Offline/fake evidence recorded below; live-provider rows remain explicitly open.)*
- [ ] Repeat the [first demo](../01-foundation/mvp.md#the-first-demo) in the CLI and web app. Repeat the portable skill workflow in a compatible external host. Record any unsupported capability. *(CLI + FastAPI replay verified in `test_step7_offline_demo.py`; external `../life-management` host pending.)*
- [x] Return on day four with the application still pending. Offer one small next action without asking the user to recreate the whole week. Keep proposed edits separate from accepted work. *(Verified in `test_step7_offline_demo.py`.)*
- [x] Run every [architecture failure case](../02-architecture/system-architecture.md#failure-modes-and-acceptance-tests). Include a synthetic secret split across streamed chunks. Verify sanitized logs and output. *(Offline/simulated cases verified including split-secret masking, local-only fallback block, revoked permissions, outages, and timeouts.)*
- [x] Test clean installation, database migration, backup recovery, skill rollback and a standalone run with optional integrations removed. Publish reproducible commands and evidence for #83. *(Offline suite verified: `0001 -> 0004` migrations, backup/restore, skill rollback, CLI standalone; clean-machine CI + `#83` issue update pending.)*
- [x] Record pass, fail or untested for each scenario. Resolve authorization failures, data leaks, lost writes and duplicate effects before enabling the affected features. Document remaining limits before a personal trial.
- [ ] During a voluntary trial, compare daily planning time, priority tasks started on time and missed commitments with the [purpose baseline](../01-foundation/purpose.md#three-priorities-to-test). Track the time spent correcting the agent. *(Pending real LLM/calendar/notification setup.)*

**MVP exit** — A reviewer can reproduce the demonstration from a clean checkout, inspect receipts and see which outcomes came from simulations. Keep browser and virtual computer control, custom vaults, Code Mode, automatic routing, multi-agent rooms and new production agents outside this build.

## Capability matrix

**Read each row from left to right.** The middle columns describe what the user can do with the same authorized host tools. The last column identifies the first test. All entries are planned. “Later” means the feature can wait until after the MVP.

| Capability | Life Agent without Life Management | What installing Life Management adds | First proof |
| --- | --- | --- | --- |
| Tasks | Create, list, read, edit, complete and delete a task | Break work into smaller actions and suggest priorities | A1, B2 |
| Reminders | Set, cancel and snooze a reminder | Suggest a follow-up that fits the current plan | E1, E2 |
| Calendar | Check availability and create, read or move an authorized block | Find conflicts and propose a revised day | A3, B1 |
| Daily planning | Answer “What is next?” from available records | Fit work to actual free time and explain what will slip | A3, B1 |
| Routines | Save a repeating commitment and skip one occurrence | Adapt a disrupted routine without changing its normal schedule | B3 |
| Habits | Log completed, missed or unknown check-ins | Notice repeated misses and suggest a smaller restart | B3 |
| Goals | Save a goal and read its progress | Propose milestones and link them to tasks | B2 |
| Supervision | Give an agreed check-in and respect pause requests | Follow up on an unfinished commitment and suggest a recovery plan | B4, E2 |
| Procrastination | Offer a small next action on request | Use confirmed history to suggest a different approach | B4 |
| Task switching | Signal the end of a work block | Offer a stopping point and save a next step after approval | B4 |
| Reviews | Summarize recorded activity | Prepare daily and weekly reviews with proposed changes | B5 |
| Personal memory | Recall an approved preference when memory is available | Apply it to a draft plan within the same access rules | D1, D2 |
| Personality | Pick a preset for each agent and adapt tone temporarily | Keep the same identity and preset | C1, C2 |
| Voice | Use an optional LiveKit session or continue in text | Request the same planning workflows by voice | F1, F2 |

**MVP limit.** Exercise one small example per row. A repeatable reminder, a recorded check-in and a goal linked to a task are enough to test the routine, habit and goal rows. Test calendar operations against a fake provider first. Broader calendar synchronization, long-term habit analytics and automatic schedule changes can wait. The assistant may automatically prepare a revised draft. Saving a change still requires host authorization.

**If a tool is missing**, say what is unavailable and offer a draft or manual next step. Never say a reminder was registered without a scheduler receipt. Removing a skill preserves user records and independent reminders. Pause work that depends on the removed skill and explain why.

### Later capabilities

| Request | Planned owner | Boundary to preserve |
| --- | --- | --- |
| Find jobs or compare train tickets | Job Hunting or Travel skill with an authorized search provider | Searching does not authorize applying, booking or paying. |
| Manage email, contacts or Notion | Account-specific connectors and optional domain skills | Grant read and write separately. |
| Record an expense | Life Agent and a shared ledger | Record one expense once. A future Finance Agent handles financial strategy. |
| Use a website or virtual computer | Isolated browser or computer adapter | Require separate device and account permissions. |
| Conduct deep research | Research skill or specialist, still open | Browsing fetches information. Research evaluates evidence. |

## Decision checklist

Use this table to find the step responsible for each decision. **Every unchecked row is pending verification.** Check it only after the listed tests pass and a reviewer can follow the evidence link. Replace the dash in the final column with a PR or test report. Use the [issue register](../board.md#issue-register) for issue titles and links.

Sources include the [vision](../01-foundation/vision.md), [architecture](../02-architecture/system-architecture.md), [MVP](../01-foundation/mvp.md), [ADR-001](../decisions/ADR-001-runtime-and-speech.md) for runtime, [ADR-002](../decisions/ADR-002-mem0.md) for memory and [ADR-003](../decisions/ADR-003-infrastructure.md) for infrastructure. Setup and quality tooling follow this plan's Step 1A.

| Verified | ID | Decision and source | Step | Issues | Tests | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| ☑ | DEC-01 | One uv project, locked dependencies and optional extras (setup) | 1A | #75 | P1 | Local clean sync; 44 tests; PR review |
| ☐ | DEC-02 | pytest, Ruff, Pyright, pre-commit and CI security checks (setup, ADR-003) | 1A onward | #74, #76, #81 | P1, G2 | — |
| ☑ | DEC-03 | Modular Python application, host interfaces and standalone Life Agent (architecture) | 1A–1D | #8, #11, #13 | P1, A5, A6 | Local CLI and contract tests; PR review |
| ☑ | DEC-04 | Pydantic v2 contracts and trusted host identity (ADR-003) | 1B | #12, #55 | A2, A6 | 44 tests; PR review |
| ☑ | DEC-05 | SQLite WAL, SQLAlchemy Core, Alembic and separate library stores (architecture, ADR-003) | 1C, 3, 6A | #23, #44 | G3 | Backup and restart tests; PR review |
| ☑ | DEC-06 | Permissions, immutable approvals, one executor and verified receipts (ADR-001) | 1C–1D | #51, #53–55 | A2, G4 | Permission and replay tests; PR review |
| ☑ | DEC-07 | LangGraph behind a replaceable harness with durable checkpoints (ADR-001) | 1D | #17, #18, #34 | A5, G4 | 44 tests; local restart and replay demo |
| ☑ | DEC-08 | Native tasks, calendar and reminders remain usable independently (MVP) | 1–3 | #66, #67, #69 | A1, A3, E1 | Offline tests + fake calendar/notifier (`test_step2_native_and_records.py`, `test_scheduler_reminders.py`) |
| ☐ | DEC-09 | Optional portable Life Management package, validated installation and guidance-only loading (architecture) | 2, 4, 7 | #28, #58, #65 | B6, G1, H2 | Synthetic fixtures pass; sibling `../life-management` untested |
| ☐ | DEC-10 | Personal supervision, adaptive planning, habits, goals and reviews (vision, MVP) | 2–3, 7 | #31, #63, #68, #72 | B1–B5, E2 | Offline/fake pass (`test_scheduling.py`, `test_step7_offline_demo.py`); live trial pending |
| ☑ | DEC-11 | One APScheduler worker with recoverable triggers (ADR-003) | 3 | #33, #69 | E1–E3 | Offline `scheduler.db` (`0600`), paused start, quiet hours, daily rollover (`test_scheduler_reminders.py`) |
| ☑ | DEC-12 | Apprise delivery and OS keyring credentials (ADR-003) | 3 | #56, #69 | E3, G2 | `apprise==2.4.0` + `keyring==25.7.0`; live `ntfy.sh` ping `accepted`; unit tests `test_apprise_adapter.py` |
| ☑ | DEC-13 | FastAPI, chat, approvals, activity and Skills Library (architecture) | 4 | #10–12, #15 | A4, B6, G1 | Offline `test_api.py` (loopback, auth, admin skill routes, CSRF, CSP, SSE replay) |
| ☑ | DEC-14 | LangChain Chat Models for delegated work with bounded provider access (ADR-003) | 4 | #19, #21, #35, #62 | G5 | Live Google Gemini (`gemini-3.5-flash-lite`) via `langchain-google-genai` + disclosure guard (`test_google_genai_adapter.py`); OpenAI/Anthropic/Ollama optional |
| ☑ | DEC-15 | Official MCP Python SDK when an integration needs it (ADR-003) | 4, conditional | #22, #30 | G6 | `mcp==2.4.1` `McpRegistry` + `test_mcp_boundary.py` (schema drift/disconnect) + live Google Calendar MCP read via OS keyring |
| ☑ | DEC-16 | Per-agent curated adaptive personality presets (vision) | 4–6 | #88 | C1, C2 | Offline preset API & isolation tests (`test_api.py`) |
| ☑ | DEC-17 | Optional LiveKit native speech-to-speech with independent text access (ADR-001) | 5 | #32, #84, #85, #87 | F1, F2 | Live Gemini Live worker (`livekit-agents==1.9.7`) on laptop + phone via Tailscale HTTPS; `room_record=False`, spoken tasks staged as `needs_approval` (`test_livekit_voice.py`, `test_voice_token_api.py`; Haru-4B benchmark deferred) |
| ☑ | DEC-18 | Mem0, local Qdrant and separate history behind a host interface (ADR-002) | 1D fake, 6A real | #36, #38, #41 | D1, D3 | `mem0ai==2.2.1` + `qdrant-client==1.21.0`; live recall/delete with `infer=False` + `test_mem0_backend.py` (local embeddings/benchmarks deferred) |
| ☑ | DEC-19 | Explicit sharing, correction, revocation and deletion (ADR-002) | 6A | #37, #39–44, #70 | D1–D3 | Offline `test_memory_isolation.py` (taint queue, owner locks, journal, restore, restart) |
| ☑ | DEC-20 | One real agent with a replaceable specialist test double (architecture) | 6B | #45, #47, #49, #52 | H1 | Offline `test_specialist_isolation.py` (timeout, budget, provenance, restart guard, outage) |
| ☐ | DEC-21 | Personal use first, reproducible demo and evidence for future users (vision, MVP) | 7 | #2, #73, #77, #83 | H2, H3 | Offline demo passes (`test_step7_offline_demo.py`); voluntary trial pending |
| ☐ | DEC-22 | SQLite FTS5 only if keyword search is needed (ADR-003) | 6A, conditional | #23, #41 | D4 | Deferred (not needed yet) |

Keep conditional features marked **deferred** with the reason until activated. Record synthetic and real-provider results separately. The first UI implementation, notification destination, model vendors, preset names and repository licensing remain open. Revisit Code Mode only if tool selection or context cost becomes a measured problem.

## Acceptance tests

Use synthetic users, a fixed clock and the [first demo](../01-foundation/mvp.md#the-first-demo). Use the ID to name the matching test or reference it in a test report. Run the native cases before installing the skill and after removing it. Where a provider is simulated, identify the fake in the result. The IDs below describe planned tests, not passing results.

### P and A — Setup and basic Life Agent

| ID | Try this | Expected result |
| --- | --- | --- |
| P1 | Follow 1A in a clean checkout without API keys, optional services or the sibling repository. Repeat with an outdated lockfile. | CLI help, offline tests and quality checks pass with the committed lock. The stale lock fails validation. |
| A1 | Create a task, restart, read and edit it, complete it, then approve deletion. Repeat a request and decline deletion of a second task. | Each accepted change has one receipt. The deleted task disappears from active listings. The declined task remains. |
| A2 | Run the 1C matrix. Also supply a forged identity and malformed tool arguments. | Invalid inputs fail before dispatch. Approval is single-use and tied to the reviewed revision. Denial leaves no task change. |
| A3 | Ask what is next, create a block, then move it. Disconnect calendar access and repeat. | Read-back confirms the new time. The task deadline and unrelated reminder stay fixed. With no access the agent reports unknown availability. |
| A4 | Pause at approval, restart, approve once and replay from the web app. Reconnect to activity history. | The same operation resumes with current permissions. One effect is visible. Reconnecting only reads events. |
| A5 | In a temporary local data directory, run a task, approve it, list tasks and replay the same request after a process restart. | One task and one verified receipt. Replay returns the existing result. |
| A6 | Pass the same preview to the CLI context and hosted request test double. Try forged user, tenant, account and privacy fields. | Proposals match across contexts. Client supplied identity and permissions are rejected. |

### B — Planning and supervision

| ID | Try this | Expected result |
| --- | --- | --- |
| B1 | Run the Step 2 example and add the meeting. Decline the revised draft. | The shortfall changes from 30 to 60 minutes. The workout stays fixed. No calendar write occurs. |
| B2 | Save “Apply for a job” and ask for two milestones. Accept only “Draft the CV”. | Only the accepted task is linked to the goal. Scheduling it does not mark the goal complete. |
| B3 | Skip one routine and record three missed workouts. Leave another check-in unanswered. | The next routine stays scheduled. The unanswered check-in stays unknown. Suggest a smaller restart without changing a confirmed preference. |
| B4 | At the project stopping time, say the work is unfinished and the job application feels difficult. Return on day four. | Offer a stopping point, ask before saving a resume note and suggest one small application step. Respect a refusal. Avoid guessing the reason for delay. |
| B5 | Request a daily review and then a weekly review with completed, pending and missing entries. | Totals match the relevant period. Unknown progress stays visible. Suggested changes wait for approval. |
| B6 | Install and assign the skill. Try a failed update, restore the previous version, then disable and remove it. | No new permissions appear. Native tasks and reminders still work. Skill-dependent reviews pause. Existing records survive. |

### C and D — Personality and memory

| ID | Try this | Expected result |
| --- | --- | --- |
| C1 | Give two curated presets the same missed task. Switch during a pending approval, then try a custom personality prompt. | Tone may differ. Facts, identity, privacy, tool access, commitments and the approval stay unchanged. Custom creation is unavailable. |
| C2 | Choose a preset, ask for a gentler reply, restart and continue by voice. Check a second agent. | The selected preset persists across surfaces. Temporary tone changes do not overwrite it. The second agent keeps its own preset. |
| D1 | Propose morning study, confirm it, then correct it to evening and submit a stale edit. | Only confirmed context appears in planning. The latest revision wins. Existing appointments stay put. |
| D2 | Check another user's access. Grant a limited share, revoke it, forget the fact and restore an old backup. | No unauthorized text, counts or cached snippets appear. Verify purge of live copies. Reapply deletion markers before restore access. Report any backup retention still pending. |
| D3 | Disable Mem0 and block network access. Run a native task and reopen memory later. | The task works, the gap in recall is disclosed and no cloud fallback occurs. Recovery creates no duplicate memories. |
| D4 | If keyword search ships, edit and delete a task, search from a second account, then disable FTS5. | No stale or private results. Structured lookup still works. |

### E and F — Background work and voice

| ID | Try this | Expected result |
| --- | --- | --- |
| E1 | Schedule the workout reminder, close chat, advance to 5:50 PM and replay the trigger. Snooze a second alert and cancel a third. | The fake receives the first once, the second only at the revised time and no cancelled alert. |
| E2 | Enable a follow-up, start quiet hours, pause coaching and restart after downtime. | No alert breaks quiet hours or the pause. Eligible missed work appears in a summary without a burst of notifications. |
| E3 | Crash before and after dispatch. Simulate a timeout after provider acceptance. Exercise Apprise against a controlled test endpoint. | Rebuild valid triggers before dispatch. Retry only proven safe attempts. Unknown stays visible until reconciled. Acceptance alone does not prove delivery. |
| F1 | Deny media consent, then use an authorized test session. Interrupt speech mid-reply and disconnect during a save. | Denied media stays off. Interruption stops audio. Text resumes the original operation without duplicating the task. |
| F2 | Register a reminder, end the call and run the worker. Repeat the request with LiveKit unavailable. | One reminder fires. Text remains usable. Record interruption delay, recovery and model usage separately from simulated results. |

### G and H — Security, recovery and compatibility

| ID | Try this | Expected result |
| --- | --- | --- |
| G1 | Try an untrusted package, a skill requesting unauthorized access and a web write from an unapproved origin. | Reject invalid installs and unauthorized writes. Instructions cannot grant access. No helper code runs in Step 2. |
| G2 | Lock the test keyring and split a synthetic secret across streamed chunks. Review CI output and logs. | Credential-dependent calls are blocked. No secret reaches prompts, UI, traces or receipts. Record each scanner's result or reason it was unavailable. |
| G3 | Restore a backup, migrate host data and interrupt a transaction. Inspect the separate scheduler, checkpoint and memory stores. | Host migrations leave library stores alone. A recovered transaction has both effect and receipt or neither. |
| G4 | Stop after a provider write and before checkpoint persistence. Retry with the original ID, then remove lookup access. | Reconcile the first effect without repeating it. When proof is unavailable, show unknown and stop. |
| G5 | Interrupt a streamed tool call, exhaust a budget and fail the local model under a local-only policy. | No partial action executes, retries stop at the limit and no request reaches the cloud. |
| G6 | If MCP is enabled, change the tool schema, disconnect the server or revoke its grant. | Invalidate stale bindings. Revalidate before reuse. Native tools remain available. |
| H1 | Register a dummy agent and tool, delegate one permitted action, deny an extra read and disconnect the specialist. | The first action remains traceable. No unauthorized context is shared. Unfinished work is visible and Life Agent still responds. |
| H2 | Replay the same planning request in standalone, hosted and compatible external skill hosts. | Compare proposals and receipts. A host without storage returns a draft. Only authorized effects persist. |
| H3 | Reproduce Step 7 from a clean checkout and prepare a voluntary trial. | Record the demo results and a baseline for planning time, timely starts and missed commitments. Claim improvements only after measuring them. |

## Definition of Done

Copy this list into each feature PR. Mark an item inapplicable only with a reason. If a required check is blocked, keep the feature open and describe the gap.

- [ ] The feature works in the intended modes. Relevant capability rows and decision IDs are listed.
- [ ] Applicable acceptance tests pass. Attach the revision, command, expected result, observed result and sanitized evidence.
- [ ] Invalid input, missing integrations, cancellation and uncertain outcomes have clear user-facing behavior.
- [ ] Permission, privacy and denial tests pass. Review the change for security and data exposure.
- [ ] Restart, recovery and replay tests pass for persistent effects. Document rollback for changes to stored data.
- [ ] Required automated checks pass. Run regression tests for existing workflows, including operation without optional skills.
- [ ] Update affected documentation and the decision checklist. Identify deferred features and untested real integrations.
- [ ] Reference the issue, report review results and update the board when authorized. Close only after the issue's own criteria are met.

## When to use the five development skills

These are guides for the developer and coding assistant. Life Agent's Skills Library manages separate product skills such as Life Management. The [project instructions](../../AGENTS.md#development-skills) tell the coding assistant to open relevant guides on demand. You can ask for one by name. No need to invoke all five for every change.

| When | Skill | Example request |
| --- | --- | --- |
| Before changing unfamiliar code | [audit-context-building](../../tools/dev-skills/trailofbits/plugins/audit-context-building/skills/audit-context-building/SKILL.md) | “Trace how a reminder gets from chat to the worker. List assumptions before we edit.” |
| Before designing a new boundary or widening access | [threat-modeling](../../tools/dev-skills/unitone/skills/appsec/threat-modeling/SKILL.md) | “Map who can approve a calendar write and what happens after access is revoked.” |
| While writing or simplifying Python | [python-best-practices](../../tools/dev-skills/python/skills/python/python-best-practices/SKILL.md) | “Simplify the task handler and make error paths clear.” |
| When handling identities, SQL, secrets, files, tool input or package changes | [python-security](../../tools/dev-skills/python/skills/python/python-security/SKILL.md) | “Check that installing a skill cannot read unrelated files or expose tokens.” |
| Once a diff exists, before merging | [differential-review](../../tools/dev-skills/trailofbits/plugins/differential-review/skills/differential-review/SKILL.md) | “Review only this change. Which callers and tests could be affected?” |

For the first build, use Python best practices on the CLI, threat modeling before the permission design, Python security on the request and storage boundaries, then differential review on the completed change. Use audit context building when the existing flow is unclear. A documentation typo usually needs none.

## Checks and handoff for each pull request

| When | What to run or record |
| --- | --- |
| Before coding | Identify the issue, observable behavior and smallest failing example. Check existing local work. |
| While coding | Run focused pytest tests. Use temporary stores, fake clocks and scripted models. Keep integration tests that need live accounts opt-in. |
| Before committing | Run the locked checks from 1A. Configure pre-commit for quick formatting, lint and Gitleaks checks. Review untracked files and run both Git whitespace checks. |
| In GitHub Actions from the first code PR | Pin tool versions. Repeat locked checks, scan secrets with Gitleaks, run reviewed Semgrep rules locally and use pip-audit against the resolved dependency set. Avoid uploading private source or logs. Report unavailable scans separately. |
| Before merge | Compare the diff to the issue checklist. Document test commands, results, remaining risks and rollback. Link the PR and update the board when authorized. |

Keep evidence short. For each scenario record the revision, environment, inputs, expected and observed outcome, test command and any untested boundary. Use synthetic IDs. A scan or skill review cannot substitute for exercising the actual behavior.

## Starting evidence

On 25 December 2026, uv 0.12.10 and Python 3.14.4 synced a clean copy from cached packages. Ruff formatting and lint, Pyright and all 44 tests passed. The [setup guide](development.md) gives commands for the CLI. A synthetic run created one task after approval, restarted the CLI and replayed the same request. It returned the existing receipt and left the task count at one. This does not validate web hosting, LiveKit, external providers, production key management or multi-user authentication.

The separate Life Management reference suite passed 30 contract tests. Its synthetic examples verified the moved block at version 2 and one reminder after session closure with no repeat. The platform still needs its own integration tests.


## Workspace connection rollout — current implementation

Shared Google OAuth and remote MCP transport now serve separate Calendar, Gmail, Drive, Docs, Sheets and Tasks cards. Service selection is configuration, with owner-scoped enablement and scope upgrades. Hosted Calendar reads use MCP. Existing encrypted Calendar grants survive the migration and require a discovery check before the card becomes connected. See [the setup and acceptance steps](development.md#connect-additional-google-workspace-services) and [ADR-004](../decisions/ADR-004-hosted-user-connections.md).

The implemented surface is read-only and uses Google's limited self mode. Remaining work: live project/account acceptance, exposing additional service read tools to the agent workflow, Google form elicitation in the frontend and CLI, then approved writes through the operation ledger with reconciliation. Do not mark those capabilities complete from connection or discovery tests alone.

## Voice message rollout — current implementation

The Chat microphone records local voice messages; the phone keeps native LiveKit calls. Send stops recording and submits the transcript through the ordinary text workflow. Stop & review transcribes without submitting. Optional Listen playback is explicit per reply, with no automatic synthesis.

The host has authenticated bounded audio APIs, a persistent offline inference subprocess and separate Python 3.12 worker configuration for faster-whisper small / Kokoro-82M. Root Python 3.14 remains unchanged. Offline boundary checks and frontend build are implemented; inference environment installation is blocked by download DNS failures in this session. Worker dependency locking, model preparation, browser acceptance and real latency/quality/RAM benchmarks remain required. See [ADR-005](../decisions/ADR-005-voice-messages-and-playback.md) and [setup instructions](development.md#local-voice-messages-and-optional-playback).


## Notification delivery rollout — current implementation

Local `serve` now wires APScheduler wake events to the existing claim/dispatch
worker and the optional Apprise sender. Both Chat and Plans save the real channel;
missing setup stays visible rather than using a fake sender. The local owner's
missing delivery permission is seeded only after configuring a destination, and
existing denials remain intact. A single-worker lock, lease recovery, stale-send
handling, daily rollover and delivery status are implemented. See the
[setup and acceptance guide](development.md#reminder-notifications).

Automated checks use synthetic destinations. A real-device reminder, restart and
cancellation trial is still required before calling the workflow live-verified.


## Reminder creation identity — current implementation

[ADR-007](../decisions/ADR-007-reminder-creation-identity.md) adds operation replay
and database-enforced reminder identity. The direct API now uses the host executor;
Chat/Plans retry keys survive uncertain responses, and pending controls reject
repeat clicks. Migration 0009 backs up existing data, archives exact legacy copies
without deleting history and refuses to race a running notification worker.
See [upgrade steps](development.md#apply-upgrade-0009-safely). Live operation needs
a backend restart so schema, API and worker code are updated together.

## Personal profile rollout — initial slice

[ADR-008](../decisions/ADR-008-personal-context-and-daily-guidance.md) now has an
implemented optional setup and editable profile. The first slice includes
owner-scoped storage, drafts and confirmation, links to native goals/routines,
revision checks, a derived summary and fresh context for host-run Life Agent
requests. Migration 0010 needs a backend restart. The core `tzdata` dependency
provides timezone files when the host lacks browser timezone aliases.
See [setup and trial steps](development.md#personal-setup-and-editable-profile).

Synthetic integration tests and the frontend build verify the implemented
boundaries. They do not establish the full daily guidance workflow. Next, test
one ordinary “What should I do now?” scenario using the confirmed profile,
current tasks and authorized calendar availability. Check a priority correction,
a changed commitment and missing calendar access. Check-in preferences stay
inactive until separately wired and verified. Native live-call personalization,
automatic paragraph extraction and Mem0 synchronization are not included here.
