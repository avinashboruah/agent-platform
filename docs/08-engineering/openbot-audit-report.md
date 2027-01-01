# OpenBot Audit & Context Report

Date: 2026-12-31
Target: [reference/OpenBot](../../reference/OpenBot) (shallow clone of `https://github.com/CopilotKit/OpenBot.git`, MIT app template)
Method: [audit-context-building](../../tools/dev-skills/trailofbits/plugins/audit-context-building/skills/audit-context-building/SKILL.md) — follow the calls, separate executable code from specs/docs, cite exact lines, and mark missing server internals as `nothing found`.

> **Key finding first:** This repository is **not** the full source code of OpenBot. It contains the MIT-licensed frontends (`app/`, `desktop/`, `mobile/`, `extension/`), shared TypeScript prompt/context/routine/security modules (`shared/`), OpenAPI/AsyncAPI specs (`api/`), docs (`docs/`), and optional external AG-UI agent templates (`agent-*`). The main backend server (`ghcr.io/copilotkit/openbot`), computer runtime (`openbot-computer`), supervisor, and **CopilotKit Intelligence** (memory, durable threads, Automatic Learning) ship as external/separately licensed services — **`nothing found` for their internal implementation inside this repo.**

---

## 1. Dossier summary (who reaches what, where complexity clusters)

| Layer | Present in `reference/OpenBot/`? | Trust / license boundary |
| --- | --- | --- |
| Frontends (`app/`, `desktop/`, `mobile/`, `extension/`) | Yes (source) | MIT. Calls only OpenBot's REST/WebSocket API. |
| Prompt, context, summary, routine, security helpers (`shared/`) | Yes (source + tests) | MIT. Shared contracts imported by UI and bundled agents. |
| REST & WS contracts (`api/openapi/*.yaml`, `api/asyncapi.yaml`) | Yes (specs + contract tests) | Defines expected backend behavior; does **not** prove server enforcement by itself. |
| Remote agent harnesses (`agent-*`) | Yes (source) | Connect over AG-UI; receive forwarded prompt/context/skill snapshots. |
| Main backend server (`openbot-server`) | **No** (`nothing found` — pulled Docker image) | Declared in `docker-compose.yml:143` (`ghcr.io/copilotkit/openbot`). |
| Computer container & supervisor | **No** (`nothing found` — pulled Docker images) | Declared in `docker-compose.yml:563`, `:667`. |
| CopilotKit Intelligence (memory, Learning, realtime threads) | **No** (`nothing found` — separate product) | Separately licensed: free local desktop license, 30-day trial on K8s, paid in production (`README.md:107-113`). |

---

## 2. Conversation: prompts, history, follow-up, and personality

### How OpenBot maintains prompts (`shared/bot-prompt/`)
- **One file per rule section.** `shared/bot-prompt.ts:10-15` explains that prompt text lives in `shared/bot-prompt/` (one file per XML-like section such as `replies.ts`, `asking.ts`, `grounding.ts`, `how-to-work.ts`, `sources.ts`, `person.ts`) and is snapshot-tested by `tests/bot-prompt-rendered.test.ts` so changes to one section never silently alter another.
- **Model-family prompt variants.** `shared/bot-prompt/forms/default.ts` and `shared/bot-prompt/forms/gpt.ts` adapt instructions to how different model families behave. For example, `gpt.ts:62-70` removes numeric search quotas ("eight to twenty") after a GPT model treated them as a target and ran 63 Slack searches instead of 7.
- **Failure-driven rules with byte budgets.** Almost every paragraph in `shared/bot-prompt/` records a dated real failure above the rule (for example, `replies.ts:11-18`, `asking.ts:13-22`, `grounding.ts:10-20`). Rules are written to fix concrete bad behaviors, and the authors track prompt prefix size to avoid inflating latency and cost (`grounding.ts:64-65`, `asking.ts:59`).
- **How OpenBot makes replies feel human and competent (directly relevant to our 7/10 report):**
  - **Do not overuse the user's name:** *"Use their name only now and then when you speak to them, never on every reply."* (`shared/bot-prompt/person.ts:44`).
  - **Call the user "you", never "the user" or "the person", and hide internal IDs:** (`shared/bot-prompt/replies.ts:110-112`).
  - **Hide recovered failures and internal matching:** *"A step that failed and then worked is done: never tell of it or any trouble of yours (a timeout, a retry), even in your last message. Say the outcome."* (`shared/bot-prompt/replies.ts:108-110`).
  - **Do not invent fake warmth:** *"Add nothing to sound warm: thanks for kind words nobody recorded, or a talk that 'resonated', are made up."* (`shared/bot-prompt/grounding.ts:89-90`).
  - **Choose what is easy to undo instead of asking form-like questions:** *"A choice that is easy to undo is yours to make, never a question... Start your reply with the one you took... and do the work."* (`shared/bot-prompt/asking.ts:62-69`).
  - **Still ask *which one* before acting when multiple items match:** (`shared/bot-prompt/asking.ts:127-130`).
  - **Check the last paragraph before finishing:** if it announces a next step, promises work, or hands back something the Bot could do itself, do it instead of stopping (`shared/bot-prompt/replies.ts:68-72`).
