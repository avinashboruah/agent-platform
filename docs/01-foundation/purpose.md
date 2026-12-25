# Purpose and problems to solve

**Version 1.0 · 23 December 2026 · [Issue #2](https://github.com/avinashboruah/agent-platform/issues/2)**

Help people decide what matters, follow through and get back on track when plans change or motivation drops. The agent should reduce the work of planning and checking progress, especially on the days when keeping a schedule feels like another chore.

A useful plan answers three questions. What should I start? When should I stop? What will I do next?

## Decisions we are carrying forward

The [project vision](vision.md) sets the direction.

- Start with one person's daily life. Test with other people before assuming their needs match.
- Give the agent four roles. It can assist, supervise, execute and represent the user when authorized. Supervision and execution come first.
- Start with daily responsibilities. Eventually support almost every area of life. People choose where they want help.
- Give agents individual identities and a choice of curated personalities. Users can switch presets. They cannot create custom personalities. Adapt tone to the situation while keeping permissions unchanged.

The first user recognizes all 16 problems below. Keep them in scope for investigation. We still need to learn which cause the most harm and which are common across users.

## The 16 problems

| # | Problem | What it looks like |
| --- | --- | --- |
| 1 | Mental overload | Keep deadlines, errands and promises in your head all day. |
| 2 | Fragmented information | A promise lives in email, the notes in Notion and the available time in a calendar. |
| 3 | Planning overhead | Spend the first part of the morning building a plan from scratch. |
| 4 | Lack of consistency | Exercise, skincare or project work keeps slipping out of the routine. |
| 5 | Procrastination | Move the same uncomfortable task to tomorrow again. |
| 6 | Lack of accountability | A missed commitment gets no follow-up. |
| 7 | Poor prioritization | Interesting work takes the time reserved for an important job application. |
| 8 | Decision fatigue | Repeatedly decide whether to study, apply for jobs or work on a project. |
| 9 | Forgotten commitments | Remember a promised reply or workout after the opportunity has passed. |
| 10 | Reactive days | Discover a clash when it is already too late to protect both commitments. |
| 11 | Repetitive digital work | Copy dates, organize files and look up the same details across apps. |
| 12 | Limited insight into patterns | Miss how often long project sessions crowd out other goals. |
| 13 | Gap between goals and action | Want a job in AI but have no concrete learning task for today. |
| 14 | Tool management overhead | Spend time maintaining trackers, calendars and the assistant itself. |
| 15 | Lack of continuity | Explain the same goal, preference or unfinished task in every session. |
| 16 | Missed opportunities | Notice a relevant opening, useful development or deadline too late. |

## What the first user's day adds

These details help explain how the problems overlap.

- **Morning direction.** Basic morning activities are already clear. The uncertainty begins when choosing the first meaningful task.
- **Competing priorities.** Building a project, finding a job, learning relevant AI skills and keeping up with the world all compete for attention. Exercise and personal care also need protected time.
- **Time estimates and task size.** A broad goal leaves several decisions open. Which small step comes next? How long should it take? What counts as enough for today?
- **Stopping and switching.** Starting a project can be easy. Pausing it to begin a less appealing task can be hard, even with a visible clock.
- **Overthinking.** Imagining many possible outcomes can consume the time available for the next concrete action.
- **Sudden changes.** An unexpected event can leave the rest of the day without a clear plan. Rebuilding the whole schedule adds work.
- **Supervision and follow-up.** The user wants help checking progress on goals, tasks and routines, including what to do during a planned workout.
- **Knowledge and administration.** Organize notes and documents, surface useful information at the right time and handle authorized repetitive work.

## Why the current routine breaks down

The first user described a cycle that often lasts only two or three days.

1. **Setup takes too long.** Tasks, notes and commitments live in different places. The user gathers them manually and spends more time planning than intended.
2. **The user has to direct every step.** The tools wait for the user to decide what to do and when. The user still has to turn goals into a day that fits their life.
3. **Follow-up falls on the same person.** Nobody checks what actually got done or prepares the next step when something slips.
4. **Motivation drops.** The plan stays the same while the day changes. The user gravitates toward more appealing work and eventually stops maintaining the plan.

The person has to be both planner and supervisor on the days when they have the least energy for either job. Putting every task in one place would help with setup, but it would still leave both jobs to the user.

### A test for day four

Suppose yesterday's job application is still open. The user returns with little motivation and has made no plan for today. Can the agent check what happened, use the person's existing priorities and suggest one realistic next action without asking them to rebuild the schedule?

> Yesterday you planned to apply for one role. Did you send it? If it's still open, we can spend ten minutes on the first question before returning to the project.

Test whether the person can resume after a missed day. Track time spent replanning and whether the next priority action starts. A smaller step should still move the original goal forward. Repeatedly postponing uncomfortable work would hide the problem.

## Why switching can be hard

Imagine a project block ends at noon. The next task is a job application. At 4 PM the project is still open and the application is untouched.

The first user identified a combination of reasons, in this order of importance.

1. **Primary.** The project is interesting. The application matters but feels uncomfortable.
2. **Also common.** The user knows the scheduled time has arrived and still feels reluctant to switch.
3. **Sometimes.** Leaving a piece of work unfinished feels uncomfortable.

A missed exercise session can involve forgetting. Continuing a project after seeing the clock is a different situation. We should test different responses. Losing track of time, poor estimates and a lack of consequences remain possible explanations in other situations. They were not established as the main causes here.

### One response to test

> It's noon. You planned to apply for a job. Want to save your next project step and open the application, or take ten more minutes and decide what moves?

If the user chooses to switch, save a short restart note such as “Run the calendar tests next.” Make the next task small enough to start, such as opening one saved job listing. Follow up at an agreed time.

If the user chooses to keep working, show what loses time. Let the person decide. Count an intentional change separately from a forgotten commitment. Ask later whether the intervention helped.

## What people should be able to delegate

**Agreed direction — adaptive delegation.** The agent handles established routines and ordinary daily planning within the user's instructions. It brings the user in when priorities conflict, circumstances change significantly or a consequential choice needs their judgment. The user can revise the plan at any time.

| Responsibility | How the agent could help |
| --- | --- |
| Planning | Break goals into steps, estimate time and prepare a realistic day. |
| Supervision | Notice missed starts and stops, check progress and help the person recover. |
| Execution | Organize documents and complete authorized tasks, then verify results. |
| Improvement | Review repeated problems, suggest one change and check whether it worked. |

## Adaptive experimentation

**Agreed direction.** When a plan repeatedly fails, try a different way to help. Keep the user in control of the goal and the limits on what the agent can do.

1. **Notice the pattern.** Check what actually happened. An unanswered reminder leaves the outcome unknown.
2. **Find the obstacle.** Use what the person has shared. Ask a short question if the answer would change the next step.
3. **Try one small change.** Stay within the person's agreed boundaries. Ask before changing a protected commitment.
4. **Check the result.** Did the person make progress? Did the change make their day easier or add pressure?
5. **Keep, change or stop.** With permission, remember what helped and under what conditions. Drop an approach that adds work or that the person dislikes. The user can stop the experiment at any time.

### Example — five missed workouts

The person says they saw every reminder but kept coding because stopping meant losing their place. Try saving a short note about where to resume before the next workout. At the agreed check-in, ask whether that made it easier to stop and start exercising. If it did, offer to keep the habit. If it did not, ask what got in the way before trying something else.

### Proposed role of the Life Management skill

The Life Management skill could teach the agent how to distinguish likely causes, what to try and how to tell whether it helped. The same missed task can have several explanations. If the cause matters and is unclear, ask a short question.

| What happened | Response to try |
| --- | --- |
| The person forgot the workout. | Offer a reminder tied to the end of work. |
| They saw the reminder but wanted to finish coding. | Save a restart note and agree on a stopping point. |
| A meeting took the workout slot. | Find another opening and flag any competing priority. |
| The next task feels too big. | Pick a small first step and check whether it helped them start. |

Life Agent would apply the skill in the context of the whole day. Tools would enforce permissions and carry out allowed changes. If a response keeps failing, revisit the cause before repeating it.

## Three priorities to test

This ranking is a proposal based on the first user's examples. Compare a normal week with a similar week using assistance. Agree on targets after measuring the starting point.

| Proposed rank | Problem | Improvement to measure |
| --- | --- | --- |
| 1 | Important work gets postponed when switching is hard. | Increase the share of planned priority tasks started within an agreed window. Keep the original plan visible so rescheduling cannot hide missed starts. |
| 2 | Choosing and rebuilding the day consumes attention. | Reduce minutes spent deciding what comes next, replanning and managing the assistant each day. |
| 3 | Commitments slip without follow-up. | Reduce the weekly count of commitments that pass their deadline without completion or a deliberate decision to change them. |

Also track time saved on delegated work after subtracting supervision and correction time. Keep this test simple. If tracking becomes another chore, simplify it.

## Trade-offs and open questions

- Given a broad goal, may the agent add new tasks directly to the schedule, or should the user approve the proposed milestones first?
- A firm prompt may help someone switch or break valuable concentration. When should the agent follow up, and when should it leave the user alone?
- Should the agent ever challenge a repeated pattern without being asked for feedback? A missed task alone cannot tell us why it happened.
- A fixed schedule reduces decisions but can make disruptions harder. Which commitments should stay protected when time runs short?
- More delegation saves effort only when checking and correcting the result takes less time. Which recurring task should we try first?
- Does the proposed ranking reflect the biggest costs in a real week? What would count as a meaningful improvement?
