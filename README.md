# Agent Platform

Design for multiple agents. Start with one useful Life Agent that can run independently or plug into a host.

**Phase 1B.** The [standalone CLI](docs/08-engineering/development.md#preview-a-request) validates requests and previews task creation. Task storage and agent execution are planned. Build for personal use first, then grow into a product anyone can use. We selected [LangGraph and native speech-to-speech](docs/decisions/ADR-001-runtime-and-speech.md). We selected [Mem0 for approved long-term context](docs/decisions/ADR-002-mem0.md). Licensing and model provider choices remain open. There is no production release yet.

## Start here

1. [Read the board](docs/board.md) for priorities, related issues and the first prototype sequence.
2. [Read the accepted vision](docs/01-foundation/vision.md). Compare a day with and without the host.
3. [Read the Life Agent proposal](agents/life-agent/README.md) for example workflows and constraints.

## First proposed demo

Plan tomorrow around fixed meetings. Move a flexible task when plans change. Restart and deliver one reminder. Repeat through a host with a second test agent unavailable. The user's commitments should survive both runs.

## Working together

[Documentation index](docs/README.md) · [Contribution guide](CONTRIBUTING.md) · [Decision records](docs/decisions/README.md) · [Agent instructions](AGENTS.md)

Use synthetic data in public examples. Keep personal schedules, credentials and private conversations out of issues and commits.
