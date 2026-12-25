# Working on Agent Platform

Use the [working standards](docs/README.md#working-standards) to guide collaboration, discussions, research and decision-making. For coding agent instructions and review criteria, see [AGENTS.md](AGENTS.md).

## Take one question at a time

1. Pick a **Ready** issue from the [board](docs/board.md). Read its goal and completion criteria. Move it to **In discussion** when work starts.
2. Write a short agenda. Identify the user problem, assumptions and open questions. Use **Researching** when a decision needs evidence.
3. Compare realistic options, including keeping things simple. Check primary sources, dates, versions, costs, licensing, privacy and replacement effort where relevant.
4. Challenge the preferred option. Prototype uncertain behavior with synthetic data. Record what would change the recommendation.
5. Use **Decision pending** for an unresolved choice. Record the decision and trade-offs when agreed. Use an [ADR](docs/decisions/README.md) for decisions affecting multiple components.
6. Move to **In progress** while drafting or implementing. Use the [document template](docs/templates/document.md) and the path specified by the issue. Omit irrelevant sections.
7. Move to **Review** with evidence for the checklist. Update related issues, documentation links and the board. Close as **Done** once the criteria are met.

Skip stages that add no value. Reopen decisions when evidence changes. Split, combine or retire issues as needed. Link replacements and explain why.

## Change workflow

- Start from current main. Use a short branch name such as `docs/1-vision`. Keep commits focused.
- Reference the issue in the pull request. Use `Refs #1` for partial progress. Use a closing reference only when the change completes the issue.
- In review, check the outcome against the original problem, identify regressions and name any follow-up work.
- For new planning work, use the **Foundation or design decision** issue template. Keep the board row in sync with the issue.

## Checks for this stage

Run `git diff --check` for unstaged changes and `git diff --cached --check` for staged changes. Inspect new files with `git status --short`. Follow relative links, check issue numbers and preview Markdown tables and diagrams. Review the staged diff for secrets and personal data.

Follow the [Phase 1A setup guide](docs/08-engineering/development.md). Run the locked uv sync, Ruff formatting and lint checks, Pyright, pytest and CLI smoke check. Keep the smoke tests independent of credentials and external services.
