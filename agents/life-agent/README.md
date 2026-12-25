# Life Agent

**Product guide · 24 December 2026 · Agent in planning**

Life Agent is a personal supervisor and executive. It helps you decide what matters, takes care of everyday work you authorize and follows up when a plan slips. You set the goals and decide what it can do on your behalf.

**First milestone.** Plan tomorrow, handle a disruption and keep one promise. Start with text and local data. The same agent should later work inside Agent Platform, with optional skills and LiveKit voice.

**What exists today.** Life Management is a separate private skill in internal beta. The Life Agent runtime, frontend and live integrations described here are planned. The examples below describe intended behavior.

| Start here | What you will find |
| --- | --- |
| [Project vision](../../docs/01-foundation/vision.md) and [purpose](../../docs/01-foundation/purpose.md) | Who we are building for and why people struggle to follow a plan |
| [Life Management brief](docs/life-management.md) | The optional skill's eight workflows and user scenarios |
| [Platform MVP guide](../../docs/01-foundation/mvp.md) | Implementation order, beta contract, LiveKit tests and harness comparison |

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

The first user can spend more time building a schedule than following it. After two or three days, keeping the plan up to date becomes another job. Life Agent should earn its place on day four, when the user has little motivation and yesterday's work is still open.

| Role | What the user can expect |
|---|---|
| Supervisor | Notice a missed commitment, ask what happened and help the user get moving again. |
| Executive | Turn a goal into steps, coordinate the right tools and verify the result. |
| Assistant | Answer a question or handle a quick request without starting a planning session. |
| Representative | Act for the user only within a specific delegation, such as sending an approved reply. |

The first two roles are central. For every commitment, answer five questions.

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

### How it should behave

**Adaptive delegation.** Handle familiar work within standing instructions. If an interview conflicts with a protected commitment, show what would move and let the user choose. Asking for a draft gives no authority to submit it.

**Adaptive experimentation.** If a reminder failed, find out why. Someone who forgot a workout might need an earlier reminder. Someone who saw it and kept coding might need a stopping point and a note about where to resume. Try one agreed change, check if it helped and stop if it adds pressure.

**One recognizable identity.** Users can choose and switch curated personality presets. Life Agent can adjust its tone within a preset. Users cannot write custom personalities. A firmer tone never expands account access or authority. Loading another skill keeps the same agent and preferences.

## 2. A day with the agent

The times and activities below are examples. You choose briefing times, quiet hours and how often the agent checks in.

| Time | What happens |
|---|---|
| 7 AM | “Two meetings today. Four hours free. I drafted two focus sessions for Agent Platform and kept gym at 6 PM.” |
| 2 PM | “Your 3 PM meeting was cancelled. You have 90 minutes free. Move the research task there?” |
| Evening | You say “I'm tired. Move the rest to tomorrow.” The agent checks deadlines and capacity, flags urgent work, moves authorized flexible blocks and updates reminders. |
| 10 PM | “Five of seven tasks done. Development took an hour longer than expected. I left more room in tomorrow's draft.” |

### A packed day

> Tomorrow I want four hours for Agent Platform, gym, research on real-time voice models and time for pending emails.

Check fixed meetings, working hours, travel, breaks and priorities. Reserve gym if fixed. Find four hours of focus time, splitting it only if allowed. Budget time for research and email. If only three hours remain, show the shortfall. Ask which item can move. Never invent free time.

With specialist plugins connected, request research and a list of emails needing attention. Give each specialist only the context it needs. Without those plugins, schedule the work for the user and mark it pending. Return one plan either way.

### A 30-day goal

> Finish the Agent Platform MVP in 30 days.

Define “finished.” Identify milestones and dependencies. Break them into tasks, estimate effort, compare it with available hours and reserve sessions. Review actual progress each week. If the work won't fit, show the gap and offer scope or date changes.

### Day four

> “I missed yesterday. I don't want to plan everything again.”

