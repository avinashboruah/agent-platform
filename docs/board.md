# Planning board

[All issues](https://github.com/avinashboruah/agent-platform/issues/) · [Workflow](../CONTRIBUTING.md) · [Decision log](decisions/README.md)

## Current work

| Backlog | Ready | In discussion | Researching | Decision pending | In progress | Review | Done |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [Remaining open issues](#issue-register) | [#28](https://github.com/avinashboruah/agent-platform/issues/28) · [#3](https://github.com/avinashboruah/agent-platform/issues/3) | — | — | — | [#36](https://github.com/avinashboruah/agent-platform/issues/36) | — | [Closed issues](https://github.com/avinashboruah/agent-platform/issues/?q=is%3Aissue+is%3Aclosed) |

Move issue links between columns as work changes. Open issues outside the active columns are in the backlog. GitHub tracks closed work. This board is maintained in Markdown.

The [vision](01-foundation/vision.md) is accepted and [architecture v1.0](02-architecture/system-architecture.md) is **frozen** (future major changes require an ADR). The [purpose](01-foundation/purpose.md) and [MVP](01-foundation/mvp.md) define the first demo. Phase 1A–1D now has a local CLI, approval, task storage and replay demo. Next work is portable Life Management integration in [#28](https://github.com/avinashboruah/agent-platform/issues/28). Memory, voice, scheduling and hosted UI still need implementation evidence. Start with synthetic data.

## First prototype sequence

| Goal | Suggested order |
| --- | --- |
| Define the problem and first demo | [#1](https://github.com/avinashboruah/agent-platform/issues/1) → [#2](https://github.com/avinashboruah/agent-platform/issues/2) → [#3](https://github.com/avinashboruah/agent-platform/issues/3) → [#4](https://github.com/avinashboruah/agent-platform/issues/4) → [#5](https://github.com/avinashboruah/agent-platform/issues/5) → [#6](https://github.com/avinashboruah/agent-platform/issues/6) |
| Agree on the standalone and host interfaces | [#8](https://github.com/avinashboruah/agent-platform/issues/8) → [#11](https://github.com/avinashboruah/agent-platform/issues/11) → [#12](https://github.com/avinashboruah/agent-platform/issues/12) |
| Plan memory and routing | [#36](https://github.com/avinashboruah/agent-platform/issues/36) → [#45](https://github.com/avinashboruah/agent-platform/issues/45) |
| Validate LangGraph and evaluate optional adapters | [#17](https://github.com/avinashboruah/agent-platform/issues/17) → [#18](https://github.com/avinashboruah/agent-platform/issues/18) → [#19](https://github.com/avinashboruah/agent-platform/issues/19) |
| Define permission boundaries | [#53](https://github.com/avinashboruah/agent-platform/issues/53) → [#54](https://github.com/avinashboruah/agent-platform/issues/54) → [#55](https://github.com/avinashboruah/agent-platform/issues/55) |
| Test the design with one agent and a test double | [#83](https://github.com/avinashboruah/agent-platform/issues/83) |

For the prototype, use [#28](https://github.com/avinashboruah/agent-platform/issues/28) and [#65](https://github.com/avinashboruah/agent-platform/issues/65) for the Life Management skill, [#84](https://github.com/avinashboruah/agent-platform/issues/84) for LiveKit communication and [#85](https://github.com/avinashboruah/agent-platform/issues/85) for the runtime comparison. Use synthetic data and review [#87](https://github.com/avinashboruah/agent-platform/issues/87) before handling real media.

After the prototype, revisit [#7](https://github.com/avinashboruah/agent-platform/issues/7) and [#24](https://github.com/avinashboruah/agent-platform/issues/24). Pick the first Life Agent scenario with [#63](https://github.com/avinashboruah/agent-platform/issues/63), [#64](https://github.com/avinashboruah/agent-platform/issues/64), [#72](https://github.com/avinashboruah/agent-platform/issues/72) and [#73](https://github.com/avinashboruah/agent-platform/issues/73).

## Issue register

Each section is a planning milestone. **P1** covers the first prototype, **P2** covers the next planning pass and **P3** covers later expansion. Adjust priorities as evidence changes. Related issues are context, not automatic blockers. List confirmed blockers separately in the dependency column.


### Foundation

| Issue | Priority | Dependencies | Related work |
| --- | --- | --- | --- |
| [#1 Define the project vision](https://github.com/avinashboruah/agent-platform/issues/1) | P1 | — | — |
| [#2 Define the purpose and problems to solve](https://github.com/avinashboruah/agent-platform/issues/2) | P1 | — | [#1](https://github.com/avinashboruah/agent-platform/issues/1) |
| [#3 Define core design principles](https://github.com/avinashboruah/agent-platform/issues/3) | P1 | — | [#1](https://github.com/avinashboruah/agent-platform/issues/1), [#2](https://github.com/avinashboruah/agent-platform/issues/2) |
| [#4 Define scope and non-goals](https://github.com/avinashboruah/agent-platform/issues/4) | P1 | — | [#2](https://github.com/avinashboruah/agent-platform/issues/2), [#3](https://github.com/avinashboruah/agent-platform/issues/3) |
| [#5 Define terminology and component responsibilities](https://github.com/avinashboruah/agent-platform/issues/5) | P1 | — | [#3](https://github.com/avinashboruah/agent-platform/issues/3), [#4](https://github.com/avinashboruah/agent-platform/issues/4) |
| [#6 Define the platform MVP and success criteria](https://github.com/avinashboruah/agent-platform/issues/6) | P1 | — | [#4](https://github.com/avinashboruah/agent-platform/issues/4), [#5](https://github.com/avinashboruah/agent-platform/issues/5) |
| [#7 Define the development roadmap](https://github.com/avinashboruah/agent-platform/issues/7) | P2 | — | [#6](https://github.com/avinashboruah/agent-platform/issues/6) |

### Architecture

| Issue | Priority | Dependencies | Related work |
| --- | --- | --- | --- |
| [#8 Design the system architecture](https://github.com/avinashboruah/agent-platform/issues/8) | P1 | — | [#5](https://github.com/avinashboruah/agent-platform/issues/5), [#6](https://github.com/avinashboruah/agent-platform/issues/6), [#84](https://github.com/avinashboruah/agent-platform/issues/84), [#28](https://github.com/avinashboruah/agent-platform/issues/28) |
| [#9 Define repository boundaries and independent package distribution](https://github.com/avinashboruah/agent-platform/issues/9) | P2 | — | [#8](https://github.com/avinashboruah/agent-platform/issues/8), [#28](https://github.com/avinashboruah/agent-platform/issues/28), [#65](https://github.com/avinashboruah/agent-platform/issues/65) |
| [#10 Define plugin architecture and lifecycle](https://github.com/avinashboruah/agent-platform/issues/10) | P2 | — | [#8](https://github.com/avinashboruah/agent-platform/issues/8), [#9](https://github.com/avinashboruah/agent-platform/issues/9), [#28](https://github.com/avinashboruah/agent-platform/issues/28) |
| [#11 Define standalone and integrated execution modes](https://github.com/avinashboruah/agent-platform/issues/11) | P1 | — | [#8](https://github.com/avinashboruah/agent-platform/issues/8), [#84](https://github.com/avinashboruah/agent-platform/issues/84), [#83](https://github.com/avinashboruah/agent-platform/issues/83) |
| [#12 Define agent communication contracts](https://github.com/avinashboruah/agent-platform/issues/12) | P1 | — | [#5](https://github.com/avinashboruah/agent-platform/issues/5), [#11](https://github.com/avinashboruah/agent-platform/issues/11) |
| [#13 Define dependency boundaries](https://github.com/avinashboruah/agent-platform/issues/13) | P2 | — | [#9](https://github.com/avinashboruah/agent-platform/issues/9), [#12](https://github.com/avinashboruah/agent-platform/issues/12) |
| [#14 Define configuration and dependency injection](https://github.com/avinashboruah/agent-platform/issues/14) | P2 | — | [#11](https://github.com/avinashboruah/agent-platform/issues/11), [#13](https://github.com/avinashboruah/agent-platform/issues/13) |
| [#15 Define plugin discovery and registration](https://github.com/avinashboruah/agent-platform/issues/15) | P2 | — | [#10](https://github.com/avinashboruah/agent-platform/issues/10), [#12](https://github.com/avinashboruah/agent-platform/issues/12) |
| [#16 Define versioning and compatibility strategy](https://github.com/avinashboruah/agent-platform/issues/16) | P2 | — | [#10](https://github.com/avinashboruah/agent-platform/issues/10), [#12](https://github.com/avinashboruah/agent-platform/issues/12) |
| [#84 Define the LiveKit communication boundary](https://github.com/avinashboruah/agent-platform/issues/84) | P1 | — | [#8](https://github.com/avinashboruah/agent-platform/issues/8), [#11](https://github.com/avinashboruah/agent-platform/issues/11), [#17](https://github.com/avinashboruah/agent-platform/issues/17), [#26](https://github.com/avinashboruah/agent-platform/issues/26), [#32](https://github.com/avinashboruah/agent-platform/issues/32), [#83](https://github.com/avinashboruah/agent-platform/issues/83) |
| [#86 Design inbound and outbound telephone calls through LiveKit](https://github.com/avinashboruah/agent-platform/issues/86) | P3 | — | [#33](https://github.com/avinashboruah/agent-platform/issues/33), [#54](https://github.com/avinashboruah/agent-platform/issues/54), [#55](https://github.com/avinashboruah/agent-platform/issues/55), [#69](https://github.com/avinashboruah/agent-platform/issues/69), [#84](https://github.com/avinashboruah/agent-platform/issues/84) |

### Research

| Issue | Priority | Dependencies | Related work |
| --- | --- | --- | --- |
| [#17 Evaluate whether Life Agent needs a separate harness](https://github.com/avinashboruah/agent-platform/issues/17) | P1 | — | [#8](https://github.com/avinashboruah/agent-platform/issues/8), [#12](https://github.com/avinashboruah/agent-platform/issues/12), [#85](https://github.com/avinashboruah/agent-platform/issues/85), [#83](https://github.com/avinashboruah/agent-platform/issues/83) |
| [#18 Evaluate LangGraph for orchestration](https://github.com/avinashboruah/agent-platform/issues/18) | P1 | — | [#11](https://github.com/avinashboruah/agent-platform/issues/11), [#12](https://github.com/avinashboruah/agent-platform/issues/12), [#85](https://github.com/avinashboruah/agent-platform/issues/85) |
| [#19 Evaluate LangChain responsibilities](https://github.com/avinashboruah/agent-platform/issues/19) | P1 | — | [#17](https://github.com/avinashboruah/agent-platform/issues/17), [#18](https://github.com/avinashboruah/agent-platform/issues/18), [#85](https://github.com/avinashboruah/agent-platform/issues/85) |
| [#20 Compare agent framework alternatives](https://github.com/avinashboruah/agent-platform/issues/20) | P2 | — | [#8](https://github.com/avinashboruah/agent-platform/issues/8), [#12](https://github.com/avinashboruah/agent-platform/issues/12), [#85](https://github.com/avinashboruah/agent-platform/issues/85) |
| [#21 Evaluate model providers and local inference](https://github.com/avinashboruah/agent-platform/issues/21) | P2 | — | [#6](https://github.com/avinashboruah/agent-platform/issues/6), [#12](https://github.com/avinashboruah/agent-platform/issues/12), [#84](https://github.com/avinashboruah/agent-platform/issues/84), [#87](https://github.com/avinashboruah/agent-platform/issues/87) |
| [#22 Evaluate MCP and A2A protocols](https://github.com/avinashboruah/agent-platform/issues/22) | P3 | — | [#12](https://github.com/avinashboruah/agent-platform/issues/12) |
| [#23 Evaluate persistence and storage options](https://github.com/avinashboruah/agent-platform/issues/23) | P2 | — | [#8](https://github.com/avinashboruah/agent-platform/issues/8), [#11](https://github.com/avinashboruah/agent-platform/issues/11) |
| [#24 Decide the technology stack and licensing requirements](https://github.com/avinashboruah/agent-platform/issues/24) | P2 | — | [#17](https://github.com/avinashboruah/agent-platform/issues/17), [#18](https://github.com/avinashboruah/agent-platform/issues/18), [#19](https://github.com/avinashboruah/agent-platform/issues/19), [#20](https://github.com/avinashboruah/agent-platform/issues/20), [#21](https://github.com/avinashboruah/agent-platform/issues/21), [#22](https://github.com/avinashboruah/agent-platform/issues/22), [#23](https://github.com/avinashboruah/agent-platform/issues/23) |
| [#85 Benchmark LiveKit Agents with and without an external harness](https://github.com/avinashboruah/agent-platform/issues/85) | P1 | — | [#17](https://github.com/avinashboruah/agent-platform/issues/17), [#18](https://github.com/avinashboruah/agent-platform/issues/18), [#19](https://github.com/avinashboruah/agent-platform/issues/19), [#20](https://github.com/avinashboruah/agent-platform/issues/20), [#21](https://github.com/avinashboruah/agent-platform/issues/21), [#83](https://github.com/avinashboruah/agent-platform/issues/83), [#84](https://github.com/avinashboruah/agent-platform/issues/84) |

### Runtime

| Issue | Priority | Dependencies | Related work |
| --- | --- | --- | --- |
| [#25 Define agent anatomy and responsibilities](https://github.com/avinashboruah/agent-platform/issues/25) | P2 | — | [#8](https://github.com/avinashboruah/agent-platform/issues/8), [#12](https://github.com/avinashboruah/agent-platform/issues/12), [#28](https://github.com/avinashboruah/agent-platform/issues/28), [#88](https://github.com/avinashboruah/agent-platform/issues/88) |
| [#26 Define the reasoning and execution loop](https://github.com/avinashboruah/agent-platform/issues/26) | P2 | — | [#25](https://github.com/avinashboruah/agent-platform/issues/25), [#84](https://github.com/avinashboruah/agent-platform/issues/84), [#85](https://github.com/avinashboruah/agent-platform/issues/85) |
| [#27 Define context management and compaction](https://github.com/avinashboruah/agent-platform/issues/27) | P2 | — | [#25](https://github.com/avinashboruah/agent-platform/issues/25), [#26](https://github.com/avinashboruah/agent-platform/issues/26), [#87](https://github.com/avinashboruah/agent-platform/issues/87) |
| [#28 Define portable skill packaging and execution](https://github.com/avinashboruah/agent-platform/issues/28) | P2 | — | [#25](https://github.com/avinashboruah/agent-platform/issues/25), [#9](https://github.com/avinashboruah/agent-platform/issues/9), [#65](https://github.com/avinashboruah/agent-platform/issues/65), [#83](https://github.com/avinashboruah/agent-platform/issues/83) |
| [#29 Define the tool interface and registry](https://github.com/avinashboruah/agent-platform/issues/29) | P2 | — | [#12](https://github.com/avinashboruah/agent-platform/issues/12), [#26](https://github.com/avinashboruah/agent-platform/issues/26) |
| [#30 Design MCP integration](https://github.com/avinashboruah/agent-platform/issues/30) | P2 | — | [#22](https://github.com/avinashboruah/agent-platform/issues/22), [#29](https://github.com/avinashboruah/agent-platform/issues/29) |
| [#31 Define planning and task decomposition](https://github.com/avinashboruah/agent-platform/issues/31) | P2 | — | [#26](https://github.com/avinashboruah/agent-platform/issues/26) |
| [#32 Define streaming, interruption and cancellation](https://github.com/avinashboruah/agent-platform/issues/32) | P2 | — | [#12](https://github.com/avinashboruah/agent-platform/issues/12), [#26](https://github.com/avinashboruah/agent-platform/issues/26), [#84](https://github.com/avinashboruah/agent-platform/issues/84), [#85](https://github.com/avinashboruah/agent-platform/issues/85) |
| [#33 Define background and proactive execution](https://github.com/avinashboruah/agent-platform/issues/33) | P2 | — | [#23](https://github.com/avinashboruah/agent-platform/issues/23), [#26](https://github.com/avinashboruah/agent-platform/issues/26), [#69](https://github.com/avinashboruah/agent-platform/issues/69), [#86](https://github.com/avinashboruah/agent-platform/issues/86) |
| [#34 Define recovery, retries and checkpoints](https://github.com/avinashboruah/agent-platform/issues/34) | P2 | — | [#26](https://github.com/avinashboruah/agent-platform/issues/26), [#29](https://github.com/avinashboruah/agent-platform/issues/29), [#33](https://github.com/avinashboruah/agent-platform/issues/33) |
| [#35 Define model routing and fallback](https://github.com/avinashboruah/agent-platform/issues/35) | P3 | — | [#21](https://github.com/avinashboruah/agent-platform/issues/21), [#26](https://github.com/avinashboruah/agent-platform/issues/26), [#84](https://github.com/avinashboruah/agent-platform/issues/84), [#87](https://github.com/avinashboruah/agent-platform/issues/87) |
| [#88 Define agent identities and curated adaptive personalities](https://github.com/avinashboruah/agent-platform/issues/88) | P2 | — | [#25](https://github.com/avinashboruah/agent-platform/issues/25), [#37](https://github.com/avinashboruah/agent-platform/issues/37), [#54](https://github.com/avinashboruah/agent-platform/issues/54), [#55](https://github.com/avinashboruah/agent-platform/issues/55), [#63](https://github.com/avinashboruah/agent-platform/issues/63) |

### Memory

| Issue | Priority | Dependencies | Related work |
| --- | --- | --- | --- |
| [#36 Design memory architecture](https://github.com/avinashboruah/agent-platform/issues/36) | P1 | — | [#8](https://github.com/avinashboruah/agent-platform/issues/8), [#11](https://github.com/avinashboruah/agent-platform/issues/11), [#12](https://github.com/avinashboruah/agent-platform/issues/12) |
| [#37 Define shared, private and working memory](https://github.com/avinashboruah/agent-platform/issues/37) | P2 | — | [#36](https://github.com/avinashboruah/agent-platform/issues/36) |
| [#38 Define a replaceable memory provider interface](https://github.com/avinashboruah/agent-platform/issues/38) | P2 | — | [#36](https://github.com/avinashboruah/agent-platform/issues/36), [#37](https://github.com/avinashboruah/agent-platform/issues/37) |
| [#39 Define memory ownership and access control](https://github.com/avinashboruah/agent-platform/issues/39) | P2 | — | [#37](https://github.com/avinashboruah/agent-platform/issues/37), [#38](https://github.com/avinashboruah/agent-platform/issues/38) |
| [#40 Define memory conflict resolution and deduplication](https://github.com/avinashboruah/agent-platform/issues/40) | P2 | — | [#38](https://github.com/avinashboruah/agent-platform/issues/38), [#39](https://github.com/avinashboruah/agent-platform/issues/39) |
| [#41 Define memory retrieval and relevance](https://github.com/avinashboruah/agent-platform/issues/41) | P3 | — | [#27](https://github.com/avinashboruah/agent-platform/issues/27), [#37](https://github.com/avinashboruah/agent-platform/issues/37), [#39](https://github.com/avinashboruah/agent-platform/issues/39) |
| [#42 Define memory retention, forgetting and deletion](https://github.com/avinashboruah/agent-platform/issues/42) | P2 | — | [#37](https://github.com/avinashboruah/agent-platform/issues/37), [#39](https://github.com/avinashboruah/agent-platform/issues/39) |
| [#43 Plan standalone-to-shared memory migration](https://github.com/avinashboruah/agent-platform/issues/43) | P3 | — | [#38](https://github.com/avinashboruah/agent-platform/issues/38), [#40](https://github.com/avinashboruah/agent-platform/issues/40), [#42](https://github.com/avinashboruah/agent-platform/issues/42) |
| [#44 Separate operational data from AI memory](https://github.com/avinashboruah/agent-platform/issues/44) | P2 | — | [#36](https://github.com/avinashboruah/agent-platform/issues/36), [#39](https://github.com/avinashboruah/agent-platform/issues/39) |

### Orchestration

| Issue | Priority | Dependencies | Related work |
| --- | --- | --- | --- |
| [#45 Define multi-agent orchestration strategy](https://github.com/avinashboruah/agent-platform/issues/45) | P1 | — | [#8](https://github.com/avinashboruah/agent-platform/issues/8), [#11](https://github.com/avinashboruah/agent-platform/issues/11), [#12](https://github.com/avinashboruah/agent-platform/issues/12), [#84](https://github.com/avinashboruah/agent-platform/issues/84), [#85](https://github.com/avinashboruah/agent-platform/issues/85) |
| [#46 Define capability-based routing](https://github.com/avinashboruah/agent-platform/issues/46) | P2 | — | [#15](https://github.com/avinashboruah/agent-platform/issues/15), [#45](https://github.com/avinashboruah/agent-platform/issues/45) |
| [#47 Define agent delegation and handoff](https://github.com/avinashboruah/agent-platform/issues/47) | P3 | — | [#12](https://github.com/avinashboruah/agent-platform/issues/12), [#45](https://github.com/avinashboruah/agent-platform/issues/45) |
| [#48 Define parallel execution and concurrency](https://github.com/avinashboruah/agent-platform/issues/48) | P3 | — | [#45](https://github.com/avinashboruah/agent-platform/issues/45), [#47](https://github.com/avinashboruah/agent-platform/issues/47) |
| [#49 Define inter-agent context sharing](https://github.com/avinashboruah/agent-platform/issues/49) | P3 | — | [#39](https://github.com/avinashboruah/agent-platform/issues/39), [#47](https://github.com/avinashboruah/agent-platform/issues/47) |
| [#50 Define the event system and communication](https://github.com/avinashboruah/agent-platform/issues/50) | P3 | — | [#12](https://github.com/avinashboruah/agent-platform/issues/12), [#32](https://github.com/avinashboruah/agent-platform/issues/32), [#45](https://github.com/avinashboruah/agent-platform/issues/45) |
| [#51 Prevent duplicate actions and execution conflicts](https://github.com/avinashboruah/agent-platform/issues/51) | P2 | — | [#34](https://github.com/avinashboruah/agent-platform/issues/34), [#44](https://github.com/avinashboruah/agent-platform/issues/44), [#48](https://github.com/avinashboruah/agent-platform/issues/48) |
| [#52 Define agent failure isolation](https://github.com/avinashboruah/agent-platform/issues/52) | P3 | — | [#10](https://github.com/avinashboruah/agent-platform/issues/10), [#34](https://github.com/avinashboruah/agent-platform/issues/34), [#45](https://github.com/avinashboruah/agent-platform/issues/45) |

### Security

| Issue | Priority | Dependencies | Related work |
| --- | --- | --- | --- |
| [#53 Define trust boundaries and the threat model](https://github.com/avinashboruah/agent-platform/issues/53) | P1 | — | [#8](https://github.com/avinashboruah/agent-platform/issues/8), [#12](https://github.com/avinashboruah/agent-platform/issues/12) |
| [#54 Define human approval and autonomy levels](https://github.com/avinashboruah/agent-platform/issues/54) | P1 | — | [#53](https://github.com/avinashboruah/agent-platform/issues/53), [#86](https://github.com/avinashboruah/agent-platform/issues/86), [#87](https://github.com/avinashboruah/agent-platform/issues/87) |
| [#55 Define permissions and capability enforcement](https://github.com/avinashboruah/agent-platform/issues/55) | P1 | — | [#12](https://github.com/avinashboruah/agent-platform/issues/12), [#53](https://github.com/avinashboruah/agent-platform/issues/53), [#54](https://github.com/avinashboruah/agent-platform/issues/54) |
| [#56 Define credentials and secrets management](https://github.com/avinashboruah/agent-platform/issues/56) | P2 | — | [#53](https://github.com/avinashboruah/agent-platform/issues/53), [#55](https://github.com/avinashboruah/agent-platform/issues/55) |
| [#57 Define defenses against prompt injection](https://github.com/avinashboruah/agent-platform/issues/57) | P2 | — | [#53](https://github.com/avinashboruah/agent-platform/issues/53), [#55](https://github.com/avinashboruah/agent-platform/issues/55) |
| [#58 Define sandboxing and execution isolation](https://github.com/avinashboruah/agent-platform/issues/58) | P3 | — | [#52](https://github.com/avinashboruah/agent-platform/issues/52), [#53](https://github.com/avinashboruah/agent-platform/issues/53), [#55](https://github.com/avinashboruah/agent-platform/issues/55) |
| [#59 Design browser and virtual computer integration](https://github.com/avinashboruah/agent-platform/issues/59) | P3 | — | [#54](https://github.com/avinashboruah/agent-platform/issues/54), [#57](https://github.com/avinashboruah/agent-platform/issues/57), [#58](https://github.com/avinashboruah/agent-platform/issues/58) |
| [#60 Define audit logs, rollback and emergency stop](https://github.com/avinashboruah/agent-platform/issues/60) | P2 | — | [#32](https://github.com/avinashboruah/agent-platform/issues/32), [#34](https://github.com/avinashboruah/agent-platform/issues/34), [#54](https://github.com/avinashboruah/agent-platform/issues/54) |
| [#61 Define privacy and data handling](https://github.com/avinashboruah/agent-platform/issues/61) | P2 | — | [#42](https://github.com/avinashboruah/agent-platform/issues/42), [#53](https://github.com/avinashboruah/agent-platform/issues/53), [#56](https://github.com/avinashboruah/agent-platform/issues/56), [#87](https://github.com/avinashboruah/agent-platform/issues/87) |
| [#62 Define token, cost and execution budgets](https://github.com/avinashboruah/agent-platform/issues/62) | P2 | — | [#26](https://github.com/avinashboruah/agent-platform/issues/26), [#35](https://github.com/avinashboruah/agent-platform/issues/35), [#47](https://github.com/avinashboruah/agent-platform/issues/47) |
| [#87 Define consent and privacy for LiveKit audio, video and screen sharing](https://github.com/avinashboruah/agent-platform/issues/87) | P2 | — | [#39](https://github.com/avinashboruah/agent-platform/issues/39), [#42](https://github.com/avinashboruah/agent-platform/issues/42), [#53](https://github.com/avinashboruah/agent-platform/issues/53), [#55](https://github.com/avinashboruah/agent-platform/issues/55), [#61](https://github.com/avinashboruah/agent-platform/issues/61), [#84](https://github.com/avinashboruah/agent-platform/issues/84), [#86](https://github.com/avinashboruah/agent-platform/issues/86) |

### Life Agent

| Issue | Priority | Dependencies | Related work |
| --- | --- | --- | --- |
| [#63 Define Life Agent vision and responsibilities](https://github.com/avinashboruah/agent-platform/issues/63) | P2 | — | [#1](https://github.com/avinashboruah/agent-platform/issues/1), [#4](https://github.com/avinashboruah/agent-platform/issues/4), [#25](https://github.com/avinashboruah/agent-platform/issues/25), [#88](https://github.com/avinashboruah/agent-platform/issues/88) |
| [#64 Define the Life Agent MVP](https://github.com/avinashboruah/agent-platform/issues/64) | P2 | — | [#6](https://github.com/avinashboruah/agent-platform/issues/6), [#63](https://github.com/avinashboruah/agent-platform/issues/63), [#28](https://github.com/avinashboruah/agent-platform/issues/28), [#83](https://github.com/avinashboruah/agent-platform/issues/83) |
| [#65 Define the Life Agent skills catalogue](https://github.com/avinashboruah/agent-platform/issues/65) | P2 | — | [#28](https://github.com/avinashboruah/agent-platform/issues/28), [#64](https://github.com/avinashboruah/agent-platform/issues/64), [#9](https://github.com/avinashboruah/agent-platform/issues/9), [#63](https://github.com/avinashboruah/agent-platform/issues/63) |
| [#66 Define task and project management](https://github.com/avinashboruah/agent-platform/issues/66) | P2 | — | [#31](https://github.com/avinashboruah/agent-platform/issues/31), [#44](https://github.com/avinashboruah/agent-platform/issues/44), [#64](https://github.com/avinashboruah/agent-platform/issues/64), [#65](https://github.com/avinashboruah/agent-platform/issues/65) |
| [#67 Design calendar and scheduling behavior](https://github.com/avinashboruah/agent-platform/issues/67) | P2 | — | [#64](https://github.com/avinashboruah/agent-platform/issues/64), [#66](https://github.com/avinashboruah/agent-platform/issues/66), [#65](https://github.com/avinashboruah/agent-platform/issues/65) |
| [#68 Define routines, habits and goals](https://github.com/avinashboruah/agent-platform/issues/68) | P2 | — | [#64](https://github.com/avinashboruah/agent-platform/issues/64), [#66](https://github.com/avinashboruah/agent-platform/issues/66), [#65](https://github.com/avinashboruah/agent-platform/issues/65) |
| [#69 Define proactive behavior and notifications](https://github.com/avinashboruah/agent-platform/issues/69) | P2 | — | [#33](https://github.com/avinashboruah/agent-platform/issues/33), [#67](https://github.com/avinashboruah/agent-platform/issues/67), [#68](https://github.com/avinashboruah/agent-platform/issues/68), [#65](https://github.com/avinashboruah/agent-platform/issues/65), [#86](https://github.com/avinashboruah/agent-platform/issues/86) |
| [#70 Define Life Agent personal memory requirements](https://github.com/avinashboruah/agent-platform/issues/70) | P2 | — | [#37](https://github.com/avinashboruah/agent-platform/issues/37), [#40](https://github.com/avinashboruah/agent-platform/issues/40), [#44](https://github.com/avinashboruah/agent-platform/issues/44), [#64](https://github.com/avinashboruah/agent-platform/issues/64), [#27](https://github.com/avinashboruah/agent-platform/issues/27), [#88](https://github.com/avinashboruah/agent-platform/issues/88) |
| [#71 Define Life Agent external integrations](https://github.com/avinashboruah/agent-platform/issues/71) | P2 | — | [#30](https://github.com/avinashboruah/agent-platform/issues/30), [#55](https://github.com/avinashboruah/agent-platform/issues/55), [#67](https://github.com/avinashboruah/agent-platform/issues/67), [#65](https://github.com/avinashboruah/agent-platform/issues/65), [#84](https://github.com/avinashboruah/agent-platform/issues/84) |
| [#72 Write real-world Life Agent scenarios](https://github.com/avinashboruah/agent-platform/issues/72) | P2 | — | [#64](https://github.com/avinashboruah/agent-platform/issues/64), [#67](https://github.com/avinashboruah/agent-platform/issues/67), [#69](https://github.com/avinashboruah/agent-platform/issues/69), [#83](https://github.com/avinashboruah/agent-platform/issues/83) |
| [#73 Define Life Agent acceptance criteria](https://github.com/avinashboruah/agent-platform/issues/73) | P2 | — | [#11](https://github.com/avinashboruah/agent-platform/issues/11), [#64](https://github.com/avinashboruah/agent-platform/issues/64), [#72](https://github.com/avinashboruah/agent-platform/issues/72), [#83](https://github.com/avinashboruah/agent-platform/issues/83) |

### Engineering

| Issue | Priority | Dependencies | Related work |
| --- | --- | --- | --- |
| [#74 Define engineering and coding standards](https://github.com/avinashboruah/agent-platform/issues/74) | P2 | — | [#9](https://github.com/avinashboruah/agent-platform/issues/9), [#13](https://github.com/avinashboruah/agent-platform/issues/13) |
| [#75 Document development setup](https://github.com/avinashboruah/agent-platform/issues/75) | P2 | — | [#9](https://github.com/avinashboruah/agent-platform/issues/9), [#24](https://github.com/avinashboruah/agent-platform/issues/24) |
| [#76 Define the testing strategy](https://github.com/avinashboruah/agent-platform/issues/76) | P2 | — | [#12](https://github.com/avinashboruah/agent-platform/issues/12), [#73](https://github.com/avinashboruah/agent-platform/issues/73) |
| [#77 Define agent behavior evaluations](https://github.com/avinashboruah/agent-platform/issues/77) | P2 | — | [#73](https://github.com/avinashboruah/agent-platform/issues/73), [#76](https://github.com/avinashboruah/agent-platform/issues/76) |
| [#78 Define logging, tracing and observability](https://github.com/avinashboruah/agent-platform/issues/78) | P2 | — | [#50](https://github.com/avinashboruah/agent-platform/issues/50), [#60](https://github.com/avinashboruah/agent-platform/issues/60), [#61](https://github.com/avinashboruah/agent-platform/issues/61) |
| [#79 Define architecture decision records](https://github.com/avinashboruah/agent-platform/issues/79) | P2 | — | [#3](https://github.com/avinashboruah/agent-platform/issues/3), [#8](https://github.com/avinashboruah/agent-platform/issues/8) |
| [#80 Define contribution and Git workflow](https://github.com/avinashboruah/agent-platform/issues/80) | P2 | — | [#74](https://github.com/avinashboruah/agent-platform/issues/74), [#76](https://github.com/avinashboruah/agent-platform/issues/76) |
| [#81 Define CI and release strategy](https://github.com/avinashboruah/agent-platform/issues/81) | P3 | — | [#16](https://github.com/avinashboruah/agent-platform/issues/16), [#76](https://github.com/avinashboruah/agent-platform/issues/76), [#80](https://github.com/avinashboruah/agent-platform/issues/80) |
| [#82 Define deployment and distribution strategy](https://github.com/avinashboruah/agent-platform/issues/82) | P3 | — | [#11](https://github.com/avinashboruah/agent-platform/issues/11), [#43](https://github.com/avinashboruah/agent-platform/issues/43), [#81](https://github.com/avinashboruah/agent-platform/issues/81) |

### Prototype

| Issue | Priority | Dependencies | Related work |
| --- | --- | --- | --- |
| [#83 Validate portable skills, LiveKit and standalone agent execution](https://github.com/avinashboruah/agent-platform/issues/83) | P1 | First 17 steps | [#11](https://github.com/avinashboruah/agent-platform/issues/11), [#12](https://github.com/avinashboruah/agent-platform/issues/12), [#17](https://github.com/avinashboruah/agent-platform/issues/17), [#18](https://github.com/avinashboruah/agent-platform/issues/18), [#19](https://github.com/avinashboruah/agent-platform/issues/19), [#36](https://github.com/avinashboruah/agent-platform/issues/36), [#45](https://github.com/avinashboruah/agent-platform/issues/45), [#55](https://github.com/avinashboruah/agent-platform/issues/55), [#28](https://github.com/avinashboruah/agent-platform/issues/28), [#84](https://github.com/avinashboruah/agent-platform/issues/84), [#85](https://github.com/avinashboruah/agent-platform/issues/85) |
