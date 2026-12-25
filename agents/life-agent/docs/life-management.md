# Life Management skill

**Product brief · 23 December 2026 · Proposed first version**

Help someone answer three questions every day. **What should I start? When should I stop? What comes next?**

Life Management will be an optional skill that teaches an AI agent how to plan a realistic day, follow up on commitments and adjust when life changes. It should still help on day four, when motivation drops and the user has stopped maintaining yesterday's plan.

This brief describes what to build. The installable skill, its tools and the Skills Library are still to come.

## The first experience we want

> “I need to apply for a job today. I also want to work on my project. Keep my 6 PM workout. I have two hours free this morning.”

Suppose the user has a saved job listing, no other morning commitments and wants to start at 9 AM. One possible reply follows.

> Start at 9 with the saved application. Spend 30 minutes drafting the first answer. At 9:30, check what's left. Take a 10-minute break, then work on the project until 10:50. Use the last 10 minutes to save your progress and decide when to finish the application. Keep 6 PM free for exercise.
>
> I haven't changed your calendar. Would you like me to save these blocks?

The plan names the first action, gives each activity a stopping point and leaves time to switch. Drafting one answer does not complete the application. It stays open until the user confirms submission or an authorized tool verifies it.

## Why people need it

The first user described a cycle. Gathering information from different apps takes effort. Building a detailed schedule takes even more. For two or three days the plan works. Then motivation drops. The same person must decide what matters, check what got done and rebuild tomorrow's schedule. Eventually the plan gets abandoned.

Even a perfectly timed reminder can fail. A person may know it is time to switch and still prefer an interesting project to an uncomfortable application. Sometimes they worry about losing their place in unfinished work. The skill should help the agent find out which obstacle matters before choosing a response.

### All 16 problems from the purpose document

These come from the first user's experience. The responses are ideas to test. Some depend on other skills or connected tools.

| # | Problem | What the user faces | How Life Management could help |
| --- | --- | --- | --- |
| 1 | Mental overload | Too many promises and deadlines to remember. | Keep a short list of commitments that need attention today. |
| 2 | Fragmented information | A promise is in email, notes are in Notion and time is in a calendar. | Bring authorized details into one plan and link back to the originals. |
| 3 | Planning overhead | The morning disappears into making a schedule. | Prepare a first draft from goals, routines and available time. |
| 4 | Lack of consistency | Exercise, skincare and project work slip after a few days. | Make routines easy to resume after a missed day. |
| 5 | Procrastination | An uncomfortable task keeps moving to tomorrow. | Find a small step that makes real progress today. |
| 6 | Lack of accountability | Nobody checks whether work happened. | Agree on a check-in and ask about the result. |
| 7 | Poor prioritization | Enjoyable work crowds out a time-sensitive task. | Show what will slip before extending a session. |
| 8 | Decision fatigue | Every break brings another choice between work, study and job hunting. | Recommend one next action and explain why it matters now. |
| 9 | Forgotten commitments | A workout or promised reply comes to mind too late. | Place a reminder where the person can still act on it. |
| 10 | Reactive days | A sudden meeting breaks the whole schedule. | Replan the affected time and protect fixed commitments. |
| 11 | Repetitive digital work | Dates and notes get copied between apps by hand. | Reuse linked records and ask authorized tools to update them once. |
| 12 | Limited insight into patterns | Long coding sessions repeatedly displace exercise. | Show the pattern and ask what got in the way. |
| 13 | Gap between goals and action | “Become an AI engineer” gives no direction for today. | Turn one milestone into a concrete learning or project task. |
| 14 | Tool management overhead | Keeping the tracker updated becomes another chore. | Reuse verified results and ask only for missing information that matters. |
| 15 | Lack of continuity | The user repeats their goals and unfinished work each morning. | Resume from the last confirmed plan and a short restart note. |
| 16 | Missed opportunities | A relevant job opening expires before the user acts. | Turn an opportunity supplied by the user or another skill into a dated next step. |

## What we are building

