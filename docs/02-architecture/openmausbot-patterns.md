# Reusable Patterns Adopted from OpenMausBot

| Field | Value |
| --- | --- |
| Status | Draft (implementation notes) |
| Version | 0.1.0 |
| Last updated | 2026-12-25 |
| Source analyzed | [milind-soni/OpenMausBot](https://github.com/milind-soni/OpenMausBot) (Apache License 2.0, local clone at `reference/OpenMausBot`) |
| Related docs | [System architecture](system-architecture.md) · [Threebot patterns](threebot-patterns.md) · [MVP guide](../01-foundation/mvp.md) |

## Platform overrides

These are source patterns under evaluation. Follow the [system architecture](system-architecture.md) for authorization, scope, retries and privacy. Device selection never grants blanket authority. A live session needs explicit scope and a visible stop control. Partition browser state by user, account and agent. Keep control messages authenticated separately from media. Provider-specific features and deployment assumptions require validation.

## Objective

Record the strongest architectural patterns from OpenMausBot — especially **giving an agent the user's personal laptop screen**, the **3-tier browser strategy**, **fast free decision routing**, **GPT-Live client delegation**, the **unified `Assignment` runtime**, and **provenance envelopes** — adapted to our Python + FastAPI + SQLite + LangGraph architecture.

> Apache 2.0 licensed: if reusing code verbatim later, retain license/copyright/NOTICE attribution per `reference/OpenMausBot/LICENSE`.

## At a glance

| # | Pattern | OpenMausBot reference | Target in Agent Platform | When to build |
| --- | --- | --- | --- | --- |
| 1 | Personal laptop screen (`cua-driver`) | `docs/computer-use-integration.md` | `adapters/computer/` | Post-MVP (computer use) |
| 2 | 3-tier browser strategy | `docs/computer-use-integration.md` | `adapters/browser/` | Post-MVP (web errands) |
| 3 | Fast free decision routing | `docs/decision-model.md` | `host/orchestration/router.py` | Multi-agent / rooms |
| 4 | Unified `Assignment` runtime + outward restart guard | `docs/runtime-contract.md` | `host/orchestration/assignments.py` | MVP Step 6+ |
| 5 | Provenance envelope | `docs/runtime-contract.md` (§4) | `host/sessions/envelope.py` | MVP Step 2+ |
| 6 | GPT-Live client delegation & untrusted data channel | `server/live-call.ts`, `docs/voice-mode.md` | `adapters/livekit/` | MVP Step 5 (voice) |

---

## 1. Personal laptop screen (`cua-driver`)

How OpenMausBot gives an agent control over **your own computer** safely without brittle scripts or hijacked OS permissions:

- **One provider only:** Use the official Rust **`cua-driver`** binary (`@trycua/cua-driver`) in embedded mode (`CUA_DRIVER_EMBEDDED=1`, private Unix socket / Windows named pipe). Avoid bolting on secondary clickers (`cliclick`, `robotjs`, `nut.js`, frozen Python computer servers).
- **Host-owned lifecycle:** The desktop/host app owns spawning and stopping `cua-driver` so OS permissions (e.g., macOS Accessibility / Screen Recording TCC prompts) belong cleanly to **one** app identity — never spawn from an untrusted worker/child process.
- **Official MCP proxy:** Don't hand-roll a socket proxy. Attach via:
  ```bash
  cua-driver mcp --embedded --socket <private_socket_path>
  ```
- **Accessibility trees first, pixels second:** Prefer `ax` element paths (`get_accessibility_tree`, `get_window_state`) over pixel coordinates — works on background/hidden windows without stealing the user's cursor.
- **Explicit consent:** Ask the user **once in plain language** before an agent touches their own computer in a request (unless they explicitly selected "this computer" as the workspace), at *every* autonomy level.
- **Key tool surface:** `start_session`, `click`, `double_click`, `right_click`, `drag`, `scroll`, `type_text`, `press_key`, `hotkey`, `move_cursor`, `get_window_state`, `get_desktop_state`, `get_accessibility_tree`, `list_windows`, `list_apps`, `launch_app`, `bring_to_front`, `check_permissions`, `get_screen_size`, `zoom`, `screenshot`.
- **Platform caveats (verified in OpenMausBot docs):**
  - Supported: macOS 15+, Windows x64, Ubuntu 24.04 GNOME/Xorg (beta).
  - Guarded/restricted: Ubuntu GNOME/Wayland still requires upstream fixes (`#345` / `#109`).
  - Keep **Local VM** and **Cloud Linux desktop** as separate providers behind the same computer tool interface for full untrusted isolation.

---

## 2. 3-tier browser strategy

Choose the lightest tier that can complete the task without fighting Chrome protections:

| Tier | Approach | Best for | Key caveat |
| --- | --- | --- | --- |
| **1. Embedded browser** | App's own Chromium view (`persist:agent-<id>` session partitions) driven via CDP (`Input.*`, `Page.*`, `Accessibility.getFullAXTree`) | Zero-install browsing, watching the agent live, handing mouse back for CAPTCHA/login | Google OAuth blocks embedded webviews — fall back to Tier 2/3 |
| **2. Real Chrome extension** | Opt-in extension bridge (`@playwright/mcp --extension` + browser extension using `chrome.debugger`) | Tasks needing the user's already logged-in Chrome tabs | Chrome 136+ disables `--remote-debugging-port` on default profiles; requires extension install |
| **3. Persistent Playwright MCP** | `@playwright/mcp` launching system Chrome (`--browser chrome`) with a dedicated persistent profile | Heavy automation, isolated logins, headless/background work | Keep strict domain/download limits and separate from user's real profile |

*Note:* OpenMausBot explicitly **skipped `browser-use`** because it is Python-loop-centric and tries to own the agent loop itself — keeping Playwright/CDP under our host tool executor keeps **LangGraph** as the single reasoning loop.

---

## 3. Fast free decision routing

Use a lightweight classifier model *only* to pick **which agent/route handles an un-mentioned message** in a few hundred milliseconds (falls back cleanly to the lead agent whenever disabled, unavailable, or low confidence — **never** performs actions itself):

- **Supported providers (in fallback order or explicit selection):**
  1. **Cloudflare Workers AI (free tier)** — `10,000 Neurons/day` free (e.g., Clef / Clef-flash for routing; Clairic for quick extraction). Needs `Account ID` + API token.
  2. **TypeSafe Jev** — calibrated classifier (OpenMausBot measured its `0.6` confidence threshold against Jev).
  3. **OpenRouter Decisions API** — e.g., `typesafe/jev-1.13` or compatible decision model.
  4. **Custom OpenAI-compatible endpoint** — strict JSON schema with `temperature: 0` (e.g., Gemini Flash OpenAI-compatible endpoint or local model).
- **Failure rule:** Fall back only to an already authorized lead. If none is eligible, stop or ask the user. Routing confidence is strictly for picking a responder — it **never** grants permissions.

---

## 4. Unified `Assignment` runtime & outward-action restart guard

Replace ad-hoc handoffs/delegations with **one SQLite-backed `Assignment` state machine** (`assignments` + append-only `assignment_events` + `inbox`):

- **Key fields:** `root_id`, `parent_id`, `depth`, `origin` (`person | routine | outside`), `requester`, `assignee`, `mode` (`work | consult | notify`), `reply` (`resume | poll | none`), `status`, `outcome`, `level` (computed at enqueue, immutable), `executions`, `restarts`, `result`, `evidence`.
- **Every state change** writes both the row and its append-only event inside **one SQLite transaction** before acting.
- **Restart guard (huge safety win):** At startup, for any `running` assignment with no children started yet, query the host's activity log via `outward(assignment)`:
  - Resume only after reconciling the durable operation ledger. An empty log is insufficient evidence.
  - Reuse verified receipts. If dispatch may have happened and evidence is missing, preserve `unknown` for review. Never replay the entire assignment.
- **Loop & budget guards:** Stop continuing tasks after `2` consecutive continuations with zero successful tool calls, or `3` identical consecutive errors. Track `requests`, `executions`, `wakes` per root; reset only on durable progress.
- **Time-spent rule:** Time parked waiting on the user or an offline/asleep peer machine does **not** count against stall windows.
- **Authority rule:** Never raise permission level across an `outside` origin (webhook/guest/external content). Note: **we still keep our stricter rule** that sibling agents never auto-inherit permissions without explicit host policy.

---

## 5. Provenance envelope

Open every turn/message an agent reads with one consistent, host-generated header (never model-written):

```text
[From <who> · <what> · <authority>]
```

- Examples:
  - `[From Avinash (person) · request req_104 · on their behalf at your level]`
  - `[From Life Agent (bot) · consultation as_7f3k · information only]`
  - `[From email webhook · event ev_99 · information only]`
- **Three authority tags max:** `on their behalf at your level` (only for authorized user/routine lineage), or `information only` (outside events, consultations, reports, questions).
- **Anti-spoofing:** Escape any model- or user-written text that imitates the `[From ...]` opening syntax before wrapping it in prompts.

---

## 6. GPT-Live client delegation & data channel security

From `server/live-call.ts` and `docs/voice-mode.md`:

- **Keep API keys off the client:** The host creates the session and holds provider credentials; the browser/app only receives the SDP answer / media session.
- **Keep LangGraph as the brain:** Use GPT-Live's **client delegation** pattern so GPT-Live handles natural speech/turn-taking/barge-in while delegating real reasoning and tool proposals back to our host/LangGraph runtime.
- **Untrusted client data channel:** Restrict client-emitted events on the media data channel to `session.close` (hang up) only; every context/message append travels over the authenticated host **sideband**.
- **Voice narration & clear approvals:** Read short factual activity lines during slow tool runs (`5–60s`) so silence doesn't feel like a dropped call. For consequential actions require an authenticated approval bound to the exact revision. Spoken words alone cannot authorize execution.

---

## What NOT to copy

- **Electron + local CLI wrapper model (`claude`/`codex` CLIs)** — our core stays a standalone Python + FastAPI + LangGraph monolith.
- **Full-access as default level** — Agent Platform stays draft/ask by default with deterministic code-enforced permissions.
- **Automatic requester answering child questions without user opt-in** — keep consequential choices visible to the user.

## References

- Local clone: `reference/OpenMausBot` (Apache 2.0)
  - `docs/computer-use-integration.md`
  - `docs/runtime-contract.md`
  - `docs/decision-model.md`
  - `docs/voice-mode.md`
  - `server/live-call.ts`
