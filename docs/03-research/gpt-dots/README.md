# GPT Dots Research

Research date: **2027-01-02**  
Purpose: Understand **OpenAI's Dots** ("GPT Dots" / "ChatGPT Dots") in plain, detailed language so we can make informed decisions for Agent Platform's single ongoing chat, memory, tool boundaries, and future proactive assistance ([ADR-011](../../decisions/ADR-011-continuous-chat-and-proactive-assistance.md)).

## One-minute summary

A normal AI chatbot waits for you to ask a question, replies, and stops.

**OpenAI Dots** are always-on personal AI assistants built into ChatGPT. Each dot gets its own cloud computer and browser, remembers ongoing work across days, reads connected tools (like Gmail, Calendar, Slack, and Drive) through read-only **proactive research**, can run code via Codex Cloud, and talks to you across web, desktop, mobile, voice calls, Apple Watch, email (`@dotmail`), Slack, Teams, and iMessage/RCS (regional beta).

To keep autonomous work safe, OpenAI pairs dots with **Custom Rules**, an **Auto-review** safety checker, an **Activity View**, and a **Take over** button so you can pause or step in at any time.

> **Important honesty note:** OpenAI's backend, system prompts, scheduler timings, and Auto-review prompts are **closed source**. Every claim in these notes separates what is officially **documented**, what is **reported** by press/reviews, what is **inferred**, and what remains **unknown**.

## Reading order

| File | What it covers |
| --- | --- |
| [01-overview-and-timeline.md](01-overview-and-timeline.md) | What GPT Dots are, launch timeline (Sep–Dec 2026), eligible plans, and pricing context |
| [02-architecture-and-runtime.md](02-architecture-and-runtime.md) | Models (GPT-6 family), cloud computer/browser, optional local PC link, Codex Cloud, and execution loop |
| [03-memory-notes-and-continuity.md](03-memory-notes-and-continuity.md) | Memory, background notes, credentials excluded, deletion rules, and memory criticisms |
| [04-proactivity-and-channels.md](04-proactivity-and-channels.md) | Read-only proactive research, Activity View, `@dotmail`, voice calls, Watch, Slack/Teams, iMessage/RCS |
| [05-safety-rules-and-approvals.md](05-safety-rules-and-approvals.md) | Custom Rules, Auto-review, Take over, admin/enterprise controls, prompt injection, and shadow egress |
| [06-limits-reviews-and-unknowns.md](06-limits-reviews-and-unknowns.md) | Quotas, regional/age gates, early reviews/criticisms, and what we could not verify |
| [07-opendots-and-agent-platform-comparison.md](07-opendots-and-agent-platform-comparison.md) | Side-by-side comparison: GPT Dots vs OpenDots repos vs our Agent Platform (what to borrow & skip) |
| [08-sources.md](08-sources.md) | Sources, links, and verification notes |

## Evidence labels used in every file

- **Documented** — Directly described in OpenAI / ChatGPT official help docs or product pages (or open-source repo docs).
- **Reported** — Covered by news outlets, reviewers, security write-ups, or secondary summaries; not confirmed directly in primary OpenAI docs retrieved here.
- **Inferred** — Reasonable engineering conclusion from documented behavior (clearly marked as inference).
- **Unknown** — Not publicly disclosed or not verifiable from accessible sources.