One installable **Life Management** skill with eight related workflows. The agent should load the guidance relevant to the request. A small task should take a small interaction.

| Workflow | Example request | Useful result | If a tool is missing |
| --- | --- | --- | --- |
| Tasks | “Help me finish the project report.” | Next actions, estimates, dependencies and a clear finish condition. | Return a checklist the user can copy. |
| Routines | “Plan my evening around exercise and skincare.” | A repeatable sequence with a shorter version for busy days. | Give the sequence in chat and explain how to save it. |
| Habits | “I keep skipping my workout.” | Identify a likely obstacle and try one small adjustment. | Ask about recent attempts instead of guessing from missing history. |
| Reminders | “Remind me to wrap up ten minutes before gym.” | A verified reminder at the right local time with a clear action. | Give the exact time and say that no alert was scheduled. |
| Calendar | “A meeting moved into my study block.” | Show the conflict and offer a free slot without moving fixed events. | Ask for availability or label the plan provisional. |
| Daily planning | “What should I do first today?” | A realistic order, start and stop times, breaks and a list of what cannot fit. | Use only the time and commitments the user provides. |
| Reviews | “Review my week and prepare Monday.” | Separate completed, pending and unknown outcomes. Pick one adjustment. | Review only the evidence available in the conversation. |
| Goals | “Help me prepare for AI engineering jobs.” | Propose milestones and one action for today. | Provide a draft and leave unsaved milestones visible. |

The skill can schedule an existing workout, study session or job application. Creating a personalized workout program, researching vacancies, sending email and organizing an entire document library are separate capabilities. An agent can call those capabilities when available and bring their results into the plan.

## Who does what?

| Component | Responsibility |
| --- | --- |
| Life Agent | Understand the person, choose the right skill, weigh competing priorities and communicate in the chosen personality. |
| Life Management skill | Supply the questions, strategies, workflows and checks that guide planning and follow-up. |
| Tools and storage | Validate requests, enforce permissions and keep authoritative records of tasks, calendar events and outcomes. |
| Scheduler and notifications | Run authorized background jobs and deliver check-ins even after chat closes, provided the service is running. |
| Memory provider | Supply relevant approved preferences and remember useful strategies with permission. |
| Platform | Let people find, install, assign, update, disable and remove skills. Connect approved tools and services. |
| LiveKit | Carry a voice or video interaction when available. Text planning must work independently. |

**Without the skill**, Life Agent should still answer ordinary questions, help make a simple list and use available tools for basic tasks and reminders. **With the skill**, it can connect a long-term goal to today's schedule, help with a difficult transition and review whether the change helped.

Use the same task and calendar records in both cases. A task says what must get done. A calendar block reserves time to work on it. A reminder prompts action. Moving a block should preserve the deadline. Ending a block should never mark a task complete.

## How we will use it

### First, in a compatible existing agent

1. Package the instructions under a single `life-management/SKILL.md` entry point. Keep detailed workflows in reference files. Add scripts only where reliable calculations or checks require them.
2. Install the package through a compatible host's skill mechanism. Start with synthetic commitments and no live accounts. Check which tools, storage and background services the host provides.
3. Ask in plain language, “Plan tomorrow around my meetings and gym.” Inspect the draft before allowing changes.
4. Repeat with calendar access disabled. The user should still get a useful draft with any assumptions clearly stated.
5. Test saving and restarting with a storage provider. Without one, offer a copyable summary and explain that the next session may need it.

The first portability test should work without Agent Platform, LiveKit or a specific agent framework. Tool access may come from the host directly or through an optional MCP connection.

### Later, in Agent Platform

1. Open **Skills Library**, search for **Life Management** and review its source, version, required services and requested access.
2. Choose **Install** and assign it to Life Agent. Connect only the accounts and permissions the user wants. Installing the package alone grants no account access.
3. Use text or voice as usual. Life Agent selects the workflow. A user should never have to know which reference file or tool to invoke.
4. Let the agent handle familiar routines within existing instructions. Ask before changing protected time, taking an unapproved action or resolving a meaningful conflict on the user's behalf.
5. Let users disable the skill. Preserve their tasks and history. Show which pending reminders remain active and offer a choice about future check-ins.

