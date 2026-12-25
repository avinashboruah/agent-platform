# Agent Platform

Design for multiple agents. Start with one useful Life Agent that can run independently or plug into a host.

**Phase 1D.** The [standalone CLI](docs/08-engineering/development.md#run-a-local-task) runs a LangGraph workflow, stores local tasks and resumes an approved action after restart. The [implementation plan](docs/08-engineering/implementation-plan.md) moves next to Life Management skill integration. Build for personal use first, then grow into a product anyone can use. The runtime, memory and infrastructure choices are recorded in the [decision log](docs/decisions/README.md). There is no production release yet.

## Start here

1. [Read the board](docs/board.md) for priorities, related issues and the first prototype sequence.
2. [Read the accepted vision](docs/01-foundation/vision.md). Compare a day with and without the host.
3. [Read the Life Agent proposal](agents/life-agent/README.md) for example workflows and constraints.

## First proposed demo

Plan tomorrow around fixed meetings. Move a flexible task when plans change. Restart and deliver one reminder. Repeat through a host with a second test agent unavailable. The user's commitments should survive both runs.

## Working together

[Documentation index](docs/README.md) · [Contribution guide](CONTRIBUTING.md) · [Decision records](docs/decisions/README.md) · [Agent instructions](AGENTS.md)

Use synthetic data in public examples. Keep personal schedules, credentials and private conversations out of issues and commits.
