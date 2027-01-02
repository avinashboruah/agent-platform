# 02 — Architecture & Runtime

Back to [index](README.md).

## Big picture

A dot is **not** just a single LLM prompt. It is a small cloud workspace wrapped around a frontier model, a scheduler, a browser/VM, a memory/notes store, and a safety gate.

```mermaid
flowchart LR
    U["User (Web, Desktop, Mobile, Watch, Slack, Teams, Email, SMS/RCS)"] --> G["Dot Gateway & Auth"]
    G --> M["Core Model (GPT-6 family)"]
    M --> S["Persistent State & Notes"]
    M --> AR["Auto-Review & Custom Rules"]
    AR --> VM["Dedicated Cloud Computer & Browser"]
    AR --> P["Connected Apps / Plugins (4,000+)"]
    AR --> C["Codex Cloud (coding tasks)"]
    AR --> PC["Optional Local PC (desktop app open)"]
    VM --> A["Activity View & Audit Log"]
    P --> A
    C --> A
    A --> U
```

## Core building blocks

### 1. Reasoning models (GPT-6 family)
- **Reported:** Dots launched powered by **GPT-6 Astra** (with later mentions of **GPT-6.1 Terra** and lower-cost **GPT-6.1 Sol** for heavier workloads).
- **Reported:** Large context capacity (reported over 1M tokens) aimed at long-running tasks, structured tool calling, and multi-step planning.
- **Unknown:** Exact internal model routing (which subtasks use cheaper vs stronger models), exact temperature/system prompts, and token budgets per turn.

### 2. Dedicated cloud computer and browser
- **Documented:** Every dot has its own hosted cloud computer environment separate from your laptop or phone. It keeps working even when your personal device is switched off.
- **Reported:** Typically runs a sandboxed Linux desktop and Chrome browser.
- **Documented:** You can open the dot's computer from its profile under **Computers**, watch what it's doing, click **Take over** to use the mouse/keyboard yourself (for example, to sign into a site safely), and click **Return control** when done.

### 3. Optional local computer link
- **Documented:** If you want a dot to touch files or desktop apps on your real machine, you must explicitly connect that computer, keep it powered on, and keep the ChatGPT desktop app open.
- **Documented:** Zero Data Retention (ZDR) is generally **not** available for certain local-computer execution tasks.

### 4. Coding delegation (Codex Cloud)
- **Documented / Reported:** For software engineering tasks, a dot can delegate work (reading repos, writing code, running tests) to **Codex Cloud** in the background and report back when finished or blocked.

### 5. Ecosystem / plugin layer
- **Documented:** Dots share your existing ChatGPT / ChatGPT Work / Codex app and plugin connections rather than asking you to re-authenticate every tool separately.
- **Reported:** Marketing/press pages mention **4,000+ apps/plugins**.
- **Unknown:** How OpenAI compresses, indexes, or lazily loads thousands of plugin tool schemas into the model prompt (a problem we also noticed in our own audit!).

### 6. Agent execution loop & state separation
- **Inferred / Reported:** Rather than storing everything inside one fragile chat scrollback, Dots separate:
  1. **Long-running state & private notes** (goals, preferences, decisions, ongoing assignments)
  2. **The execution loop** (plan → act → observe → retry or pause for approval)
  3. **The UI conversation** (chat messages, Activity cards, and takeover prompts)
- **Unknown:** Exact queue technology, retry/backoff policies, container lifetime/hibernation timing, and crash-recovery guarantees.

## What this means for Agent Platform

- We do **not** need a dedicated Linux VM + Chrome browser per user for Life Agent's core job (planning, tasks, reminders, calendar, memory, reading Google Workspace). Running a cloud VM per user is why Dots cost $20–$500/mo.
- What **is** worth copying conceptually:
  - Separating **operational records** (tasks, reminders, receipts) from **chat history** — we already do this ([ADR-009](../../decisions/ADR-009-conversation-persistence-and-retention.md)).
  - Having one clean **Activity / Needs Attention** view showing what happened and what is waiting for approval.
  - Keeping **connected app auth** separate from **agent permission to use a tool** — we already do this ([ADR-014](../../decisions/ADR-014-agent-mcp-tool-access.md)).
