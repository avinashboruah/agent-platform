# Documentation index

| Need | Start here |
| --- | --- |
| Pick the next issue | [Planning board](board.md) |
| Understand who the platform serves | [Project vision](01-foundation/vision.md) and [purpose](01-foundation/purpose.md) |
| Plan the first build | [MVP](01-foundation/mvp.md) and [architecture](02-architecture/system-architecture.md) |
| Set up the CLI and run tests | [Development guide](08-engineering/development.md) · [Compatibility notes](08-engineering/development-setup.md) |
| Implement the MVP step by step | [Implementation plan](08-engineering/implementation-plan.md) |
| Implement conversation continuity and audit improvements | [Conversation and reliability plan](08-engineering/conversation-and-reliability-plan.md) |
| Measure reply context and prepare answer reviews | [Offline reply evaluation](../agent_platform/evaluation/README.md) |
| Diagnose model timeouts and calendar delays | [Request-stage diagnostics](08-engineering/model-timeout-diagnostics.md) |
| Use connected tools from chat | [MCP agent wiring](08-engineering/mcp-agent-wiring.md) |
| Verify memory, skills and connections | [Memory and skill checks](08-engineering/memory-and-skill-verification.md) |
| Understand saved personality and planning limits | [Curated style and budgets](decisions/ADR-012-curated-personality-and-planning-limits.md) |
| Read GPT Dots research notes | [GPT Dots research folder](03-research/gpt-dots/README.md) |
| See proposed assistant behavior | [Life Agent blueprint](../agents/life-agent/README.md) |
| Prepare a proposal or research note | [Document template](templates/document.md) |
| Trace a major decision | [Decision index](decisions/README.md) |
| Connect personal context to useful daily guidance | [Profile and daily workflow decision](decisions/ADR-008-personal-context-and-daily-guidance.md) |
| Review a change | [Contribution guide](../CONTRIBUTING.md) |

## Working standards

- [Collaboration](standards/collaboration.md) covers scope, independent judgment and session handoffs.
- [Discussion](standards/discussion.md) covers agendas, alternatives and open questions.
- [Research](standards/research.md) covers sources, reproducible comparisons and uncertainty.
- [Decision-making](standards/decision-making.md) covers authority, acceptance and revision.

See [AGENTS.md](../AGENTS.md) for coding and review rules and [CONTRIBUTING.md](../CONTRIBUTING.md) for the repository workflow.

## Where new documents belong

Follow the target path in the issue. Create a section when its first document is ready and link it here.

| Proposed location | Subject |
| --- | --- |
| `docs/01-foundation/` | Vision, purpose, principles, scope and roadmap |
| `docs/02-architecture/` | Packages, plugin lifecycle, contracts and compatibility |
| `docs/03-research/` | Harness, framework and provider comparisons, prototype results |
| `docs/04-runtime/` | Skills, tools, context, execution and recovery |
| `docs/05-memory/` | Data ownership, sharing, retention and migration |
| `docs/06-orchestration/` | Routing, delegation, events and failure isolation |
| `docs/07-security/` | Permissions, privacy, sandboxing and budgets |
| `docs/08-engineering/` | Development, testing, observability and distribution |
| `agents/life-agent/docs/` | Agent-specific requirements and acceptance scenarios |

Use Draft, In review, Accepted or Superseded for general documents. Date important changes and link the issue and supporting decision. The Life Agent blueprint is a proposal. See the [system architecture](02-architecture/system-architecture.md) and [runtime decision](decisions/ADR-001-runtime-and-speech.md) for the selected stack.
