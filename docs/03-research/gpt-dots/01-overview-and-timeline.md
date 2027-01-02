# 01 — Overview, Timeline, Plans & Pricing

Back to [index](README.md).

## What are GPT Dots?

**Documented:** **Dots** (commonly called "GPT Dots" or "ChatGPT Dots") are always-on, proactive personal AI assistants inside ChatGPT. Instead of starting from scratch in every chat tab, you create a named dot (with its own handle like `@name-dot`) that stays with you over time, tracks ongoing work, researches updates in the background, and reaches out when something matters or needs your approval.

Simple analogy:
- **Normal chatbot:** A helpful stranger you call whenever you have a question. When you hang up, they stop working.
- **Dot:** A junior assistant with their own desk, computer, notebook, and inbox. They keep reading and organizing while your laptop is closed, and tap you on the shoulder when something needs a decision.

## Rollout timeline (2026)

| Date | Milestone | Evidence |
| --- | --- | --- |
| **Sep 29, 2026** | OpenAI introduced **Dots** at DevDay, initially rolling out to higher-tier plans (Pro, Business, Enterprise) with US-first / limited region access | Reported across multiple press/review summaries (`skillmammoth.com`, `business-standard.com`, `cnet.com`) |
| **Dec 2–3, 2026** | Expanded availability to **ChatGPT Plus** (daily limits), **Pro** in the **EEA, UK, and Switzerland**, and 1 personal dot per seat for **Business Standard** | Documented / Reported (`help.openai.com`, `dots101.com`, `rzlt.io`) |
| **Dec 17, 2026** | **Apple Watch** companion support released (messages, dictation, in-app voice calls on Plus, Pro, and Business) | Documented (`help.openai.com` release notes) |
| **Dec 22, 2026** | **Meeting follow-along & transcription** (macOS, Business/Enterprise) and **1Password integration** (ChatGPT Work & Business) launched | Documented (`help.openai.com` release notes) |
| **Jan 13–14, 2027** | Enterprise, Edu, and Healthcare zero-dot-fee trial runs through **Jan 13, 2027**; paid billing for enabled enterprise dots begins **Jan 14, 2027** | Documented / Reported (`help.openai.com`, `dots101.com`, `hellogrowth.ai`) |

*(Note: exact country-by-country launch dates may change; check OpenAI's official Help Center for current availability.)*

## Getting started & setup flow

**Documented:**
1. Open `chatgpt.com/dots`, the ChatGPT desktop app (Mac/Windows), or the iOS/Android app (must be **18+** on an eligible plan and region).
2. Name your dot, pick a handle (e.g., `@name-dot`), and customize its appearance.
3. Connect apps/plugins (email, calendar, Google Drive, Slack, etc.) — dots reuse existing ChatGPT plugin connections.
4. Set **Custom Rules** describing what the dot may do alone, what requires asking first, and what it must never do.
5. Hand it ongoing work or let **proactive research** quietly scan permitted read-only sources.

## Plans and pricing context

| Plan | Dots included? | Reported price range (late 2026) | Key notes |
| --- | --- | --- | --- |
| **Free / Go** | **No** | Free / ~$8/mo | Dots are excluded from Free and entry-level tiers (**Documented / Reported**) |
| **ChatGPT Plus** | **Yes** | ~$20/mo | Expanded globally (incl. EEA, UK, Switzerland) with standard Plus usage limits (**Documented / Reported**) |
| **ChatGPT Pro** | **Yes** | ~$100–$500/mo tiers (Pro 100 / 200 / 500) | Higher background task and Codex allowances (**Documented / Reported**) |
| **Business (Standard & Premium)** | **Yes** | Per paid seat | Includes 1 personal dot per paid seat with business admin controls (**Documented**) |
| **Enterprise & Edu** | **Yes** (enabled by default in eligible workspaces) | Custom org agreement | Admin opt-out, RBAC, Compliance API logs; zero-dot-fee promo until mid-Jan 2027 (**Documented / Reported**) |
| **Healthcare** | **Yes** (eligible workspaces) | Custom org agreement | Listed among eligible workspace plans (**Documented**) |

*(No exact per-task overage fee table was verified from primary OpenAI billing docs during this research — exact post-promo Enterprise rates are **unknown**.)*

## Key takeaways for Agent Platform

- Users responded strongly to **one named, ongoing assistant** instead of juggling many empty chat tabs — matching our decision in [ADR-011](../../decisions/ADR-011-continuous-chat-and-proactive-assistance.md) to move to one ongoing chat.
- Dots are built on top of huge paid subscriptions ($20–$500/mo) and dedicated cloud VMs. Our goal is the **calm, continuous experience** without that heavy cloud cost.