- **How this differs from Agent Platform:**
  - Agent Platform uses a single concise `_SYSTEM_INSTRUCTIONS` string in `agent_platform/adapters/models/langchain_model.py:22-45` (~22 lines), plus optional fenced skill guidance (`Daily Planning`).
  - We do **not** yet have model-family prompt variants, per-section prompt snapshot tests, or explicit bans on stock empathy openers (*"It is completely normal..."*, *"I'm sorry to hear your schedule shifted."*).
  - Conversely, our prompt is much smaller and cheaper per call (~1,100–1,400 input tokens total in live runs), enforces a strict JSON `TaskDraft` schema, and backs it up with deterministic host-side `ensure_honest_reply()` enforcement (`agent_platform/agents/life_agent/agent.py`).

### History, compaction, and follow-up
- **Clearing before summarizing (`shared/context-window.ts:1-58`).** When a long run grows past `MOST_TRIGGER_TOKENS = 100_000` input tokens (lowered after a real cloud incident hit 384 calls and **126M input tokens** in 28 minutes — `context-window.ts:9-11`), old tool results are replaced with short pointers and recalled only on demand (`recall_earlier_results`).
- **Summarizing oldest exchanges once (`shared/context-summary.ts:1-75`).** If clearing tool results is still not enough, the model summarizes everything before the latest message, **caches** that summary (`summaryCache`) so prompt caching keeps working across steps, keeps the full transcript in storage, and appends `SUMMARY_CARRY_ON` (*"Carry on with the task from exactly where it stopped. Do not ask the person anything about it, do not acknowledge this summary and do not recap it"* — `context-summary.ts:74-75`).
- **Imported conversations (`shared/bot-prompt/person.ts:69-70`).** Tells the Bot to treat imported assistant messages as its own earlier replies so it stops asking the user to repeat what the previous assistant said.
- **Comparison with Agent Platform:** We send up to **6 whole prior exchanges** (`8,000` chars) inside a **`16,000`-char combined budget** (prioritizing profile > current records > skill > history > memory notes) with **no rolling LLM summary** (`agent_platform/agents/life_agent/context.py`, `ADR-009`). That is cheaper, avoids summary hallucinations, and preserves exact action provenance (`ops=`), at the cost of forgetting details beyond 6 exchanges unless saved separately.

### Personality
- Each Bot has standing instructions (`INSTRUCTIONS.md`) and a `skills/` folder separated into `determined/` (human-owned) and `learned/` (Bot-learned) (`docs/how-openbot-works.md:133-155`, `docs/automatic-learning.md:105-115`).
- Personality and tone live inside `INSTRUCTIONS.md` per Bot, editable by owners/admins, taking effect on the **next** conversation (`docs/how-openbot-works.md:145`).
- `shared/bot-prompt/person.ts:44` enforces natural naming frequency across every Bot.

---

## 3. Memory: what gets remembered, updated, corrected, and forgotten

> **Evidence boundary:** Server-side storage and recall code for memory are **`nothing found`** in this repo. Everything below is verified from `api/openapi/memory.yaml` and `docs/automatic-learning.md`.