If the previous plan is available, use it. “The job application still shows as open. Did you send it? If it's pending, let's spend ten minutes on the first question. Your 6 PM workout can stay where it is.” If there is no saved history, ask for one priority and the time available. Never invent yesterday's outcome.

### A delegated errand

> Research the best GPU for my project and schedule time to buy it this weekend.

A research specialist can compare options against the project needs and budget. Life Agent tracks the request, receives the comparison and finds a weekend slot. Creating a shopping task gives no permission to buy anything.

## 3. Scope and ownership

The first release focuses on planning and follow-through. The following table describes the wider product. Connected services, online errands and specialist agents come later.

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

### Everyday requests beyond planning

| Request | Life Agent's job | Where it stops |
|---|---|---|
| “Find AI jobs that match my résumé.” | With permission, use search or a Job Hunting skill to shortlist openings. Offer to schedule time for applications. | Show sources and deadlines. Get approval before sharing a résumé or submitting a form. |
| “Find a train from Guwahati to Delhi tomorrow.” | Use an available provider or browser. Compare departure, arrival, class, price and when availability was checked. | If live inventory is unavailable, say so. Show the exact journey and total for approval before booking. |
| “Download this month's invoice.” | Use an authorized connector or isolated browser and verify the file reached the approved folder. | Hand off authentication when needed. A webpage cannot grant further access. |
| “I spent ₹250 on lunch and ₹600 on petrol.” | Record two authorized entries in one expense ledger. Confirm amounts, currency, date and categories from saved records. | Resolve possible duplicates before retrying. Leave budgeting, investing and advice on how to use money to Finance Agent. |
| “Check my interview email and prepare me for Friday.” | Use authorized email access to find the time, contact lookup for the organizer and research for preparation. Offer a study block through Life Management. | If a connector is missing, work from supplied details. Ask before replying or sending an invitation. |

Life Agent can retrieve recorded expenses and total them when permitted. Finance Agent may analyze the same ledger under its own permissions. Avoid copying transactions into separate agent memories. If Finance Agent is unavailable, leave the strategy question pending while keeping the saved entries accessible.

**Ownership rule** — Life Agent tracks the commitment from request to verified outcome. Specialist work can be delegated.

| Optional component | Work it can take over |
|---|---|
| LiveKit | Optional voice, video and calls. A session can end while authorized work continues |
| Research skill or future specialist | Compare evidence and explain uncertainties. Whether this needs a separate agent remains open. |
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

### What changes when Life Management is installed?

| Request | Life Agent alone | With Life Management enabled |
|---|---|---|
| “Add a task and remind me.” | Use configured task and scheduler tools. Report what was saved. | Use the same tools. Relate the task to a goal or routine when useful. |
| “Plan my day.” | Suggest a simple order from available time and priorities. | Estimate effort, check constraints, protect breaks and explain what cannot fit. |
| “I keep missing exercise.” | Ask what happened and suggest a next step. | Compare permitted history, propose one adjustment and review the outcome. |
| “My meeting moved.” | Explain the conflict using available information. | Replan affected blocks and preserve protected commitments and deadlines. |

Basic actions still need their underlying tools. Without a scheduler, offer a reminder time and explicitly say no alert was registered. Without calendar access, label availability unverified. Missing tools must never turn a draft into a success claim.

### One skill, eight workflows

The [Life Management skill](docs/life-management.md) covers tasks, routines, habits, reminders, calendar coordination, daily planning, reviews and goals. Its guidance helps Life Agent choose an approach. The host authorizes execution, owns persistent state and supplies tools. A skill can propose a reminder but cannot wake itself after the chat closes.

In the planned **Skills Library**, review the package, install it, assign it to Life Agent and enable it. Show available and blocked workflows. Request permissions separately. On disable or removal, stop new skill invocations, preserve saved records and explain which scheduled jobs remain active.

### Candidate workflows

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

