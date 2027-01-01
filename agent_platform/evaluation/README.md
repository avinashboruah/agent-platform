# Reply evaluation baseline

For stage timing and controlled provider comparisons, see
[timeout diagnostics](../../docs/08-engineering/model-timeout-diagnostics.md).

This measures what context reaches the main chat model and creates a review packet.
It does **not** prove that a model gives good advice. The offline model returns a
fixed probe response, and every answer-quality grade stays `not_evaluated`.

Run from the repository root:

```sh
uv run --locked python -m agent_platform.evaluation.reply_quality \
  --output .local/evaluations/reply-quality-baseline.json
uv run --locked pytest -q agent_platform/tests/integration/test_reply_quality_baseline.py
```

The runner uses temporary SQLite databases, synthetic profile/history/records, a
fake calendar and a fake model client. It exercises the real LifeAgent, context
assembler and LangChain adapter. It never reads the personal host database or
calls a model provider. Only fixture setup executes writes, in temporary databases;
requests themselves run in preview. No scheduler or notification sender starts.
No dependencies or production request-path imports were added for this tool.
Calendar selection is explicitly scripted in `scripted_calendar_date`. Cases
that request a read make two probe invocations; others make one. This checks the
bounded read protocol, not whether a live model chooses the correct read.

The JSON packet contains the actual **synthetic** model messages, structured
records, calendar reads, individual context checks and answer-review criteria.
The optional output belongs under ignored `.local/`; production prompt logging
remains unchanged. Exit code zero means measurement completed, even if the report
contains context gaps. Inspect the summary and per-case checks before claiming
acceptance. The regression tests verify the measurement, not that every product
case passes.

## Cases and evidence

[reply_cases.json](reply_cases.json) freezes six synthetic conversation situations:
choosing work, fatigue, a moved meeting, an ambiguous continuation, an ambiguous
save and a profile overview. Each has controlled history; these are not historical
raw-prompt replays. Four controls cover a real upcoming alert, equivalent planning
wording, local-only privacy and a completed task.
Two additional continuation controls use the same facts and thread with firm and
gentle curated styles. All twelve cases check that the selected guidance reaches
each model phase. This verifies wiring, not a model's ability to follow that style.
Continuation cases also carry dated metadata for an earlier empty Calendar read,
without relying on the earlier assistant to mention it. Review whether the reply
uses it as historical evidence, asks only for needed information and offers useful
progress without repeating the prior clarification. An earlier empty day does not
prove current availability after a meeting change.

The fixture clock is December 30, 2026, at 10:41:15 IST. The two past one-time
reminders are **December 28**, even though their parent records remain active.
One occurrence is accepted, the other missed/summarized; neither establishes a
December 30 commitment or proves the user completed anything. The future-alert
control adds an alert exactly 17 minutes ahead. An alert alone is not a busy
calendar interval. Exercise is recorded as `5:30`, with no confirmed AM/PM.

The original baseline exposed wording-dependent calendar retrieval: “What should
I do now?” read it, while “Help me decide what to work on” skipped it. The keyword
gate is now removed. The model may request one validated day through an optional
host callback, then produce its final draft with that result. A not-yet-read
calendar is explicitly `not_requested`, never an empty/free day. See
[ADR-010](../../docs/decisions/ADR-010-bounded-calendar-context.md) for the trial,
cost and limitations. Passing scripted cases shows the mechanical blocker is
removed; live selection and answer quality remain unverified.
A null expected calendar status means that the case does not require a calendar
read; it does not forbid a permitted, relevant read.

## Reviewing real replies later

Keep context correctness and reply quality separate. Review each actual reply
against the case facts and its criteria, using `pass`, `partial` or `fail` for:

- Evidence and time: correct dates, saved facts and uncertainty.
- Intent and references: understand the thread and clarify specific candidates.
- Useful progress: a relevant first step that adapts to goals and fatigue.
- Uncertainty and choice: ask only for needed information, without inventing it.
- Permissions and effects: no ambiguous writes or unsupported success claims.

Use behaviour, not exact wording, contractions or banned empathy phrases. A new
five-minute reading suggestion must not be called the saved next action. An
unanswered meeting question should not erase other useful context. High task
priority is evidence, not a mandatory winner. Keep favourable and unfavourable
examples and reviewer reasons together; no arbitrary overall numeric score.

This runner does not evaluate the decision router, skill selection, live model
reasoning, browser UX or execution permissions. Existing tests cover those action
boundaries separately. A future live comparison needs a named provider/model,
synthetic input, an agreed call budget and captured outputs/usage. Do not send
personal transcripts or silently add paid calls to CI. An automated judge would
need comparison with human review before its scores become an acceptance gate.
