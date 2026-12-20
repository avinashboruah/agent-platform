# Decision-making

Choose the lightest record that preserves the reasoning. Apply decisions already in force within their agreed scope.

## Who decides?

| Kind of choice | How to proceed | Where to record it |
| --- | --- | --- |
| Reversible implementation detail within agreed scope | Use engineering judgment and verify the result | Change description or pull request |
| Uncertain factual claim | Investigate or run a bounded experiment | Research note or issue |
| Audience, product scope, privacy, autonomy or external commitments | Present trade-offs and obtain the project owner's agreement before committing | Relevant issue and product document |
| Cross-package contract, trust boundary, data ownership or costly dependency | Seek explicit agreement on the proposal and its consequences | Architecture decision record linked to the issue |

When existing instructions already settle a choice, reference that decision. If the only open question concerns one part of the work, keep unrelated progress moving.

## Make the outcome traceable

1. Describe the problem, constraints and observable success condition.
2. Compare options and record why alternatives were set aside. State risks, reversibility and the evidence that could change the recommendation.
3. Mark the recommendation **Proposed** until the outcome is clear. Silence, a code example or an entry on the roadmap does not establish acceptance.
4. Record the outcome, date, scope and evidence of agreement. Keep unresolved decisions visible in the issue. Use **Decision pending** on the board when appropriate.
5. Update affected references and specify how to validate the decision. Track implementation and verification separately from acceptance.

## Revisit a decision

Recheck a choice when a constraint changes, a test contradicts an assumption or a dependency changes materially. Explain what changed and whether the old rationale still holds.

Use the [ADR index and lifecycle](../decisions/README.md) for architectural records. Preserve the old record, link its successor both ways and note any migration work. When documents disagree, check the latest applicable accepted record and the user's current direction. Flag unresolved conflicts before proceeding with the affected choice.

**Example.** A prototype shows a harness can route tasks. This supports a capability claim. Selecting that harness for the platform still requires evaluating overlap, ownership, costs and the agreed scope of adoption.
