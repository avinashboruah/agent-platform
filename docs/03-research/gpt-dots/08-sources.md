# 08 — Sources & Verification Notes

Back to [index](README.md).

All web research was conducted on **2027-01-02** using web search summaries. Search-engine redirect URLs are resolved where known; primary domain names are listed clearly so you can open the exact current page directly.

## Official OpenAI & ChatGPT pages / Help Center

- **ChatGPT Dots product & overview pages:** `chatgpt.com/dots`, `openai.com`
- **OpenAI Help Center articles referenced in search results** (`help.openai.com`):
  - *"Getting started with your dot"* — setup, connected apps, plan eligibility (Plus, Pro, Business, Enterprise, Edu, Healthcare; 18+).
  - *"Safety and security in dots"* — pause, resume, revoke access, delete dot, Compliance API / audit logs.
  - *"Dots privacy, security, and safety FAQs"* — permissions, credentials/screenshots excluded from context, external file retention after dot deletion, auto-review, prompt-injection training.
  - *"Managing dots in ChatGPT workspaces"* — admin controls, RBAC, local computer access, messaging settings.
  - **OpenAI Memory & Data Controls:** `Settings > Personalization > Memory`, `Settings > Data controls`, Privacy Center (model training opt-out, 30-day temporary chat).

*(Note: Individual `help.openai.com` article paths were summarized via web search rather than scraped full HTML, so always double-check exact wording on `help.openai.com` before citing policies legally or contractually.)*

## Open-source "OpenDots" repositories

- **CopilotKit/OpenDots:** https://github.com/CopilotKit/OpenDots
  - Setup docs: https://github.com/CopilotKit/OpenDots/blob/main/docs/SETUP.md
  - Related audit already in this repo: [openbot-audit-report.md](../../08-engineering/openbot-audit-report.md)
- **Shashankss1205/OpenDots:** https://github.com/Shashankss1205/OpenDots
  - Provider docs: https://github.com/Shashankss1205/OpenDots/blob/main/docs/PROVIDERS.md

## Press, reviews & security analyses consulted (secondary / "Reported" sources)

- **Launch & expansion coverage (Sep–Dec 2026, Jan 2027 billing):** `business-standard.com`, `cnet.com`, `skillmammoth.com`, `rzlt.io`, `tray.ai`, `apimaster.ai`, `benchlm.ai`, `dots101.com`, `hellogrowth.ai`, `magicboat.net`
- **Architecture & feature walkthroughs:** `emergent.sh`, `rework.com`, `medium.com`, `mindstudio.ai`, `notebookcheck.net`, `venturebeat.com`
- **Security & risk analyses:** `cyera.com`, `alekseialeinikov.com`, `permit.io`, `withwillow.ai`, `gmelius.com`
- **Reviews & criticism:** `vellum.ai` (proactive research read-only scope, EU launch delay, memory black-box criticism)
- **Channels (Watch, iMessage/RCS, email):** `indiatimes.com`, `datanorth.ai`, `ndtvprofit.com`, `datastudios.org`, `emailexpert.com`

## Related internal project docs

- [ADR-008 — Personal context and daily guidance](../../decisions/ADR-008-personal-context-and-daily-guidance.md)
- [ADR-009 — Conversation persistence and retention](../../decisions/ADR-009-conversation-persistence-and-retention.md)
- [ADR-011 — One ongoing conversation and proactive assistance](../../decisions/ADR-011-continuous-chat-and-proactive-assistance.md)
- [ADR-014 — Agent MCP tool access](../../decisions/ADR-014-agent-mcp-tool-access.md)
- [OpenBot audit report](../../08-engineering/openbot-audit-report.md)
- [Research working standard](../../standards/research.md)
