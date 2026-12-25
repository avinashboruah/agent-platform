# Project vision

**Accepted · Version 1.0 · 20 December 2026 · [Issue #1](https://github.com/avinashboruah/agent-platform/issues/1)**

> Understand me. Organize my life. Challenge me. Work for me. Help me improve.

Build a team of personal AI agents. Each agent can work alone. Together, they help one person manage daily life, keep promises and make progress on long-term goals.

**The person sets the goals. The agents help carry the workload. The person stays in control.**

This is the direction we agreed on. The product is still in planning.

## Why build this?

A promise sits in an email. A deadline lives in Notion. A meeting moves. The calendar changes, but the work still needs doing. Today, the person has to notice the clash, make a new plan and remember to follow up.

We want the agent to connect those pieces. Find the promise. Check the time available. Flag the clash. Suggest a fix. Make the allowed changes. Check what happened. Tell the person what still needs attention.

If someone spends the day managing their agents, we missed the point.

## Decision 1 — What relationship do we want?

One person may need four kinds of help in the same day. **Supervisor and executive are the two main roles.** These are ways an agent can help. They do not require four separate agents.

| Role | What it does | Everyday example |
| --- | --- | --- |
| **Supervisor** | Tracks commitments, notices patterns and challenges excuses. | “You moved this task three times. Is it too big, or has the priority changed?” |
| **Executive** | Takes a goal, makes a plan and carries out the allowed steps. | “I split the work into three sessions. Friday is still too full. Which task can move?” |
| Assistant | Helps when asked. | “Your next meeting starts in 20 minutes. Here are the notes.” |
| Digital representative | Acts on the person's behalf within a specific delegation. | “You approved this reply to Sam. I sent it and checked that it went through.” |

### What good supervision looks like

Learn what the person cares about, how they work and where they get stuck. Notice progress as well as missed commitments. Ask before treating a pattern as a permanent preference.

If a person keeps skipping a two-hour study block, find out why. Maybe the goal changed. Maybe evenings are too crowded. Try a shorter morning session if they agree. Check later whether it helped.

A sick day is a reason to adjust the plan. A strict personality can still listen.

### What good execution looks like

The person says, “Help me finish this project in 30 days.”

1. Agree on what finished means.
2. Break the goal into milestones and small tasks.
3. Check real availability. Protect fixed commitments and rest.
4. Show what fits and what has to change.
5. Carry out the steps the person has authorized.
6. Verify results. Report failures and unfinished work.
7. Review progress and adjust the next plan.

A reserved hour means time was set aside. Only evidence or the person's confirmation tells us the work got done.

## Decision 2 — Who comes first?

**Build for ourselves first. Grow into a product anyone can use.**

| Stage | What matters |
| --- | --- |
| First user | Use the system in the project owner's daily life. Solve real problems and find out what becomes annoying. |
| Daily use | Make plans, reminders and follow-ups reliable enough to depend on. Remove steps that create extra work. |
| Other users | Try the same workflows with people who have different routines, tools, goals and comfort levels. |
| Consumer product | Let people get started, choose agents, control access and understand results without technical knowledge. |

Keep personal details, accounts and preferences separate from the software. A new user starts with their own information and choices. They should never inherit someone else's routines, private data or permissions.

Design for that future now. Build larger infrastructure when real usage demands it. Pricing, licensing and a public developer ecosystem remain open.

## Decision 3 — How much of life can it cover?

**Eventually, almost every part of a person's life. Start with daily responsibilities.**

People choose which parts of life they want help with. They can use just one agent. Adding a new area should leave the rest of their setup working.

### Life Agent comes first

Planning a useful day tests the things every future agent will need. Understand a goal. Remember relevant facts. Work with real tools. Respect limits. Recover when plans change.

- **Organize the day.** Turn goals into tasks. Prioritize, schedule focus time, protect breaks and move flexible work when needed.
- **Build routines and habits.** Track progress, notice repeated obstacles and suggest small changes.
- **Keep commitments.** Manage contacts, appointments, reminders, birthdays and follow-ups.
- **Connect daily tools.** Work with calendars, email, Notion, notes and other authorized services. Turn a promise in a message into a proposed task.
- **Handle errands.** Look up availability, gather documents and help with forms or bookings within the person's instructions.
- **Help the person improve.** Review the day and week. Compare the plan with what happened. Learn from corrections.

See the [Life Agent blueprint](../../agents/life-agent/README.md) for the detailed proposal.

### Finance Agent

Help people understand where money goes, use it wisely and work toward financial goals.

- Track income, spending, budgets, bills and subscriptions.
- Bring together authorized account, investment and trading information.
- Review performance, explain risks and compare possible scenarios.
- Flag unusual spending, upcoming payments and opportunities to save.

Reading an account, suggesting a change, placing a trade and moving money are separate actions. Permission for one grants no authority over the others. The exact limits on transactions remain open. Growth is a goal. Returns are never guaranteed.

### Social Media Agent

Help people manage their online presence across services such as LinkedIn, X, Instagram, WhatsApp, Facebook and YouTube.

- Research audiences, competitors, relevant trends and opportunities.
- Recommend what to create, when to publish and what equipment or setup would help.
- Plan content, draft posts, write scripts and prepare captions.
- Manage messages, comments, replies and publishing where the service and the user allow it.
- Review results and suggest what to try next.

Drafting a reply leaves it private. Sending it represents the person. The agent must know which action was authorized and for which account.

### Research and browsing are different

| Capability | Job | Example |
| --- | --- | --- |
| Browsing | Open a site, navigate pages and collect information. | Find three course pages and their prices. |
| Research | Ask a question, compare evidence, check sources and explain uncertainty. | Which course fits my goal, budget and available time? |
| Virtual computer | Operate a browser or application in a separate environment. | Fill the selected course's application and pause before submission. |

Research can use documents without opening a browser. A browser can download an invoice without doing research.

**Open question.** Should research be a skill every agent can use, a separate specialist for difficult investigations, or both? Test real cases before choosing.

### Where the system can grow

| Area | Examples |
| --- | --- |
| Career and learning | Job opportunities, networking, study plans and skill practice |
| Health and fitness | Exercise, nutrition, sleep and wellness routines |
| Relationships and communication | Staying in touch, remembering important dates and following up |
| Home and travel | Shopping, maintenance, bills, documents, bookings and itineraries |
| Engineering, creativity and business | Coding, writing, design, video, clients and projects |
| Personal knowledge and digital administration | Notes, files, applications, account management and privacy reminders |
| Leisure | Hobbies, games, music, movies and recommendations |

These are possible areas of help. A new area may need only a skill or a tool. Give it a dedicated agent when separate expertise or responsibilities justify one.

## Decision 4 — What should each agent feel like?

**Multiple identities. Each agent has its own personality. The user picks from options we provide.**

1. The product team creates and maintains the personality options.
2. The user chooses a personality for each agent and can switch later.
3. The agent adapts its tone to the situation within the chosen personality.
4. Users cannot create a personality from scratch or write a custom personality prompt.
5. A change in tone never changes permissions, privacy, factual standards or authority to act.

### Same situation, different voices

The user missed a planned work session. These examples illustrate possible styles. The final list of personalities is still open.

| Example style | What the agent might say |
| --- | --- |
| Direct supervisor | “You missed the session. Pick a new time or drop the task.” |
| Caring mentor | “What got in the way today? Would a smaller first step help?” |
| Calm planner | “There are 30 minutes free tomorrow morning. Move the first step there?” |

All three see the same missed session. All three respect the same calendar rules. None can move a protected meeting just because the user picked a stricter voice.

Agents can share relevant information with permission. The user should only have to explain a shared goal once. The Social Media Agent can know evenings are reserved without seeing private details from the calendar.

## One useful day, with and without the host

The **host** is the product that brings agents and tools together. Life Agent must also work on its own.

> “I promised to send a project update by 5 PM. I need two hours to finish it. Keep my 6 PM gym session.”

| Time | Life Agent on its own | Life Agent inside the host |
| --- | --- | --- |
| Morning | Reads the user's task and available calendar. Reserves two approved work blocks. | Builds the same plan. With permission, the host also supplies the promise from email and the linked project note. |
| Noon | A meeting takes one block. Only 45 minutes remain for an hour of work. Flags the 15-minute gap. | Flags the same gap. An available specialist can help gather missing material while the person works. |
| Afternoon | The user frees 15 minutes. Life Agent updates the plan and prepares a reminder. | Updates the same commitment. If the specialist fails, the plan survives and the missing material stays visible. |
| Before 5 PM | Checks whether the update went out. If it cannot verify delivery, asks the user. | Checks the authorized email tool for delivery evidence. A draft still counts as pending. |
| Evening | Keeps gym at 6 PM. Saves the outcome and carries forward any unfinished work. | Keeps the same commitments. Other agents receive only the outcome they need and are allowed to see. |

**What stays the same?** The deadline, protected gym time, permission limits, record of completed work and honest report of anything left. Restarting the agent or adding a host must never create a second reminder for the same job.

## When agents disagree

Imagine the person wants to grow a professional audience, save money and protect sleep.

The Social Media Agent suggests recording tonight. The Finance Agent flags the cost of new gear. Life Agent knows evenings are reserved for rest.

A useful result would be one clear choice. “Use your current setup and record Saturday morning, or change one of your limits?” The person decides. Each agent follows the agreed plan within its authority.

The person should never have to resolve three conflicting plans just to get one task done.

## Trade-offs we accept

| Choice | Benefit | Cost to watch |
| --- | --- | --- |
| Personal use first | Fast feedback from real days | One person's habits can bias the design. Test with other people later. |
| Broad vision, one agent first | A useful starting point | Some domains must wait. Test integration early with a small second agent. |
| Independent agents | People choose what they need | Shared facts can conflict. Give each commitment a clear owner. |
| Individual personalities | Different kinds of support suit different jobs | Too many voices can be tiring. Keep results and handoffs clear. |
| Curated personality choices | Predictable options that can be tested | Some preferences will be missing. Improve the selection through feedback. |
| Proactive help | Less work to remember | Too many interruptions create more work. Let people set limits. |

## How we will know it helps

- Does the person spend less time organizing work and more time doing it?
- Do fewer promises get forgotten when plans change?
- Can the person correct a mistake, change a priority or stop an action easily?
- Can they tell what happened, what failed and what still needs their decision?
- Does adding another agent reduce the work the person has to manage?

These questions guide the first trials. The [MVP issue](https://github.com/avinashboruah/agent-platform/issues/6) will turn them into measurable checks.

## What remains open

- **First release.** Which workflows, services and devices come first?
- **Learning and memory.** What may agents remember, share, correct and forget?
- **Autonomy.** Which actions run automatically, which need approval and which stay with the user?
- **Personalities.** Which presets, names, voices and avatars should ship?
- **Research.** When does a specialist add enough value to justify a separate agent?
- **Implementation.** Can the selected LangGraph workflow recover safely after interruption? Which browser tools fit the work?
- **Distribution.** How will people install or access the product? What license and business model make sense?

The first milestone is simple. **Help one person plan a real day, handle a disruption and keep a promise.**
