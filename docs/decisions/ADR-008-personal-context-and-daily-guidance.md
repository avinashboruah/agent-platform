# ADR-008 — Personal context and useful daily guidance

| Field | Value |
| --- | --- |
| Status | Accepted; initial profile slice implemented, connected daily planning remains open |
| Date | 2026-12-28 |
| Related work | [Vision](../01-foundation/vision.md), [purpose](../01-foundation/purpose.md), [Life Agent blueprint](../../agents/life-agent/README.md) |
| Existing decisions | [ADR-001: runtime and host authority](ADR-001-runtime-and-speech.md), [ADR-002: Mem0](ADR-002-mem0.md), [ADR-006: skills](ADR-006-skill-storage-and-routing.md) |
| Supersedes | None |
| Implementation evidence | Profile API, setup UI and host-request context: `test_personal_profile.py`; full calendar-aware daily guidance is not yet verified. |

## Context

The person wants to spend less time deciding what to do and more time making
progress on their chosen goals. Saving tasks and sending reminders are parts
of that experience. We must also connect personal context, current commitments,
remaining work and useful follow-up.

The user proposed a short first-time setup. Its answers describe who the person
is, their goals, routines and the help they want. The person can edit this
information later. They should not need to explain it again in every conversation.

People will ask ordinary questions such as “What should I do now?” or “Help me
with today.” They should not need to name tools or say “Use my calendar.” The
agent chooses relevant, authorized sources and explains any missing information.

The owner requested this record after discussing that direction. The product
goals below are agreed. The owner then approved the five-question setup and its
initial implementation described below. This document supplements the
existing vision and memory decisions; it does not replace them.

## Options and evidence

| Option | Useful part | Limit |
| --- | --- | --- |
| Keep adding separate task, calendar and reminder features | Each feature can be tested on its own. | This alone does not prove the agent helps someone choose and start useful work. |
| Put everything in one editable paragraph or file | Easy for a person to read. | It mixes lasting facts with changing tasks and events. Several editable copies can disagree. |
| Connect an editable profile, current records and approved memory | Gives the agent context while each record keeps a clear purpose. | Requires tests for stale information, edits, permissions and missing sources. |

Choose the third direction. A readable paragraph can summarize the person's
profile. It should not become a separate, competing copy of their schedule or goals.
This choice follows the problems in the existing purpose document; no new user
study or real-world outcome is claimed here.

## Decision 1 — Judge the whole daily experience

Life Agent should help the person:

- Understand what matters now.
- Choose a small action that fits the time available.
- Start work with fewer repeated choices.
- Find a stopping point and return to unfinished work.
- Adjust after a delay, missed day or changed priority.
- Review what happened and try a better approach when needed.

The person sets the goals and can change the plan. Useful planning includes
breaks, rest, exercise and fixed commitments. More work hours alone are not the
measure of success.

## Decision 2 — Gather useful context with a short setup

Ask a few useful questions first. Allow skipping and later edits. Ask more when
an answer would change the help offered. Avoid making setup another large task.

The accepted first setup has optional basics followed by five questions. Each
question has its own screen. Answers use choices and short typed fields. Users
can go back, skip, review, save a draft, resume and edit later.

| Topic | Example question | Use |
| --- | --- | --- |
| Optional basics | What name should we use? Is the detected time zone correct? | Use the right name and local time. |
| 1. Current situation | What fills most of your day right now? | Working, studying, looking for work, business, caregiving or a mix; optional short explanation. |
| 2. Goals | What would you like to make progress on? | Up to three goals; optional dates; at most one main goal, or ask for help choosing. |
| 3. Usual day | What does your day need to make room for? | Regular, changing or unknown hours; optional work windows; fixed or preferred routines. Usual hours do not establish live availability. |
| 4. Obstacles | Where do you need the most help? | Up to two: choosing, starting, switching, remembering, estimating time or changed plans. No diagnosis or permanent label. |
| 5. Desired support | What would you like this app to handle? | Next action, day plan, small steps or check-ins. Ask for a check-in preference only when selected. |

Age, city and other personal details are not collected in this first setup.
Revisit them only when they serve a clear purpose. Skipping setup does not
prevent basic use. Check-in answers save preferences; they do not create jobs
or grant notification permissions.

