# Agent Platform MVP architecture and harness selection

**Working guide · 25 December 2026 · LangGraph selected · Validation pending**

Build one useful Life Agent. Run it in a terminal, then in a small app. Install Life Management through the app. Prove that the agent still works when the skill, voice session or another agent goes away.

**Start here.** Run the [reference checks](#reference-checks). Then build [step 1](#build-order). Use the same example throughout. Record evidence in this guide as work progresses.

## The first demo

> “I have 9 to 11 free tomorrow. I need to start a job application and work on my project. Keep my 6 PM workout. Remind me ten minutes before it starts.”

Use synthetic data, a fixed local date and the Asia/Kolkata time zone. Give the project two hours of work and the application 30 minutes. Leave the workout fixed.

1. **Without the skill**, Life Agent can explain the conflict, capture a task and set an authorized reminder using native tools.
2. **Install Life Management** and ask for a realistic plan. Show the 30-minute shortfall before breaks. Name the first action, a stopping point, what comes next and what cannot fit.
3. **Change the day.** A meeting takes 10 to 10:30. Preserve the workout. Show the new one-hour shortfall before breaks. Offer a choice when priorities conflict.
4. **Approve one change and decline another.** Read back the saved change. The declined action leaves no write. A planned block never marks work complete.
5. **Close the chat and restart.** Resume the same plan. With the worker running, deliver one reminder at 5:50 PM. Run the same trigger again. No duplicate.
6. **Disable the skill.** The original task, calendar records and reminder history remain available. Basic Life Agent actions still work.
7. **Return on day four.** The application is still pending. Offer one small next step without asking the user to rebuild the week.

The point is to reduce the work of managing a day. In user trials, compare time spent replanning, priority tasks started on time and commitments missed without a deliberate decision. See the [purpose discussion](purpose.md) and [accepted vision](vision.md).

## Decisions and open choices

| Decision | Current direction |
| --- | --- |
| Product | Personal use first. Keep the path open for other users. |
| Agents | One real Life Agent now. A dummy specialist tests integration and failure handling. No mandatory manager agent. |
| Skills | Optional, installable and assignable. Life Management is the first real package. |
| Communication | LiveKit replaces Kiku for real-time media. Text must work without a call. Native speech-to-speech handles conversation. Delegate work to LangGraph through the host. |
| State | The host owns persistent records, permissions and jobs. Each action has one executor. |
| Starting stack | Python, Pydantic v2, SQLite, SQLAlchemy Core, Alembic and pytest. Introduce FastAPI with the UI. |
| [Infrastructure](../decisions/ADR-003-infrastructure.md) | Add LangChain Chat Models with the first real task model, APScheduler with the worker and Apprise with external delivery. Use keyring for credentials and the official MCP Python SDK for MCP connections. |
| Undecided | Exact model and voice providers, UI framework, specific MCP servers, first notification channel and long-term distribution. |

Use one codebase for the initial host. Keep the skill separately installable. Avoid splitting every component into a network service. A local module can own a responsibility.

## Component map

```text
Standalone CLI ────────────────┐
Web app and Skills Library ────┼── Host request and session handling
LiveKit voice adapter ─────────┘                │
                                       Agent registry
                                              │
                                   Life Agent + harness
                                     │             │
                               Skill loader   Proposed actions
                                     │             │
                              Life Management      ▼
                                       Host permission checks
                                              │
                                       Tool registry ── MemoryProvider → Mem0
                                         │         │
                                 Local adapters   Optional API or MCP
                                         │
                             Tasks, calendar and jobs (SQLite)
                                         │
                              Worker → notification → receipt
```

The diagram shows the main request path. Every read and write uses the host's permissions, including reads used to prepare context. Installing skills and managing credentials are host operations.

| Component | Owns | First implementation check |
| --- | --- | --- |
| App shell | Chat, active agent, enabled skills, approvals, saved actions and errors | Show whether a result is a draft, saved, blocked or uncertain. |
| Agent registry | Agent identity, allowed capabilities and availability | A missing specialist leaves Life Agent available. |
| Life Agent | Understand intent, select a workflow, apply preferences and explain trade-offs | Answer a simple request with no skill installed. |
| Harness | Run the model loop, stream output, manage context, pause, resume and cancel | One reasoning loop per request. Never execute a write through a second route. |
| Skill manager | Verify packages, assign versions, load relevant guidance and disable safely | Installation grants zero permissions. |
| Tool registry and executor | Validate, authorize, dispatch and verify operations | Reject unauthorized actions even if the model requests them. |
| Memory provider | Retrieve approved context via [Mem0](../decisions/ADR-002-mem0.md) behind the host interface | Swap local memory for a shared test provider and verify user and agent isolation. |
| Operational storage | Own tasks, reminders, event links, versions and action receipts | An old chat summary cannot overwrite a newer deadline. |
| Scheduler and notifications | Persist triggers, claim jobs, check permissions and record delivery | A job survives a restart and fires once in the duplicate-trigger test. |
| LiveKit adapter | Audio, turn-taking, interruption and connection state | A call can end while an authorized reminder remains active. |

### One agent, two ways to run

- **Standalone.** The CLI supplies local configuration, storage and tools. A user can plan a day without the web app, LiveKit, another agent or a cloud account. Use a scripted model substitute for offline contract tests.
- **Hosted.** The platform supplies identity, permissions, memory and tools through the same interfaces. The frontend and voice adapter send the same kind of request as the CLI. Keep provider-specific objects inside adapters.
- **Portability check.** Separately load the skill into another compatible agent. Check a text-only draft without platform imports. Only expect persistence when that host supplies it.

A host request carries a request ID, authenticated user and agent, session, time zone, user input and preview or cancellation intent. The host supplies identity and permissions independently of model output. Return progress, proposed actions, approval requests, verified results and unresolved work. Preserve the operation ID when resuming an unchanged action.

## What belongs to Life Agent?

| Request | Owner | MVP boundary |
| --- | --- | --- |
| “Add a task and remind me.” | Life Agent and native task and scheduler tools | Works without extra skills once the tools are configured. |
| “My plan keeps falling apart. Help me restart.” | Life Agent using Life Management | First advanced workflow. Include goals, routines, habits, planning, reviews and recovery. |
| “Find AI jobs and track applications.” | Search tool, later a Job Hunting skill | Future integration. Life Management can plan time for a supplied opportunity today. |
| “Find a train and compare tickets.” | Travel provider or browser tool, later a Travel skill | Future. Searching and purchasing require separate authority. |
| “Open a site and retrieve an invoice.” | Shared browser or computer tool | Future. Isolate sessions and limit access. |
| “Record a lunch expense.” | Life Agent with a shared expense ledger | Future. One record, with amount, currency, date and category. |
| “How should I use my money?” | Future Finance Agent | Budgeting, investment analysis and financial strategy stay outside Life Management. |
| “Manage mail, contacts or notes.” | Authorized connectors and optional domain skills | Begin with synthetic context. Add live integrations individually. |

Research evaluates evidence. Browsing retrieves or interacts with content. Decide later whether deep research warrants a specialist. Keep real purchases, outbound calls, trading, a public skill store and a full multi-agent system outside this first release.

## Integrate the existing Life Management beta

The local source workspace is the sibling directory `../life-management/`. The portable package is its inner `life-management/` folder. The private beta is a separate dependency. Keep private source, example records, archives and credentials out of this repository.

| Existing artifact in the skill workspace | How to use it |
| --- | --- |
| `life-management/skill.json` | Read package ID, version, entry point, supported hosts and dependencies. Inspected version is `1.0.0-beta.1`. |
| `life-management/SKILL.md` and `references/` | Load the relevant instructions when the agent selects the skill. |
| `life-management/capabilities.json` | Match contract version `1.0`, workflow inputs, required and optional operations, fallback and evidence. Planning schema version is `0.1`. |
| `life-management/schemas/` and `scripts/` | Validate snapshots and run approved stateless helpers. Python 3.11+, jsonschema 4.18+ and IANA time zone data are needed for the helpers. |
| `docs/platform.md`, `agent_contract/` and `examples/` | Study the installer, host contract, mock providers, permission checks and recovery behavior. The reference host is separate from the installed skill. |

Use the current package manifest as the integration reference. The [earlier product brief](../../agents/life-agent/docs/life-management.md) explains the intended experience. Recheck the manifest before upgrades.

### First workflow bindings

| Workflow | Required host capability | Expected behavior |
| --- | --- | --- |
| `daily_planning` | None required | Return a draft. Missing calendar availability must stay visible. |
| `adaptive_planning` | None required | Use only the supplied context when no records are available. |
| `capture_task` | `tasks.create` | Require a receipt before claiming the task was saved. |
| `complete_task` | `tasks.complete`, `tasks.read` | Read back the updated task. |
| `save_schedule` | `calendar.free_busy`, `calendar.event.create`, `calendar.event.read` | Recheck availability, write once and read back. |
| `schedule_reminder` | `scheduler.create` | Confirm registration. Track delivery as a separate outcome. |

Block writes when a required capability or permission is missing. Offer a draft or manual step where useful. A helper returning JSON only proves it produced a proposal.

### Minimum Skills Library

1. Show the trusted beta package, source, version, supported workflows and prerequisites. Start with local import or a curated registry.
2. Verify the artifact against trusted release metadata. Reject incompatible versions, unexpected files and unapproved executable helpers.
3. Install, assign to Life Agent and enable. Show which workflows are available, reduced to drafts or blocked. Request account access separately.
4. For updates or removal, stop new dispatches, reconcile pending actions and show what happens to scheduled work. Offer rollback on failed upgrade. Preserve user records unless deletion is expressly requested.
5. Test the same basic action before installation and after removal. Neither path should require a second task database.

## Execution and recovery rules

- Use the same permission checks for CLI, app, skills, voice and background jobs. Validate the user, agent, account, operation, exact arguments and current approval. External content cannot grant authority.
- Preview by default in tests. Keep credentials and side effects inside the host. If an action changes, issue a fresh operation ID and recheck approval.
- Save pending work before dispatch. On timeout, look up the original operation. Keep an unknown result visible until reconciled. Do not blindly repeat a write.
- Distinguish stopping speech, cancelling a request and cancelling a saved reminder. Check cancellation immediately before dispatch. Report any action already committed.
- Store only necessary data. Keep session transcripts separate from approved memories. Redact logs. Test that a second agent cannot read private notes without permission.
- A worker must be running for local alerts. Check quiet hours, time zone, expiry and revoked permissions at execution. Define what happens to missed jobs after downtime.
- Run blocking tools outside the voice event loop. Keep media consent separate from storage and tool permissions. Use synthetic audio in the first LiveKit test room.

## Build order

Each step ends with a working check. Keep a failing example when a check fails.

| Step | Build | Ready to move on when |
| --- | --- | --- |
| 1 | Local CLI, one LangGraph Life Agent, scripted model, local task tool and operation log | Capture and retrieve a task after restart. Deny a write and show no record was created. |
| 2 | Skill loader, reference adapters and the LangGraph adapter | Load the real beta, run the first demo as a draft and repeat it without calendar access. |
| 3 | One APScheduler worker and a fake notification adapter | A reminder survives closing the session. A replay produces no duplicate delivery. |
| 4 | Minimal frontend with chat, Skills Library, approval prompt and activity history | Install, assign, approve, disable and repeat the basic task from the UI. |
| 5 | LiveKit test room, interchangeable runtime adapters and the benchmark below | Interrupt speech, disconnect and resume through text. Verify host ownership of effects across replay. |
| 6 | Dummy second agent, shared test memory and tool registration | Register a tool dynamically. Fail the specialist. Life Agent still works and private state remains isolated. |
| 7 | Review evidence and fix failed checks | Record the decision, limitations and replacement path. Repeat the demo in a compatible external host. |

Keep the LangGraph adapter replaceable. Avoid binding application records or skill formats to whichever library is tried first.

## Harness selection

The harness is the code that runs a model, accepts its tool requests and returns results until the task finishes or pauses. The host keeps final authority over actions. **[LangGraph is selected](../decisions/ADR-001-runtime-and-speech.md).** Validate the chosen design first. Alternative experiments are optional diagnostics if a specific requirement fails.

### Selected design and optional comparisons

| Candidate | Who runs the reasoning loop? | Question to answer |
| --- | --- | --- |
| A. Minimal Python adapter | A small bounded loop calling the selected model SDK | How much code do approval, streaming, cancellation and recovery actually require? |
| B. [LiveKit Agents](https://docs.livekit.io/agents/logic/sessions/) with native tools | LiveKit Agents during the session | Can it support the standalone text path and background work without an active media room or duplicating logic? |
| C. External harness such as [Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview) | The external harness, with LiveKit handling media | Do skill loading, context management and delegation justify the extra dependencies? Can we restrict built-in tools? |
| D. Explicit [LangGraph workflow](https://docs.langchain.com/oss/python/langgraph/overview) | LangGraph coordinates task steps and pauses for host-owned approvals | Does checkpoint recovery improve difficult cases enough to justify a graph? Compare with direct routing. |

Evaluate [LiveKit's LangChain integration](https://docs.livekit.io/agents/models/llm/langchain/) where useful. Validate the selected LangChain Chat Models adapter against a direct SDK baseline. Keep tool execution in the host. List dependencies already included by a harness. Avoid adding a second agent loop or scheduler for the same operation. MCP is a connector option when it simplifies a real integration.

### Pass conditions

The selected design must pass these checks before release. Mark missing evidence **untested**. Block release on unresolved safety failures.

- [ ] Run a text request without a LiveKit room. Run the same request through the host with equivalent saved state.
- [ ] Load the actual beta with zero permission grants at install. Handle a missing provider and a disabled skill honestly.
- [ ] Enforce preview, approval, denial, revocation and cancellation. Reject an unauthorized write. Prevent unauthorized memory access.
- [ ] Recover after a simulated lost response and restart. Verify one saved task and one reminder delivery with the deduplicating test provider. Simulate a lost external response and require reconciliation instead of resending.
- [ ] Interrupt a LiveKit reply before and after a write. Continue by text without replaying the write.
- [ ] Bound model calls, tool retries and duration. Restrict script execution and verify no unapproved network or file access.
- [ ] Confirm licensing, data handling, deployment and self-hosting constraints are acceptable for the intended use.

### Run the comparison

1. Freeze the synthetic demo, tool schemas, permissions, machine, provider and model settings. Use the same synthetic or authorized test inputs. Disclose unavoidable differences between real-time and text pipelines.
2. Run deterministic tool and failure checks first. Then repeat each model scenario at least five times per candidate as an initial smoke test. Report counts and ranges. Treat this small sample as preliminary.
3. Measure request to first text, end of speech to first audible response, interruption to silence and time to verified action. Record correct tool and argument choices, duplicate writes, failed resumptions, tokens, provider cost and implementation effort.
4. Test a long conversation with a corrected deadline. Verify compaction preserves the correction, privacy limits and pending approvals. Check skill discovery, optional MCP support and background handoff.
5. Record package versions, commands, fixture IDs and sanitized evidence. Retain a failing trace for each defect. Compare maintenance, vendor dependence and effort to switch providers.

| Candidate | Pass conditions | Correct actions / attempts | Duplicate writes | First audio / interruption | Recovery | Cost and effort |
| --- | --- | --- | --- | --- | --- | --- |
| A. Minimal adapter | Untested | — | — | — | — | — |
| B. LiveKit Agents | Untested | — | — | — | — | — |
| C. External harness | Untested | — | — | — | — | — |
| D. LangGraph | Untested | — | — | — | — | — |

**Decision rule.** Keep LangGraph behind the host contract. If validation fails, isolate the failing boundary first. Revisit the decision through an ADR only when evidence justifies replacement. See the [recovery tests](../02-architecture/system-architecture.md#failure-modes-and-acceptance-tests).

## Reference checks

From the Agent Platform repository root, with the separate private Life Management source workspace available, run these checks.

```sh
cd ../life-management
python3 -B -m unittest discover -s tests -p test_contract.py
python3 -B examples/run_contract.py
python3 -B examples/run_integrations.py
```

**Observed on 24 December 2026** with Python 3.14.4 and jsonschema 4.19.2. All 30 reference contract tests passed. The first simulation verified a calendar move by reading back version 2. The second reported one reminder delivery after session shutdown and none on repeat.

These are synthetic checks of the skill's reference host. The demo advances its own simulated worker. Platform persistence, the real frontend, live media, external accounts, real-world beta outcomes and harness comparisons remain unverified.

## Related work

Use this guide for the implementation sequence. Keep issue updates focused on the evidence for each decision.

- [MVP #6](https://github.com/avinashboruah/agent-platform/issues/6) and [architecture #8](https://github.com/avinashboruah/agent-platform/issues/8)
- [Harness #17](https://github.com/avinashboruah/agent-platform/issues/17), [LangGraph #18](https://github.com/avinashboruah/agent-platform/issues/18) and [LangChain #19](https://github.com/avinashboruah/agent-platform/issues/19)
- [Skill packaging #28](https://github.com/avinashboruah/agent-platform/issues/28) and [Life Agent workflows #65](https://github.com/avinashboruah/agent-platform/issues/65)
- [Prototype #83](https://github.com/avinashboruah/agent-platform/issues/83), [LiveKit boundary #84](https://github.com/avinashboruah/agent-platform/issues/84) and [runtime comparison #85](https://github.com/avinashboruah/agent-platform/issues/85)