- **What gets stored (`api/openapi/memory.yaml:6-16`).** OpenBot tracks metadata for each memory (who formed it, whether the user reviewed or paused it, and which source it came from). Where **CopilotKit Intelligence** is configured, Intelligence holds a copy of accepted memories and performs semantic recall.
- **Strict privacy & ownership (`memory.yaml:14-16`, `:31-32`).** Memories are isolated per organization, and **only the person themselves** can list, write, edit, pause, or forget them — *"an administrator can't either."*
- **Lifecycle operations (`memory.yaml:18-240`, `:250-530`):**
  - **Create:** `POST .../memories` (person-written facts start reviewed and immediately recallable).
  - **Update / Correct / Pause / Accept:** `PATCH .../memories/{memoryId}` edits text (replacing Intelligence's copy too), pauses/resumes (`enabled: false`), or approves a Bot-proposed/source-imported memory (`reviewState: confirmed`).
  - **Forget:** `DELETE .../memories/{memoryId}` stops all Bots from recalling it, retires Intelligence's copy, and **records a tombstone/suppression** so a re-sync of an external memory source does **not** re-import a forgotten fact (`memory.yaml:216-218`).
  - **Sources & Imports:** Connected apps can sync facts (`memory-sources` + `/sync`) or import pasted memory text (`memory-imports`), skipping duplicates and already-forgotten items (`memory.yaml:524-525`).
- **Important limits stated in OpenBot's own docs:**
  - *"A single-person OpenBot keeps no memory: every operation here answers not found there, but importMemories, which writes what it brings into the person's standing instructions there instead."* (`memory.yaml:10-12`).
  - **Screen recordings (trajectories) cannot be deleted from OpenBot yet:** Intelligence exposes no server-key deletion API for recordings (`docs/automatic-learning.md:94`).
  - **Automatic Learning skills (`docs/automatic-learning.md:105-115`):** `learned/global/` vs `learned/per-user/` can be edited, forgotten, or promoted to `determined/`; forgetting or editing a shared global skill always asks on a card.
- **Comparison with Agent Platform:** We use **Mem0 behind our host interface** (`ADR-002`) with explicit consent, a separate editable 5-question confirmed profile (`ADR-008`), and **no automatic promotion of chat lines into profile or memory** (`ADR-009`). Our remaining open gap (deferred in Phase I) is a unified `"forget"` suppression rule spanning profile, history, Mem0, and future summaries — OpenBot's tombstoned "stays forgotten on re-sync" contract in `memory.yaml:216-218` is a good pattern to reference when we write our ADR.

---

## 4. Tools: how reads and actions are chosen, checked, and verified

### How the model chooses reads and actions (`shared/bot-prompt/`)
- **Look before acting (`how-to-work.ts:24-29`).** Before writing to a calendar, sheet, doc, or thread, read what is already there first so you don't book over a fixed event or miss context.
- **Finish with your available routes (`how-to-work.ts:57-65`).** One failing tool action does not mean the goal is impossible; try another action/app/route before handing the step back to the user.
- **Batch independent reads and changes in one step (`how-to-work.ts:81-94`).** Avoids paying 2+ seconds per sequential tool turn (measured after 63% of calls were single-tool steps).
- **Decide from actual content, never labels (`grounding.ts:23-35`).** Open candidate items instead of trusting titles/invite lists alone, and cite sources in plain words (`sources.ts:62-84`).

### How actions are checked and governed (`docs/architecture.md`, `docs/approvals.md`)
- **Action boundary:** Computer containers never decide policy. Every acting browser, file, and app call passes through the server gateway: resolve target → evaluate policy → write audit row → forward only if allowed → write failure audit row if forwarded call fails (`docs/architecture.md:54-62`).
- **Cedar policy engine (`docs/architecture.md:80-115`).** Rules are written in **Cedar** (migrating from legacy CEL) with forbid-before-permit evaluation and fail-closed errors. Every rule receives `initiator.kind` (`person`, `deployment`, `routine`, `responsibility`, `memory`, `handoff`, `directory`, `unknown`) so policies can distinguish attended chats from unattended background runs (`docs/architecture.md:72-78`, `:147-166`).
- **Approval hierarchy (`docs/approvals.md:5-23`).**
  1. Hard action kinds (delete, send, share, post, pay, password/security changes) always ask unless explicitly allowed.
  2. Strictest matching rule (admin rules override personal rules).
  3. Optional Auto-review.
  4. `Ask before` (`Risky changes` vs `Every change`).
  5. **Tasks started from proactivity ask before every change** (`docs/approvals.md:23`).
- **Manual vs Auto mode (`docs/approvals.md:29-57`).** In `Auto` mode (on by default for personal/team; off on enterprise), an automated safety check approves routine sends/posts instead of asking the user. It trips back to manual cards after **3 holds in a row or 20 in one conversation** (`docs/approvals.md:45-46`). Deleting, sharing, paying, sign-in details, and security settings **always** ask.
- **Skip approvals (`docs/approvals.md:62-115`).** Per-conversation or per-Bot toggle with an unhideable warning banner; still refuses to skip deleting, paying, passwords, security settings, and `Always ask`/admin rules.

### How results are verified (honest limit)
- OpenBot explicitly states it runs **no LLM judge** on every user turn to verify completeness or grounding (`shared/bot-prompt/replies.ts:20-23`, `shared/bot-prompt/grounding.ts:67-70`), because re-reading every source with a second model on every turn is too slow and expensive. Instead, it relies on prompt rules, tool return values, the server policy gateway, and the Activity audit log.
- **Risk default contrast with Agent Platform:** OpenBot's shipped startup policy is **permissive** (`deny: []`, `allow: ["true"]`, `docs/architecture.md:107-109`) with `Auto` mode ON by default for personal/team. Agent Platform is **stricter** — deny-by-default unless a permission row exists, indirect-source downgrade, immutable approval snapshots, and deterministic `ensure_honest_reply()` + receipt-backed `verified` status.

---

## 5. Proactivity: triggers, quiet rules, and user control

Verified from `docs/proactivity.md` (server scheduler implementation: `nothing found` in this repo).

- **Read-only rule:** Proactive checks and the **Chief of Staff** *"only read. It never acts for you without asking"* (`docs/proactivity.md:3-4`). Anything raised waits for user action, and clicking **Work on it** opens a dedicated conversation per item (`docs/proactivity.md:116-119`).
- **What triggers contact:**
  - **Chief of Staff schedule:** weekday morning brief within 30 min after `8:00` local time, then every `4` hours (up to `8` Bots per look; `docs/proactivity.md:7-9`, `:167`, `:339`).
  - **Connector events (between looks):** Gmail, Slack, Google Calendar, Notion, Outlook, Drive/Sheets polling, GitHub, Linear, Sentry, PagerDuty, webhooks (`docs/proactivity.md:64-68`).
  - **Cheap pre-filter:** Each event is checked against a user's plain-English condition (*"only customer complaints"*) by a **small, quick model call** seeing only that event and condition. Non-matching events cost nothing and do not wake the Bot (`docs/proactivity.md:83-85`).
  - **Internal platform state:** stalled hand-offs, failed routines, broken connectors, waiting approvals (at most 1 extra look/hour; `docs/proactivity.md:179-182`).
  - **Urgency split (`Now` vs `Today`):** Only **`Now`** (decisions/risks that cannot wait) sends a push notification within a minute; everything else waits for the next look or morning brief (`docs/proactivity.md:332-335`).
- **When it stays quiet (strong anti-spam design):**
  - **Burst coalescing:** Events arriving close together trigger **one** look covering all of them (`docs/proactivity.md:89-90`).
  - **Event caps:** `30` events/hour and `720`/day across all Bots (`docs/proactivity.md:92-93`).
  - **Look caps:** `24` scheduled looks/day per Bot (+ separate `Run now` budget; `docs/proactivity.md:273-275`).
  - **Ignored-Bot pause:** Auto-pauses when raised items go unanswered for a while (`docs/proactivity.md:54-55`).
  - **2-week inactivity shutoff:** If the user does nothing for 2 weeks, Chief of Staff stops briefs, scheduled looks, and notifications completely — and resumes automatically on the next user action (`docs/proactivity.md:369-374`).
  - **Sleep/downtime catch-up:** On Desktop, missed days produce **one** brief on wake (never a flood). On Cloud/server, a brief >1 hour late is skipped (`docs/proactivity.md:350-355`).
- **How users stay in control:** Global off switch (admin can override in team edition), per-Bot `Proactive` switch, `Reports to Chief of Staff` vs `Direct`, `Pause`, connector toggles, editable instruction history with version rollback, `Useful` / `Not useful` feedback stored as editable plain-text lines (*"What it has learned"*), and `Held back` list with `Raise anyway` (`docs/proactivity.md:13-59`, `:191-235`).

---

## 6. Architecture: background work, recovery, cost, and permissions

- **Multi-service deployment (`docs/architecture.md:12-31`).** React/Vite `app` (`3010`), Hono `server` (`3001`), `agent-computer` (`4100`), `supervisor` (`4500`), `agent-langgraph-ts` (`4215`), `agent-langgraph-agui` (`4201`), `PostgreSQL` + `pgvector`, S3 object storage, and external `CopilotKit Intelligence`.
- **Background work & multi-replica coordination (`docs/architecture.md:26-31`).** The server image itself runs migrations and scheduled work (`x-openbot-scheduled-work: server`). Multiple replicas coordinate through PostgreSQL `LISTEN`/`NOTIFY` (`channel_activity`, `action_policy_changed`, `openbot_work_offered`, etc.), but notifications are never treated as the record — replicas always re-read the database.
- **Recovery & resilience:**
  - **Routine firing frame (`shared/routine-firing.ts:7-38`).** Wraps scheduled instructions in fixed framing sentences (`frameFiring`) after a real bug where `"Every run, append..."` caused a Bot to call `list_routines`, see itself, do nothing, and report `succeeded`. The frame is presentation-only and never stored as a user message.
  - **Partial context load (`docs/using-openbot.md:309-325`).** If memory, skills, or a connector fails or times out, the Bot continues with what loaded and surfaces a note — same philosophy as our `HostContextAssembler` error isolation.
  - **Streaming replay (`docs/architecture.md:49`).** Runs write events to Intelligence threads so reloads/second tabs replay from the start.
- **Cost controls:**
  - `MOST_TRIGGER_TOKENS = 100_000` cap on tool-result clearing (`shared/context-window.ts:52`).
  - Cached compaction summary (`summaryCache`) preserving prompt caches (`shared/context-summary.ts:24-26`).
  - `shared/model-call-policy.ts:121-460` models provider-specific cache thresholds, price cliffs, disjoint token counts (`inputTokens`, `outputTokens`, `cacheReadInputTokens`, `cacheWriteInputTokens`, `reasoningTokens`), missing usage staying absent (never `0`), and stall/retry rules (`:257-327`).
  - Cheap event pre-filter model + look/event daily caps (`docs/proactivity.md:83-93`, `:273-275`).
- **Permissions, isolation & security:**
  - **Per-computer derived tokens (`docs/architecture.md:129-130`).** Each per-person/isolated computer receives `HMAC-SHA256(COMPUTER_TOKEN, "openbot computer token v1\n<kind>:<id>")`, never the deployment master token.
  - **Network separation (`docs/architecture.md:132`).** PostgreSQL and object storage sit on a `data` network; the Docker-socket `supervisor` sits alone on a `control` network; computers cannot reach either directly.
  - **Egress proxy (`docs/architecture.md:136`).** Blocks cloud metadata addresses in all modes and enforces allow/deny network policies.
  - **Signed security floor (`shared/security-floor.ts:1-60`).** Uses Ed25519 signatures and monotonic `serial` numbers to block vulnerable versions of Desktop/Mobile/Recorder/backend even offline.
- **Telemetry & management caveat (`README.md:181-196`).** Team/trial Helm installs include a CopilotKit management agent that is **on by default** (cannot be disabled on trial or monthly plans; annual plans can set `management.enabled=false`). Separately, CopilotKit's runtime sends usage telemetry to `https://telemetry.copilotkit.ai` unless `COPILOTKIT_TELEMETRY_DISABLED="1"` is set. It never runs on Desktop personal edition or without a team license.

---

## 7. Evidence matrix: executable source vs. docs/demos

| Area | Verified in executable source (`reference/OpenBot/`) | Documented / specified only (backend absent) | Careful caveat / marketing gap |
| --- | --- | --- | --- |
| Prompt structure & human tone rules | **Yes** — `shared/bot-prompt/*.ts`, `forms/default.ts`, `forms/gpt.ts` | How `openbot-server` injects tenant-specific prompts | "AI coworkers ready for enterprise" depends on tuned closed server orchestration + licensed Intelligence. |
| Compaction & caching rules | **Yes** — `shared/context-window.ts`, `shared/context-summary.ts`, `shared/model-call-policy.ts` | Server-side cache persistence & gateway execution | Notice real incident: 126M tokens in 28 min before the 100K cap (`context-window.ts:9-11`). |
| Routine firing framing | **Yes** — `shared/routine-firing.ts` | Server scheduler loop & DB queue | Source confirms prior silent-noop bug fixed by framing. |
| Memory create / edit / forget / tombstone | **No** (`nothing found` in server code) | **Yes** — `api/openapi/memory.yaml`, `docs/automatic-learning.md` | Single-person OpenBot keeps **no** separate memory (`memory.yaml:10-12`); Recorder trajectories cannot be deleted (`automatic-learning.md:94`). |
| Cedar policy & Auto-mode safety check | **No** (`nothing found` in server code) | **Yes** — `docs/architecture.md:80-115`, `docs/approvals.md` | Default shipped policy is **allow-all** (`deny: []`, `allow: ["true"]`) and Auto mode is ON by default outside enterprise. |
| Proactivity / Chief of Staff | **No** (`nothing found` in server code) | **Yes** — `docs/proactivity.md`, `api/openapi/chief-of-staff*.yaml` | Event pre-filter, 2-week shutoff, and `Now`/`Today` triage are documented well, but unverified in server code here. |
| Self-hosting & local-first claim | **Partial** — Compose/Helm files & MIT UI are here | Closed Docker images (`openbot`, `openbot-computer`, `supervisor`) + Intelligence | Production K8s requires a **paid Intelligence license** (`README.md:111`), Helm eval runs **shared computers** unless sandbox controller is added (`README.md:145`), and trial/team installs include management telemetry by default (`README.md:181-196`). |
| Signed minimum-version security floor | **Yes** — `shared/security-floor.ts` | Cloud/Desktop updater feed hosting | Clean, well-tested Ed25519 design. |

---

## 8. What Agent Platform should borrow — and what to skip

**Worth adapting (ideas only, in our own Python/FastAPI/LangGraph stack):**
1. **Human-tone prompt rules** from `person.ts`, `replies.ts`, and `grounding.ts`: use the user's name rarely, ban canned empathy openers, hide recovered retries/timeouts, never add fake warmth, and ask candidates from the prior turn (*"Do you mean X?"*) instead of blank-form questions.
2. **Dated failure comments + prompt snapshot tests** around `_SYSTEM_INSTRUCTIONS` so prompt changes don't silently regress tone or token cost.
3. **Tombstoned `"forget"` contract** (reference `memory.yaml:216-218`) when we write our Phase I `"forget"` ADR so forgotten facts do not reappear on re-sync or future retrieval.
4. **Proactivity quiet rules** when we design our coaching review loop: `Now` vs `Today`, burst coalescing, daily look cap, ignored-item pause, and automatic 2-week inactivity shutoff.
5. **Routine firing framing** (reference `shared/routine-firing.ts`) if future recurring jobs feed instructions into the same chat model.

**Do NOT adopt:**
- OpenBot's permissive `allow: ["true"]` startup default or `Auto` safety-check mode overriding manual permissions for writes.
- Heavy multi-container / Kubernetes / PostgreSQL / S3 / gVisor infrastructure before actual multi-user demand justifies it (our SQLite + APScheduler + single host stays dramatically simpler and cheaper).
- Dependency on a separately licensed Intelligence service or default-on management telemetry.
- Moving away from our deterministic `ensure_honest_reply()` and receipt-backed verification.
