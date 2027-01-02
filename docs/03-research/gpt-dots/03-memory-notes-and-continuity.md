# 03 — Memory, Notes & Continuity

Back to [index](README.md).

## How Dots remember things

**Documented:**
1. **Shared ChatGPT Memory (optional):** A dot can inherit your broader ChatGPT Memory (saved memories, past chats, custom instructions) so you don't have to repeat your background. You can turn off shared ChatGPT Memory in Settings if you want to restrict sharing between regular chats and your dot.
2. **Dot's own private background notes:** Beyond normal chat history, a dot keeps notes about your preferences, ongoing projects, past decisions, and working style so it stays consistent across days and across different channels (web, mobile, Slack, email, text).
3. **Connected-app context:** When permitted, it pulls fresh context from connected apps (such as email, calendar, or Drive) to keep ongoing work grounded.

## What Dots explicitly do NOT store in context

**Documented (OpenAI Help Center):**
- **Credentials / passwords** — When a website needs a sign-in, users enter credentials through secure forms the model cannot directly view (or use browser Take Over).
- **Images and screenshots** — OpenAI notes a dot's persistent context does **not** retain raw credentials, images, or screenshots.

*(Unknown: exact encryption/key management internals and whether transient browser frames exist in short-lived execution logs.)*

## Privacy, model training, and data retention

| Topic | Behavior | Evidence |
| --- | --- | --- |
| **Business / Enterprise training** | Organization data is **not** used to train OpenAI models by default | Documented |
| **Consumer (Plus/Pro) training** | Follows your ChatGPT Data Controls (*"Improve the model for everyone"* toggle) | Documented |
| **Temporary chat (ChatGPT)** | Isolated, excluded from history & training, purged after 30 days (standard ChatGPT behavior) | Documented |
| **Deleting a dot** *(renamed from "Reset")* | Erases the dot's own cloud context/memories and archives the main conversation thread; **users must manually stop ongoing scheduled background tasks** | Documented (`help.openai.com`, `dots101.com`) |
| **Data Residency & EKM** | Data residency and Enterprise Key Management (EKM) supported for dots (excluding certain restricted compliance environments) | Documented (`openai.com`) |
| **Files created elsewhere** | Files saved to ChatGPT Library, your local PC, or connected repos **stay there** and follow that location's retention rules even if you delete the dot | Documented |
| **Zero Data Retention (ZDR)** | Restricted; generally unavailable for certain local-computer execution tasks | Documented |

Notice how closely OpenAI's deletion rule matches our own **ADR-009** rule: deleting a chat/dot erases its conversation memory, **without pretending to erase separate records like tasks, files, backups, or external provider copies.**

## Known criticisms of Dots' memory

**Reported (early reviews, e.g., `vellum.ai`):**
- **"Memory black-box":** Because a dot quietly learns preferences and writes notes over weeks in the background, reviewers found it can feel hard to inspect, correct, or surgically erase *one* stale fact without wiping everything.
- **Drift over long threads:** If a dot stores a wrong assumption in its private notes, it can keep acting on that bad assumption across future proactive checks until the user notices and corrects it.

## What this means for Agent Platform

Our current design is actually **more transparent and user-controlled** than a black-box background notebook:
- Profile facts live in an explicit confirmed profile ([ADR-008](../../decisions/ADR-008-personal-context-and-daily-guidance.md)).
- Chat messages are **never** silently promoted to permanent memory or profile facts ([ADR-009](../../decisions/ADR-009-conversation-persistence-and-retention.md)).
- **Good idea to borrow:** When we eventually add "forget" across Mem0 + profile + summaries, keep a **tombstone/suppression record** so forgotten facts never sneak back in from old sources (a gap also noted in our [OpenBot audit](../../08-engineering/openbot-audit-report.md)).
