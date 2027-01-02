# 04 — Proactivity & Communication Channels

Back to [index](README.md).

## What makes Dots "proactive"?

Most AI assistants only speak when you type first. Dots run **background checks** even when you're away:

### Read-only "Proactive Research"
- **Reported / Documented:** While idle, a dot can scan **permitted read-only sources** (such as incoming emails, Slack messages, or your calendar) to spot conflicts, unanswered threads, missed updates, or useful prep work.
- **Core safety rule:** Proactive research is **read-only by design**. Reading something in the background is not supposed to send emails, edit live records, or spend money on its own.
- **What it produces:** Private notes, morning-style briefs, flagged conflicts, or drafted items waiting for your approval in the **Activity View**.

### Unknown details about proactive triggers
Public docs do **not** publish:
- Exact polling intervals / cron cadence for proactive checks
- Exact quiet-hours rules or daily notification caps
- Exact scoring prompt that decides "interrupt the user now" vs "wait until later"
- How quickly it backs off when a user ignores proactive suggestions

*(By contrast, our local [OpenBot audit](../../08-engineering/openbot-audit-report.md) documents concrete anti-spam ideas like `Now` vs `Today`, burst coalescing, daily look caps, and a 2-week inactivity shutoff.)*

## Where you can talk to a Dot

| Channel | What it does | Availability / status | Evidence |
| --- | --- | --- | --- |
| **Web (`chatgpt.com/dots`)** | Full chat, Activity View, Custom Rules, and cloud computer viewer | Eligible paid plans & regions | Documented |
| **Desktop app (Mac / Windows)** | Unified Chat + Work stream, Activity, optional local PC bridge, **Mac menu bar quick-access** (check calendar / message without opening main window), and **meeting follow-along & transcription** (Dec 22, 2026, macOS Business/Enterprise — uses local audio without joining as a bot, supports live private Q&A, saves notes + action items in ChatGPT Space) | Eligible plans (must stay open for local PC/audio access) | Documented (`help.openai.com`, `openai.com`) |
| **Mobile apps (iOS / Android)** | Chat, proactive push notifications, and live voice calls | Eligible plans & regions | Documented |
| **Voice calls** | Call your dot in real time to check progress or give spoken instructions | Mobile / app voice | Documented |
| **Apple Watch app** *(Dec 17, 2026)* | View proactive updates, dictate replies, watch-face complications, start in-app voice calls | Plus, Pro, and Business plans | Documented (`help.openai.com`) |
| **Slack & Microsoft Teams** | Receive updates, coordinate work, and answer check-ins inside team channels | Workspace integration | Documented / Reported |
| **Email (`@dotmail` + Gmail/Outlook)** | Connect personal mail **or** give your dot its own address (`handle@workspace.dotmail.com`) to receive, triage, and draft/send mail (subject to rules) | Supported plans/workspaces | Documented / Reported |
| **iMessage & RCS** | Text your dot, send photos, or leave voice notes like texting a friend | **Limited beta** (US, Canada, Mexico reported) | Documented / Reported |

## The Activity View

**Documented:**
Because work happens while you aren't watching, Dots rely on a dedicated **Activity View** that shows:
- Ongoing background tasks
- Completed actions and research
- Paused tasks waiting for a sign-in, approval, or clarification
- Controls to pause, inspect, modify instructions, or stop execution

## What this means for Agent Platform

- **Start small on channels:** We already have web (desktop + mobile responsive), voice playback/recording, optional LiveKit voice (owner-only), and ntfy/Apprise reminders. Don't chase `@dotmail`, Slack, Teams, iMessage/RCS, and watch apps yet — nail **reliable web + bell-icon inbox + honest calendar/task context** first.
- **Keep proactive work strictly read-only:** When we eventually add proactive daily check-ins (deferred in [ADR-011](../../decisions/ADR-011-continuous-chat-and-proactive-assistance.md)), borrow Dots' read-only rule: **suggest and draft freely, never mutate or send automatically from background runs.**