## How the skill should adapt

**Adaptive delegation** means the user sets priorities and limits once. The agent handles routine planning inside those limits. If a new interview overlaps a protected commitment, show the conflict and let the user decide.

**Adaptive experimentation** means changing the approach when repeated reminders fail. Establish what happened, try one small change, check the result and keep, revise or stop the experiment. The person can stop at any time.

| What happened | What to try | What to check |
| --- | --- | --- |
| The person forgot exercise. | Tie the reminder to the end of work. | Did it arrive early enough to act? |
| The person saw it but wanted to keep coding. | Agree on a stopping point and save a one-line note about where to resume. | Was switching easier? Could they resume later? |
| A meeting took the planned time. | Find a new opening and show what else would move. | Did the new plan protect fixed commitments? |
| The next task felt overwhelming. | Start with one application question or one small project change. | Did the person start and make progress? |
| The person did not answer. | Leave the result unknown. Follow the agreed check-in policy. | Is another prompt welcome or adding pressure? |

The same missed task can have different causes. Ask a short question when the answer would change the response. A stricter personality never grants extra authority. With permission, remember which strategies helped and when.

## First build and acceptance checks

Start with **one day, one disruption and one follow-up**. Build the planning workflow and a way to resume unfinished work before expanding all eight workflows. Use the following checks with synthetic data.

- [ ] **Plan.** Given four hours of work and three hours free, show the one-hour shortfall. Preserve fixed events and real deadlines.
- [ ] **Switch.** Help the user pause interesting work, record where to resume and start an uncomfortable priority task.
- [ ] **Recover.** Move a meeting into the plan. Revise only the affected work and ask about unresolved conflicts.
- [ ] **Verify.** Reject a calendar change and confirm nothing was written. Retry an uncertain save without creating a duplicate.
- [ ] **Follow up.** With a scheduler connected, close the chat and confirm one reminder arrives. Without a scheduler, confirm the agent reports that no reminder was set.
- [ ] **Resume on day four.** After two productive days and one missed day, offer a realistic next step without making the user rebuild the schedule.
- [ ] **Remove.** Disable the skill. Confirm basic agent functions and saved commitments remain available.

### The day-four test

> “I stopped following the plan yesterday. I don't want to plan everything again.”

The agent could offer one next step.

> “Yesterday's application still shows as open. Did you send it? If it's still pending, let's spend ten minutes on the first unanswered question. Your 6 PM workout can stay where it is.”

This is the main test of the idea. Can the user get moving again without first doing the work of a planner and supervisor?

## How we will judge usefulness

Compare similar weeks with and without the skill. Establish a baseline before setting targets.

1. **Starting important work.** What share of priority tasks started within the agreed window? Keep the original plan so rescheduling cannot hide missed starts.
2. **Planning effort.** How many minutes per day went into deciding, replanning, updating tools and correcting the agent?
3. **Follow-through.** How many deadlines passed without completion or a deliberate decision to change them?

Also check whether follow-ups felt useful. A plan that looks complete but requires constant supervision has failed.

## Decisions still open

- Which compatible host and storage provider should we test first?
- Which actions can run automatically, and which require confirmation?
- When should follow-ups stop? How should quiet hours work?
- Which capabilities belong in the portable package and which should the host supply?
- Should the skill move to a separate private repository? Portability can be tested before that choice.

## Project references

- [Purpose and problems to solve](../../../docs/01-foundation/purpose.md) — user needs, the original 16 problems and proposed measurements.
- [Project vision](../../../docs/01-foundation/vision.md) — user control, individual agents and long-term direction.
- [Life Agent proposal](../README.md) — background on the wider agent. This brief groups the eight planning workflows under one skill.
- [Issue #28](https://github.com/avinashboruah/agent-platform/issues/28) and [Issue #65](https://github.com/avinashboruah/agent-platform/issues/65) — packaging and workflow design.
