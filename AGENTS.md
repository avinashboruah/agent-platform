# Instructions for contributors using coding agents

## Before editing

- Read the root README, relevant issue, linked proposals and applicable decision records. Check the current diff and preserve unrelated work.
- State the user problem and acceptance test. Distinguish existing behavior, proposals and accepted decisions.
- Keep work scoped to the active issue. Surface a decision that changes audience, scope, permissions or data handling for discussion.

## Design and implementation

- Keep Life Agent runnable independently. Treat the host and other agents as optional integrations. Test missing capabilities explicitly.
- Start with the smallest real workflow. Prototype uncertain boundaries with a test double before adding a shared abstraction.
- Compare alternatives before choosing a framework. Give each responsibility one owner, including retries, approvals, scheduling and writes.
- Keep private data local unless authorized. Use synthetic fixtures and fake services for tests. Redact secrets, identifiers and personal content from logs and examples.
- Check permissions at execution time. Avoid repeating an uncertain external write. Record the actual outcome.

## Verify and hand off

- Use the checks described in [CONTRIBUTING.md](CONTRIBUTING.md). Run applicable package tests once available. Report what ran and what remains unverified.
- Keep documentation, affected issues and decision references consistent with changes. Link evidence and call out assumptions.
- Record major decisions with the ADR template. Preserve past reasoning when revising an accepted decision.
- Respect the requested scope for publishing, merging and closing issues. A draft alone does not satisfy an issue's acceptance criteria.