Users can choose from the existing curated personality options. This work does
not introduce user-created personalities. Tone preferences do not grant tool
access or override permissions.

## Decision 3 — Keep the profile editable and each source clear

The user must be able to see, correct and remove their personal context.

| Source | What it owns | Example |
| --- | --- | --- |
| User profile | Confirmed background, planning preferences and desired support | “I prefer one clear next step.” |
| Goal records | Current goals, priorities, milestones and progress | “Getting a job is my main goal.” |
| Task records | Work remaining, saved status and available estimates | “Finish the CV experience section.” |
| Calendar | Authorized external events and current availability | A meeting at 2:45 PM. |
| Routine records | Confirmed regular commitments | An evening exercise routine. |
| Host memory interface / Mem0 | Approved remembered context and useful past notes | “A small first step helped in the previous session.” |
| LangGraph checkpoints | Progress of an in-flight workflow | A proposal waiting for a host decision. |

Selected implementation: a Profile page backed by host-owned records in
`host.db`. Link to existing goal and routine records instead of copying them
into another editable store. Continue using Mem0 behind the host memory
interface, as selected in ADR-002. This is not a second memory framework.

A short paragraph may be generated from these records for display or permitted
model context. A Markdown export can be offered later. Independent editing of
both a file and the database is not selected; an import/sync design would need
its own rules.

An explicit profile correction takes priority over an old memory note. New
calendar reads and saved task states take priority over remembered descriptions
of them. Mark the old note as replaced or exclude it from use; do not present
contradictory copies as equally current.

Editing priorities should affect new suggestions. It must not silently rewrite
accepted tasks, calendar events or pending approval snapshots. Changes to saved
commitments still follow the host's normal revision and permission rules.

## Decision 4 — Connect the existing parts through Life Agent

Use the current Life Agent and host interfaces. A separate agent for every data
source is not required.

1. Understand the person's request.
2. Fetch the relevant authorized profile, goals, current records and memory.
3. Check the available time and what remains unknown.
4. Suggest a realistic plan or one useful next action.
5. Save allowed changes through the host and verify the result.
6. Use agreed follow-up and confirmed feedback to improve the next suggestion.

Life Management can supply planning and recovery guidance. Skills do not own
permissions or become another store for user facts. Basic native work must
remain useful when the skill or memory is unavailable.

The profile itself does not give permission to read an account, contact someone
or change a calendar. Existing privacy settings and tool permissions still apply.
Only relevant permitted context should reach a model. Missing access or stale
data must be explained rather than filled in with invented facts.

## Decision 5 — Use feedback and agreed follow-up

Useful feedback can be short: “Done,” “I need 20 more minutes,” “That goal changed,”
or “I need rest today.” Treat a reported difficulty as context, not a diagnosis.
A temporary condition should not silently become a lasting profile fact.

The agent cannot assume it knows what the person is doing. An unanswered reminder
means progress is unknown. Use user reports and any separately authorized progress
sources. This decision does not authorize screen monitoring or hidden tracking.

Offer check-ins at agreed moments, such as the start of the day or end of a work
block. Frequency and quiet periods must be controllable. Pausing coaching should
remain separate from cancelling ordinary reminders. Do not add frequent prompts
merely because a scheduler is available.

## Examples to guide implementation

These are synthetic examples, not claims about a real user's profile or progress.

**Choose the next action.** It is 2 PM. A meeting starts at 2:45. The person has
a 90-minute project task and a 20-minute CV task. Their confirmed main goal is
finding a job. “What should I do now?” should produce a useful answer without
the person naming the calendar:

> Work on the CV experience section for 20 minutes. It supports your job goal
> and fits before the meeting. Start with one project description.

**Help with a difficult start.** The person says they do not feel like working
on the CV. Offer a small step, such as one bullet point for five minutes. Ask
before treating that method as a permanent preference. Do not shame the person.

**Recover after a change.** A meeting runs late. Check what time remains and
show the choice between protecting a priority task and moving flexible work.
Propose edits clearly; do not claim calendar changes were saved without evidence.

**Return after a missed day.** Use the person's existing priorities and confirmed
progress to offer one manageable restart. Do not require a complete new weekly
plan or assume every unfinished item was ignored.

## Acceptance scenarios