The first integration target is the private `life-management` beta, version `1.0.0-beta.1`. Load its [Agent Skills](https://agentskills.io/home) entry point and read only the guidance needed for the current task.

```text
life-management/
├── skill.json          package identity and compatibility
├── capabilities.json   workflow requirements, fallbacks and evidence
├── SKILL.md            instructions and routing
├── references/         workflow, problem and strategy guides
├── schemas/            input and output formats
└── scripts/            optional stateless helpers
```

Use the versioned capability contract to check required tools. Installing the package grants no permissions. Reuse the same authorized task, calendar and reminder services for native and skill-assisted requests. See the [MVP integration guide](../../docs/01-foundation/mvp.md#first-workflow-bindings) for operation names and evidence requirements.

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
| Projects | Currently building Agent Platform |
| Goals | Finish an MVP this month |
| Behavior | Focus sessions often run long |
| Past decisions | Why yesterday's plan changed |
| Short-term context | Current conversation and corrections |
| Execution history | Changes attempted, approved, verified or failed |

Use host SQLite for tasks, events, blocks, goals, routines, reminders, enforceable settings, commitments and execution history. Keep source IDs for synced records and precise reminder times locally. Access approved preferences and notes through the host's [Mem0-backed memory interface](../../docs/02-architecture/system-architecture.md#memory-provider-and-deletion). Basic planning works when memory is offline.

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

Keep a single Life Agent implementation behind replaceable interfaces. The standalone launcher supplies local services. Agent Platform supplies the equivalent services in hosted mode. LangGraph runs the workflow behind a replaceable interface. Packaging remains open. These entry points are illustrative.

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

### What the platform supplies

The platform shell provides the agent registry, Skills Library, capability checks, tool connections, memory providers, persistent jobs and notifications. Standalone mode can supply local equivalents. Both paths check permissions on reads and writes, including access to context.

LiveKit supplies real-time communication. Disconnecting stops the conversation. Cancelling a pending action and cancelling a saved reminder are separate requests. The user can resume through text. Use native speech-to-speech for conversation. Delegate work through the host to LangGraph and verify the [same demo](../../docs/01-foundation/mvp.md#the-first-demo).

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

Start with one agent and one optional skill. Delegate when a specialist needs separate expertise, tools or context. Discover capabilities, send a bounded request, receive progress, verify results and update the original commitment. Keep one owner for each write. If a specialist fails, preserve the pending task and explain what remains.

A future host can route requests from multiple agents through an event bus. Disabling voice leaves text intact. Disabling a specialist leaves the local planner intact. A separate agent protocol such as A2A can be considered if independently hosted specialists require it.

## 11. Build order and acceptance tests

Follow the [platform build order](../../docs/01-foundation/mvp.md#build-order) for engineering details. Use synthetic data and a local provider for the first demo.

> “I have 9 to 11 free. My application needs 30 minutes and my project needs two hours. Keep my 6 PM workout. Remind me ten minutes before it starts.”

### First release checks

- [ ] Start in a terminal without optional skills, a second agent or LiveKit. Capture a task and retrieve it after restart.
- [ ] Enable Life Management through the frontend. Show a 30-minute shortfall before breaks. With a new 30-minute meeting inside that window, show a full hour of overflow.
- [ ] Protect the workout. Save the approved change once. Leave a rejected change untouched. If a write times out, check its outcome before retrying.
- [ ] Deliver one 5:50 PM alert with the worker running after chat closes. Replay the trigger without delivering a duplicate. Distinguish registration from delivery.
- [ ] Interrupt a LiveKit test session and resume by text. Confirm no duplicate task or lost commitment.
- [ ] Disable the skill and disconnect a dummy specialist. Keep the task and reminder history accessible. Basic actions still work.
- [ ] Resume after a missed day with one useful next step. Ask about unknown outcomes before marking a task complete.

Track how often important work starts on time, minutes spent planning and correcting the assistant, and commitments missed without a deliberate change. Compare similar weeks with and without assistance.

### Later milestones

- Connect calendar, task and email providers one at a time. Keep local planning available during outages.
- Add job search, travel lookup, browser errands and expense capture as separate capabilities. Test the approval boundary for each.
- Expand specialist delegation when a real workflow requires it. Verify that a failed handoff cannot lose a commitment or broaden access.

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
