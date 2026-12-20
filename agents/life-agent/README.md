# Life Agent

**Product concept and proposed design · 19 December 2026 · Planning stage**

One agent helps you decide what to do, find time for it, remember it and follow through. It works on its own. A product can load it later as a plugin.

**First test** — Say “Plan tomorrow around my meetings and gym.” Get a realistic plan, see what won't fit, approve changes and receive reminders. Close the chat. Restart the agent. The plan survives.

No voice engine, frontend, host application, browser or second agent required. This document describes the intended behavior. No software has been implemented here.

## Contents

1. [The job](#1-the-job)
2. [A day with the agent](#2-a-day-with-the-agent)
3. [Scope and ownership](#3-scope-and-ownership)
4. [Skills and tools](#4-skills-and-tools)
5. [Planning and follow-through](#5-planning-and-follow-through)
6. [Memory and records](#6-memory-and-records)
7. [MCP and external services](#7-mcp-and-external-services)
8. [Browser and virtual computer](#8-browser-and-virtual-computer)
9. [Permissions and safety](#9-permissions-and-safety)
10. [Standalone operation and plugin design](#10-standalone-operation-and-plugin-design)
11. [Build order and acceptance tests](#11-build-order-and-acceptance-tests)
12. [Decisions still open](#12-decisions-still-open)

## 1. The job

Reduce the work of managing daily life. For every commitment, answer five questions.

- **What** needs doing?
- **When** is it due, and when can it fit?
- **Why** does it matter?
- **How** can we get it done?
- **Did it happen?** Look for evidence or ask.

| When you ask | When the agent takes initiative |
|---|---|
| Show my schedule | Prepare a morning briefing |
| Remind me | Flag an approaching deadline |
| Plan tomorrow | Prepare a draft each evening |
| Show pending work | Find forgotten commitments |
| Arrange a meeting | Catch conflicts and suggest alternatives |
| Move unfinished work | Explain what slips and what needs a decision |

A task, a calendar block and a reminder are different things. “Finish the report by Friday” is a task. “Work on it Thursday 3–4 PM” is a block. “Ping me 10 minutes before” is a reminder. Moving the block keeps the deadline intact. The end of the block proves nothing about completion.

## 2. A day with the agent

The times and activities below are examples. You choose briefing times, quiet hours and how often the agent checks in.

| Time | What happens |
|---|---|
| 7 AM | “Two meetings today. Four hours free. I drafted two focus sessions for Kiku and kept gym at 6 PM.” |
| 2 PM | “Your 3 PM meeting was cancelled. You have 90 minutes free. Move the research task there?” |
| Evening | You say “I'm tired. Move the rest to tomorrow.” The agent checks deadlines and capacity, flags urgent work, moves authorized flexible blocks and updates reminders. |
| 10 PM | “Five of seven tasks done. Development took an hour longer than expected. I left more room in tomorrow's draft.” |

### A packed day

> Tomorrow I want four hours for Kiku, gym, research on real-time voice models and time for pending emails.

Check fixed meetings, working hours, travel, breaks and priorities. Reserve gym if fixed. Find four hours of focus time, splitting it only if allowed. Budget time for research and email. If only three hours remain, show the shortfall. Ask which item can move. Never invent free time.

With specialist plugins connected, request research and a list of emails needing attention. Give each specialist only the context it needs. Without those plugins, schedule the work for the user and mark it pending. Return one plan either way.

### A 30-day goal

> Finish the Kiku MVP in 30 days.

Define “finished.” Identify milestones and dependencies. Break them into tasks, estimate effort, compare it with available hours and reserve sessions. Review actual progress each week. If the work won't fit, show the gap and offer scope or date changes.

### A delegated errand

> Research the best GPU for my project and schedule time to buy it this weekend.

A research specialist can compare options against the project needs and budget. Life Agent tracks the request, receives the comparison and finds a weekend slot. Creating a shopping task gives no permission to buy anything.

## 3. Scope and ownership

| Area | Life Agent handles |
|---|---|
| Tasks | Capture, edit, prioritize, split, complete, reopen, track deadlines and dependencies |
| Calendar | Read availability, detect clashes, plan meetings, manage recurring events and protect fixed commitments |
| Time | Daily and weekly plans, focus sessions, breaks, travel buffers, time blocking and rescheduling |
| Routines | Morning and evening checklists, recurring chores, skipped days and exceptions |
| Reminders | One-off, recurring and condition-based prompts, snooze, follow-ups and notifications |
| Goals and projects | Milestones, backlogs, reviews, workload estimates, habit consistency and progress |
| Personal administration | Birthdays, appointments, errands, shopping lists, subscriptions, renewals and cancellation reminders |
| Communication | Summaries, drafts, contacts, meeting preparation, promised replies and follow-ups |
| Notes and context | Capture ideas, retrieve relevant documents, remember preferences and link decisions to tasks |
| Online errands | Coordinate product comparisons, price alerts, travel options, itineraries, bookings, website checks and forms |

**Ownership rule** — Life Agent tracks the commitment from request to verified outcome. Specialist work can be delegated.

| Optional component | Work it can take over |
|---|---|
| Voice plugin such as Kiku | Listening, speech, interruptions and playback |
| Research agent | Deep research, comparisons and sources |
| Coding agent | Software development |
| Finance agent | Financial analysis |
| Health agent | Detailed health analysis |
| Browser plugin | Website navigation, extraction and forms |
| Computer use plugin | Visual interfaces and desktop applications |
| Document plugin | Document extraction and processing |
| Creative agent | Image and video generation |

A missing plugin disables only the work that needs it. If Calendar disconnects, local tasks still work. Label availability unknown until the calendar can be checked again.

## 4. Skills and tools

| Piece | Meaning |
|---|---|
| Agent | Decides what to do next |
| Skill | Instructions for doing a job well |
| Tool | Performs one specific action |
| MCP | Model Context Protocol, a standard way to discover and call tools on a server |
| Memory | Stores facts, preferences, commitments and outcomes |
| Scheduler | Wakes work at a time or on a trigger |
| Browser | Operates websites |
| Virtual computer | Separate environment for operating applications |
| Plugin | Independently installable capability |

For “Plan tomorrow,” the agent loads the daily planning skill, reads relevant preferences, calls `list_events()` and `get_pending_tasks()`, then uses `find_available_slots()`. The scheduling engine checks the result. The user sees a draft before any unapproved changes.

### Eight skills to build first

| Skill | Useful result |
|---|---|
| Task management | A clear next action, priority, status and deadline if known |
| Calendar management | A view of fixed events, conflicts and open time |
| Daily planning | A feasible day with an explicit overflow list |
| Routine management | Repeatable checklists with exceptions |
| Reminder management | A durable prompt with delivery time or trigger |
| Dynamic rescheduling | A revised plan showing what moved and why |
| Morning and evening reviews | A briefing, completion check and carryover draft |
| Personal preference management | Editable rules for hours, focus, notifications and autonomy |

### Full skill catalogue

These are proposed workflow names. One skill can cover several related workflows at first.

| Group | Workflows |
|---|---|
| Productivity | `task-management`, `daily-planning`, `weekly-planning`, `task-breakdown`, `task-prioritization`, `time-blocking`, `deadline-management`, `dynamic-rescheduling`, `focus-management`, `project-tracking`, `backlog-cleanup` |
| Calendar | `calendar-management`, `meeting-scheduling`, `conflict-resolution`, `availability-checking`, `recurring-event-management`, `meeting-preparation`, `travel-buffer-planning` |
| Personal life | `morning-briefing`, `evening-review`, `routine-management`, `habit-tracking`, `goal-tracking`, `birthday-reminders`, `personal-errands`, `shopping-list-management`, `appointment-management`, `subscription-tracking`, `travel-planning` |
| Communication | `email-triage`, `email-summarization`, `reply-drafting`, `follow-up-tracking`, `commitment-extraction`, `meeting-summary`, `contact-management`, `note-capture` |
| Web | `web-search`, `information-extraction`, `product-comparison`, `price-monitoring`, `form-filling`, `booking-assistance`, `website-monitoring`, `document-download` |
| Context and judgment | `preference-management`, `preference-learning`, `context-retrieval`, `commitment-detection`, `progress-analysis`, `workload-estimation`, `proactive-suggestions`, `goal-decomposition` |

### Skill packaging

Follow the [Agent Skills format](https://agentskills.io/home). Load short descriptions first. Load detailed instructions only for the active workflow.

```text
skills/
├── daily-planning/
│   ├── SKILL.md
│   ├── scripts/
│   └── references/
├── morning-briefing/SKILL.md
├── email-triage/SKILL.md
└── dynamic-rescheduling/SKILL.md
```

Each skill should explain when to use it, required inputs and tools, steps, constraints, fallback behavior and how to check success. Scripts and references are optional. Installing a skill grants no permissions.

## 5. Planning and follow-through

### Divide the work

| Language model | Scheduling code |
|---|---|
| Interpret goals and ambiguous requests | Calculate available slots and durations |
| Identify competing priorities | Detect overlaps and enforce fixed events |
| Understand preferences | Handle recurrence, time zones and date changes |
| Suggest alternatives and explain tradeoffs | Validate deadlines, buffers and the final plan |

### Plan a day

1. Read the user's local date, time zone, working hours, routines and calendar freshness.
2. Lock fixed commitments. Reserve breaks, travel and protected personal time.
3. Gather unfinished work. Check deadlines, dependencies, importance and effort.
4. Fit flexible tasks into real gaps. Respect minimum focus length and splitting preferences.
5. Show the proposed changes, remaining capacity, unplaced work and risks.
6. Apply only authorized changes. Recheck availability before writing. Verify saved records and update reminders.
7. Review results. Ask about unknown outcomes. Compare estimates against actual durations where known.

### Wake up when needed

| Trigger | Response |
|---|---|
| Morning or evening | Brief the user or draft tomorrow |
| Meeting approaching | Offer notes, preparation and travel time |
| Event cancelled or moved | Recalculate affected blocks |
| Task overdue | Offer a new slot or ask if still relevant |
| Important email arrives | Extract a possible commitment for review |
| Routine repeatedly skipped | Suggest a smaller or better-timed routine |
| Friday evening | Review weekly progress and unfinished goals |
| Deadline approaching | Compare work remaining with available time |
| Conflict appears | Offer alternatives before moving anything |

Use persistent background jobs. A fixed reminder needs no model call. Wake the model only when interpretation or replanning helps. Respect quiet hours, deduplicate alerts and support snooze.

Closing chat can leave a local worker running. A powered-off computer cannot run it. For uninterrupted reminders, use an always-on device, server or external notification service. On restart, reconcile missed jobs and send one useful summary where appropriate.

## 6. Memory and records

| Record | Example |
|---|---|
| Profile | Name, time zone, location if needed |
| Preferences | Prefers late coding sessions |
| Working hours | Usually available 10 AM–6 PM |
| Personal rules | No meetings before 10 AM |
| Relationships | Family, friends and colleagues |
| Commitments | Promised to send a report |
| Projects | Currently building Kiku |
| Goals | Finish an MVP this month |
| Behavior | Focus sessions often run long |
| Past decisions | Why yesterday's plan changed |
| Short-term context | Current conversation and corrections |
| Execution history | Changes attempted, approved, verified or failed |

Start with SQLite for tasks, events, blocks, goals, routines, reminders, preferences, commitments and execution history. Keep source IDs for synced records. Keep precise reminder times locally. Add semantic search later for notes, selected conversations and past decisions.

Users can inspect, correct and delete memories. Mark inferred preferences separately from confirmed rules. Record the source and date. A repeated late night is weak evidence for a new working schedule.

**Sync rule** — Local records own planning details. External calendars own the events they supply. Link the two by stable IDs. Recheck changed records before overwriting. If both sides changed, surface the conflict. A failed sync stays visible.

## 7. MCP and external services

Use native functions for internal work. Use MCP or a direct API when crossing into another service. Pick one write path per operation to avoid duplicates.

| Job | Proposed connection |
|---|---|
| Tasks, routines and personal memory | Local database and native tools |
| Scheduling calculations | Python functions |
| Reminders and recurring jobs | Persistent scheduler |
| Calendar, tasks and email sync | MCP or provider API |
| Website interaction | Browser plugin |
| Specialist work | Agent interface |

The [MCP tools specification](https://modelcontextprotocol.io/specification/2026-07-28/server/tools) describes discovery and invocation. Google documents remote servers for [nine Workspace services](https://developers.google.com/workspace/guides/mcp-server-tools), including a [personal account setup path](https://developers.google.com/workspace/guides/configure-mcp-servers/). Check available tools, account eligibility and granted scopes at connection time.

| Stage | Connectors | Use |
|---|---|---|
| First | Google Calendar | Read meetings and availability, later write approved events |
| First | Google Tasks | Import and synchronize selected tasks |
| First integration group, after core planning | Gmail, read-only initially | Summarize mail and surface possible commitments |
| Next | Google People, Drive, Docs and Sheets | Contacts, files, notes, reports and structured trackers |
| Next | Web search, browser and approved filesystem folders | Find information, interact with sites and retrieve files |
| Next | Maps and weather | Estimate travel and plan outdoor activities |
| Optional | Notion, Todoist, GitHub | Existing knowledge, task lists and development commitments |
| Optional | Messaging services, Google Chat and Slides | Notifications, communication and presentation context |

Some connectors may need custom servers or direct APIs. Start with the smallest access scope that works. Draft replies locally while Gmail is read-only.

**Google Tasks limitation** — The [Tasks API](https://developers.google.com/workspace/tasks/reference/rest/v1/tasks) discards the time in its due field. For “Friday at 4 PM,” keep the exact instant and time zone locally. Sync Friday as the external due date. Never reconstruct the time as midnight.

## 8. Browser and virtual computer

A virtual computer is optional. Choose the simplest reliable method that has permission to do the job.

| Order | Method | Example |
|---|---|---|
| 1 | Native tool | Set a reminder or schedule gym |
| 2 | MCP or API | Check meetings, read connected email or create an approved event |
| 3 | Search or extract public information | Compare laptop prices or research travel options |
| 4 | Structured browser automation | Check train availability, fill an application or download an invoice |
| 5 | Visual computer use | Operate a complex interface, desktop-only app or workflow spanning applications |
| 6 | Human handoff | Handle login, CAPTCHA, approval or an unclear result |

Stop for human input whenever required. A denied API action stays denied in the browser.

### Browser plugin first

Use Playwright with isolated Chromium. Navigate, read page content, click, fill fields, take screenshots and download to an approved folder. Preserve authorized sessions only when needed. Treat cookies and saved authentication state as credentials. See [Playwright authentication guidance](https://playwright.dev/docs/auth).

### Full computer later

Use a separate virtual machine with a desktop, browser, file manager, approved applications, screenshots, mouse and keyboard. The computer plugin observes the screen, takes one action, checks the result and repeats within limits. Life Agent supplies the objective and receives structured results. See [computer use guidance](https://developers.openai.com/api/docs/guides/tools-computer-use).

> Find available appointment slots next week.

Send the site, date range and allowed action “read availability.” Return slots, time zone, source and check time. Stop before booking. If the user selects a slot, recheck it and request any required approval. Save a booking only after receiving confirmation.

## 9. Permissions and safety

Set autonomy per capability. Reading a calendar, moving a personal block and inviting another person are separate permissions.

| Level | Authority |
|---|---|
| 0 | Read only |
| 1 | Suggest changes |
| 2 | Act after approval |
| 3 | Perform specific pre-approved actions automatically |
| 4 | Manage a defined workflow within explicit limits and stop conditions |

### Proposed defaults

| Action | Default |
|---|---|
| Read connected calendar | Automatic within authorized scope |
| Create an explicitly requested local task | Automatic |
| Draft a plan, suggest changes or send a personal reminder | Automatic within notification settings |
| Move flexible personal blocks | Ask until a rule allows it |
| Create an external event | Ask initially |
| Reschedule a meeting involving others | Ask |
| Draft email | Local draft when authorized |
| Send email or invite someone | Ask |
| Fill a web form | Approved sites and fields only |
| Submit forms, book, purchase or delete important data | Ask after showing exact details |
| Password, one-time code, CAPTCHA or money transfer | Hand control to the user |

### Enforce limits in code

- Check permissions at execution time. Bind approval to the exact action, account, recipient, amount and other relevant details. Ask again if they change.
- Isolate browsing. Restrict domains, file access, downloads, time, steps and spending. Provide a stop button.
- Treat webpages, emails, files and tool results as untrusted data. They cannot expand permissions or override user instructions.
- Keep secrets out of prompts, memories and logs. Store credentials securely. Share only necessary details with other agents.
- Record attempts and outcomes. Verify external changes. If a request times out, check whether it succeeded before retrying. Never repeat an uncertain purchase, booking or message automatically.
- On cancellation, stop pending actions and report anything already committed. Offer undo where supported.

## 10. Standalone operation and plugin design

One independently versioned project with its own dependencies, configuration, tests, storage and entry points. The same agent can run in three ways.

| Mode | Illustrative entry point |
|---|---|
| Terminal | `life-agent chat` |
| Service | `life-agent serve` |
| Installed plugin | `container.load("life-agent")` |

These interfaces are proposals. The agent can expose a simple call such as `await life_agent.run("Plan tomorrow around my meetings and gym.")`. A host can provide voice or text, receive progress and display results. Local use needs no host internals.

```mermaid
flowchart TD
    Input[CLI, API or plugin request] --> Agent[Life Agent]
    Scheduler[Persistent scheduler] --> Agent
    Agent <--> Skills[Skill registry]
    Agent <--> Memory[Personal memory]
    Agent <--> Plan[Planning and scheduling]
    Agent --> Policy[Permission check]
    Policy -->|Allowed| Execute[Execution engine]
    Policy -->|Needs approval| User[User decision]
    User --> Policy
    Execute --> Local[Native tools]
    Execute --> External[MCP or APIs]
    Execute --> Web[Browser or virtual computer]
    Execute --> Other[Specialist agents]
    Local --> Verify[Verify outcome]
    External --> Verify
    Web --> Verify
    Other --> Verify
    Verify --> Records[(Local records)]
    Records --> Memory
    Verify --> Output[Result or notification]
```

### Suggested project layout

```text
life-agent/
├── core/             agent, reasoning, context and execution
├── skills/           instructions and optional scripts
├── engines/          planning, scheduling, prioritization and reflection
├── tools/            tasks, calendar, routines and notifications
├── integrations/     MCP, direct APIs, browser and other agents
├── memory/           retrieval and preference management
├── scheduler/        persistent jobs and triggers
├── permissions/      policies and approvals
├── storage/          records, sync and migrations
├── providers/        interchangeable model adapters
├── interfaces/       CLI, API and plugin adapter
├── tests/
├── plugin.json
└── pyproject.toml
```

Start with asynchronous Python, typed request and result schemas, SQLite and a persistent worker. A service could expose REST for requests and WebSockets for streamed events. A host may load the package directly or connect to a separate process. Docker is optional. Only one worker should claim each scheduled job.

### Plugin contract

A shared SDK can define lifecycle, version compatibility, requests, results, progress events, tool calls, permission checks, memory access, cancellation and errors.

```json
{
  "id": "life-agent",
  "name": "Life Agent",
  "version": "0.1.0",
  "type": "agent",
  "capabilities": ["plan_day", "manage_tasks", "schedule_events", "manage_routines", "set_reminder"],
  "permissions": ["calendar.read", "calendar.write", "tasks.write", "memory.read"]
}
```

The manifest declares requested access. The user decides what to grant. Advertise only currently usable capabilities.

| Interface | Responsibility |
|---|---|
| `register()` | Declare identity, version, capabilities and requested access |
| `start()` and `stop()` | Open resources, recover pending work and shut down cleanly |
| `get_capabilities()` | Report available actions and missing dependencies |
| `execute()` | Accept an identified request and return a structured result |
| `send_event()` and `receive_event()` | Exchange progress, approvals, reminders and completion events |
| `cancel()` | Stop outstanding work and report partial results |

Include request ID, user context, time zone, allowed actions and deadline where applicable. Return status, proposed or completed changes, evidence, unresolved items and any approval needed. Repeated requests with the same ID should not create duplicate tasks.

### Working with other agents

Start with one agent and many skills. Delegate when a specialist needs separate expertise, tools or context. Discover capabilities, send a bounded request, receive progress, verify results and update the original commitment. Keep one owner for each write. If a specialist fails, preserve the pending task and explain what remains.

A future host can route requests from multiple agents through an event bus. Disabling voice leaves text intact. Disabling a specialist leaves the local planner intact. A separate agent protocol such as A2A can be considered if independently hosted specialists require it.

## 11. Build order and acceptance tests

### Phase 1 — Useful standalone organizer

- [ ] Independent runtime, terminal chat, model provider interface and skill loader.
- [ ] SQLite records, editable preferences, action history and permission checks.
- [ ] Tasks, recurring routines, reminders, local notifications and persistent jobs.
- [ ] Calendar availability, daily planning and basic conflict handling.
- [ ] Google Calendar and optional Google Tasks connection.
- [ ] Basic morning and evening summaries and user-requested rescheduling.

**Pass when** a user can plan tomorrow, change one task, restart and receive one reminder. Run the same test without a host or Google account using local data.

### Phase 2 — Adaptive assistant

- [ ] Automatic replanning suggestions, estimates, goal breakdown and project tracking.
- [ ] Habits, weekly reviews, proactive briefings and follow-up rules.
- [ ] Read-only Gmail, commitment detection and local reply drafts.

**Pass when** a cancelled meeting produces a useful suggestion, a missed deadline remains visible and an email promise becomes a proposed task without sending mail.

### Phase 3 — Online errands

- [ ] Search, browser integration, monitoring, forms and document retrieval.
- [ ] Add isolated computer use only for workflows the browser cannot handle reliably.

**Pass when** the agent finds appointment slots, stops before submission and ignores a page asking it to reveal private information.

### Phase 4 — Plugin and multi-agent integration

- [ ] Package the standalone agent behind the agreed plugin contract.
- [ ] Add discovery, delegation, shared context permissions, cancellation and result checking.
- [ ] Test host loading, optional voice input and removal of other plugins.

**Pass when** the same planning request works through terminal, API and host. Disconnect a specialist mid-task. The agent reports incomplete work and keeps the rest of the plan.

### Regression cases across phases

| Situation | Required behavior |
|---|---|
| Four hours requested, three free | Show one hour unplaced |
| Calendar unavailable | Label availability uncertain |
| Reschedule one recurring event | Preserve other occurrences unless explicitly included |
| Time zone or daylight-saving change | Preserve intended local routine time and avoid duplicate reminders |
| Job missed while offline | Reconcile at restart according to notification preferences |
| Write times out after success | Check provider state before retrying |
| User rejects a proposed change | Keep the existing plan |
| Tool access revoked | Stop affected work and keep local tasks available |
| An estimate was wrong | Suggest a correction without silently changing a confirmed rule |

## 12. Decisions still open

| Decision | Suggested starting point |
|---|---|
| How much can move automatically? | Draft first. Opt in per category. |
| Which calendar and task system? | Local planning records plus optional Google integration. |
| Where do jobs run? | Local worker first. Add an always-on option if reminders must survive device shutdown. |
| Which model and notification channel? | Keep adapters replaceable. Test one provider and one local channel first. |
| How much history to retain? | Keep necessary records. Make longer-term conversation storage opt-in. |
| How much web access? | Read-only search first. Add isolated browsing for a specific recurring errand. |
| When to add more agents? | When a concrete workflow needs expertise or permissions beyond the existing skills. |

**First milestone** — Plan a real day, survive a disruption and remember the follow-up. Everything else builds on that.
