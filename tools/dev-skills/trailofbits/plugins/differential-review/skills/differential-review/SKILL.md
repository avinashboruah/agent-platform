---
name: differential-review
description: Review an authorized change for correctness, regression risk, permissions and test coverage.
---

# Defensive change review

Compare the requested change with its base. Trace affected callers, permissions and persistent state. Check that denied and interrupted actions remain safe. Use repository history to understand removed checks. Verify conclusions with ordinary regression tests and synthetic fixtures.

## Review checklist

- [ ] All changed files analyzed
- [ ] Check changed permissions and error paths against existing tests.
- [ ] Findings reference specific line numbers and commits.

Report affected locations, observed impact, verification steps and coverage gaps in the requested format. Do not publish findings or create files unless requested.

Adapted from Trail of Bits under CC BY-SA 4.0. See the project development skills index for source and changes.
