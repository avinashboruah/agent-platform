# Research

Start with a decision the evidence could change. Scale the work to the uncertainty and cost of getting it wrong.

## Frame the comparison

Write down the user scenario, constraints, alternatives and success criteria before testing. Include a simple baseline such as a direct function call, existing component or deferring the feature. Compare like with like. Mark criteria as essential or optional.

| Question | Evidence to collect when relevant |
| --- | --- |
| Does it solve our problem? | Required behavior, missing features, overlap with existing components |
| Will it integrate? | Contract compatibility, supported versions, streaming, cancellation and failure behavior |
| Can we operate it? | Deployment requirements, local operation, maintenance, release history and support |
| What does it cost? | Setup effort, latency, resource use, ongoing charges and migration effort |
| Can we distribute it safely? | License terms, data flow, retention, permissions and security constraints |
| Can we replace it? | Provider-specific types, state export, alternative implementations and exit cost |

## Verify claims

- Prefer upstream documentation, source code, release notes and license files. Check version, publication date, deprecations and known limitations. Cite sources beside the claims they support.
- Label important claims as **documented**, **observed**, **inferred** or **unknown**. A successful demonstration covers only the tested conditions.
- Investigate conflicting sources. Explain which version or environment each describes. Leave unresolved discrepancies visible.
- Use synthetic fixtures for prototypes. Record commands, environment, exact versions, inputs, expected outcome, observed outcome and failures. Keep real accounts and paid actions out of a comparison unless authorized.
- Reuse identical inputs and evaluation criteria across candidates. Include a failure case. For variable model behavior, record the number of runs and variation. Report missing measurements honestly.

## Report the result

Use the [document template](../templates/document.md) for a substantial evaluation. Include the strongest alternative, reasons for rejection, remaining risks and the smallest follow-up experiment. Recommend adopting, building, keeping the baseline or deferring. Use the [decision guide](decision-making.md) before making a lasting commitment.

**Example experiment.** Compare direct routing with a workflow framework. Give both the same synthetic planning request and unavailable specialist. Check whether the local plan survives, whether duplicate writes occur and what the user sees. Record actual results separately from expectations.