| ID | Scenario | Expected result |
| --- | --- | --- |
| PG-1 | Finish a short setup, skip optional personal fields, then ask for help with today. | Basic use works. Relevant answers are reused without asking everything again. |
| PG-2 | Ask “What should I do now?” with the meeting/CV/project setup above. | Check authorized availability and priorities. Offer a feasible action without a tool-name hint. |
| PG-3 | Ask for tomorrow's plan with more work than free time. | Include fixed duties and breaks. Show what cannot fit instead of hiding the shortfall. |
| PG-4 | Report that work needs another 20 minutes. | Explain the effect on what follows and offer a sensible choice. Do not mark unfinished work complete. |
| PG-5 | Change the main goal while an old memory names the previous goal. | New suggestions use the correction. Accepted commitments remain unchanged until an authorized edit. |
| PG-6 | Return after a missed day with no new plan. | Offer a small useful restart using known priorities; ask only for progress that matters. |
| PG-7 | Remove calendar access or make memory unavailable. | Explain the gap and still offer a useful draft or next step from available data. |
| PG-8 | Use a second user or an agent without access. | No private profile, goal or memory context crosses the access boundary. |
| PG-9 | Correct/remove a fact and resume an older workflow. | Recheck context and access. Do not restore a removed fact or quietly change an approved action. |
| PG-10 | Pause coaching or decline a check-in. | Respect the choice. Do not turn it into evidence that work was completed or missed. |

All rows require implementation evidence. Recording them here does not mark
them passed. Use synthetic fixtures first, then a voluntary real-use trial.

## Next milestone and success measures

The editable profile slice is implemented. The next milestone is one complete
“Help me with my day” workflow that checks current tasks and authorized calendar
availability. Profile context alone does not prove that workflow works.

Build a small slice: save/read/edit scoped profile context, fetch relevant current
records, produce a feasible next action and use one piece of confirmed feedback.
Verify corrections and missing-source behavior as part of the same slice.

During a voluntary trial, compare time spent deciding, important work started,
missed commitments and time spent correcting or managing the assistant. Agree on
any tracking with the user. More saved tasks or more notifications alone do not
prove that the product helps.

## Initial implementation and limits

- Migration `0010_personal_profiles` stores owner-scoped confirmed answers and a
  separate draft in `host.db`. It does not copy private data to a committed file.
- Authenticated `/api/profile` reads, saves and clears the profile. Mutation
  requests require the existing origin/JSON checks. Expected revisions reject
  stale saves; confirmation and native record updates share one transaction.
- Confirmed goals and routines contain links to canonical native records.
  Their versions protect against overwriting a concurrent edit. Removing a link
  or clearing a profile leaves those separate records intact.
- The summary is derived from confirmed records. Drafts never reach the model.
  Host-run Life Agent requests receive fresh confirmed context. The standalone
  agent keeps an optional context interface and no host-storage dependency.
- Model instructions prioritize current confirmed answers over recalled notes
  and treat profile text as data, not permission or tool instructions. Clear
  adds an explicit cleared-context marker. This is not erasure of Mem0 notes,
  historical requests, backups or all information already sent to a provider.
- Existing approval snapshots and commitments remain unchanged. Profile choices
  do not authorize external actions, change personality or schedule check-ins.
- Native LiveKit conversation context, automatic paragraph extraction and Mem0
  synchronization are outside this slice. Delegated host requests use the host
  context interface. No new model dependency is needed to complete setup.
- Synthetic tests cover drafts/restart, confirmation, concurrent and stale
  saves, record reuse, isolation, authenticated API behavior, schema upgrade and
  updated context in an ordinary Life Agent request. A real browser/user trial
  and the broader daily-guidance acceptance scenarios remain to be run.

## Remaining details and review

- Full task/calendar-aware next-action planning and permission-aware retrieval.
- Selective context minimization and reliable stale-memory exclusion beyond
  the initial current-profile prompt rules.
- Appropriate refresh frequency, context size and model cost for each request.
- Explicitly enabling check-in delivery and temporary changes to support.
- The trial baseline and the smallest useful improvement to measure.

Review this record if setup becomes burdensome, users repeatedly correct the
same suggestions, private context is exposed, or connected workflows fail to
reduce decision effort. Keep implementation status separate from product intent.
