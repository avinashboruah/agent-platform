# Reusable Patterns Adopted from Threebot

| Field | Value |
| --- | --- |
| Status | Draft (implementation blueprint) |
| Version | 0.1.0 |
| Last updated | 2026-12-24 |
| Source analyzed | [swk-tools/threebot](https://github.com/swk-tools/threebot) (`v0.1.64`, MIT License, local clone at `reference/threebot`) |
| Related docs | [MVP guide](../01-foundation/mvp.md) · [Project vision](../01-foundation/vision.md) · [Planning board](../board.md) |
| Decision records | None yet — create ADRs when locking runtime/storage choices |

## Objective

Capture every high-value backend, security, memory, skill, and multi-agent pattern from Threebot so we can implement them cleanly in **Agent Platform's Python + SQLite + code-enforced-permissions architecture** without reinventing hard edge cases or inheriting Threebot's T3 Code dependency and permissive security model.

> **Important distinction:** Threebot is MIT-licensed, so we may adapt both its designs and (later, if desired) frontend components — keep proper attribution per its `LICENSE` / `NOTICE` if copying code verbatim. All specs below are adapted to our architecture: **the host owns state, permissions, tool execution, and scheduling in deterministic Python code.**

## At a glance

| # | Pattern | Threebot reference | Target owner in Agent Platform | When to build |
| --- | --- | --- | --- | --- |
| 1 | Reviewed drafts & idempotent approvals | `server/reviewed-actions.mts`, `shared/reviewed-actions.mts` | `host/approvals/` + `storage/` | MVP Step 1–4 |
| 2 | Canonical skills sync & SHA-256 manifest | `server/bot-skills-sync.mts` | `host/skills/` | MVP Step 2–4 |
| 3 | Encrypted Vault & domain-locked secret fill | `server/vault.mts` | Reference only (`keyring` first per [ADR-003](../decisions/ADR-003-infrastructure.md)) | Deferred |
| 4 | In-process MCP token broker | `server/mcp-token-broker.mts` | `host/security/tokens.py` | MVP Step 6 (MCP / specialists) |
| 5 | Streaming secret masking & reveal tokens | `server/secret-mask.mts`, `shared/secret-mask.mts` | `host/security/masking.py` | MVP Step 4–5 (UI / LiveKit) |
| 6 | Owner-locked memory, taint queue, snapshots & search | `server/memory.mts`, `server/memory-guard.mts`, `server/memory-search.mts`, `shared/memory-snapshot.mts` | `host/memory/` | MVP Step 2 & Step 6 |
| 7 | Multi-agent Rooms turn engine | `server/rooms.mts` (+ `server/room-turn.mts`) | `host/orchestration/rooms.py` | Post-MVP / multi-agent |
| 8 | Routine fallback chains & zero-token gate scripts | `server/routine-fallbacks.mts`, `server/routine-gate-test.mts`, `shared/routine-advanced.mts` | `host/scheduler/` | MVP Step 3+ |

---

## 1. Reviewed drafts & idempotent approvals

**Problem solved:** Prevents duplicate sends, stale edits, race conditions across devices, and ambiguous retries after crashes/timeouts for any external or high-impact action (sending messages, emails, SMS, calendar invites, agent-to-agent handoffs).

### State machine

```mermaid
stateDiagram-v2
    [*] --> draft: create()
    draft --> draft: edit() [revision++]
    draft --> declined: decline()
    draft --> sending: send() [CAS claim]
    sending --> sent: receipt verified
    sending --> failed: definite pre-commit refusal
    sending --> unknown: timeout / drop / crash > 120s
    failed --> draft: edit() [new operation ID]
    failed --> declined: decline()
    unknown --> sent: reconciled evidence
    unknown --> failed: proven refusal
    sent --> [*]
    declined --> [*]
```

### SQLite schema (adapted from `server/reviewed-actions.mts`)

```sql
CREATE TABLE IF NOT EXISTS reviewed_actions (
    id          TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    operation_id TEXT NOT NULL UNIQUE,
    expires_at INTEGER NOT NULL,       -- UTC epoch seconds
    cancelled_at INTEGER,
    source_key  TEXT NOT NULL,          -- JSON array: [environment_id, session_id]
    item_id     TEXT,                   -- NULL for agent proposals; message ID for user "Send to..."
    state       TEXT NOT NULL CHECK (state IN ('draft','sending','sent','declined','failed','unknown','external')),
    revision    INTEGER NOT NULL,
    receipt_id  TEXT,
    created_at  TEXT NOT NULL,          -- ISO-8601 UTC
    updated_at  TEXT NOT NULL,
    data_json   TEXT NOT NULL           -- Validated action payload + target snapshot
);

CREATE INDEX IF NOT EXISTS idx_reviewed_actions_source
    ON reviewed_actions (source_key, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_reviewed_actions_pending
    ON reviewed_actions (state, updated_at ASC)
    WHERE state IN ('draft', 'failed', 'sending');
```

### Implementation rules (must enforce in code)

1. **Claim a fresh approved draft.** Only the host approval handler can run this statement after authenticating the actor and checking approval, live policy and the stored snapshot in the same transaction. Parameters come from host context and validated records. Persist the ledger attempt in that transaction before external I/O.
   ```sql
   UPDATE reviewed_actions
   SET state = 'sending', updated_at = :timestamp
   WHERE id = :id AND revision = :revision AND state = 'draft'
     AND tenant_id = :tenant AND user_id = :user AND agent_id = :agent
     AND account_id = :account AND operation_id = :operation
     AND expires_at > :now AND cancelled_at IS NULL;
   ```
   Require one changed row or stop. Do not change the approved data during the claim. Any edit replaces the immutable operation snapshot with a new ID, increments revision, retains the previous ledger outcome and invalidates approval. Use separate reconciliation for unknown outcomes.
2. **Approval never accepts replacement text:** The `send` decision must reject any payload containing edited `content`. To change text, the caller must call `edit` first, incrementing `revision` and requiring a fresh approval.
3. **Target re-validation at execution time:** Before dispatching an agent handoff or external send, reload the target record and verify ID, name, account, and recipient still match the approved snapshot. Return `409` if anything changed.
4. **Separate definite refusal vs. unknown outcome:**
   - Maintain an explicit allowlist of **pre-commit refusal errors** (e.g., permission denied, target not found, validation error, archived thread). Only those transition `sending -> failed`.
   - Everything else (timeouts, dropped sockets, missing receipt, unhandled exception) transitions `sending -> unknown`.
5. **Stale `sending` recovery:** On read, if `state == 'sending'` and `now - updated_at > 120s`, attempt a CAS update to `unknown` (process crash recovery). Never silently reopen it as an unsent `draft`.
6. **Retry discipline:**
   - Internal targets that guarantee deduplication by `command_id` (e.g., host-owned message/task/agent dispatch) may retry from `unknown` using the **same** `operation_id` through a separate recovery path with current authorization.
   - External providers without strong idempotency keys (email, SMS, bookings, purchases) stay final on `unknown` — **never auto-retry**.
   - Editing a `failed` internal draft requires a new operation ID because the receiver may remember the old rejected ID.
7. **Privacy-preserving "Needs You" inbox:** Cross-agent pending summary returns `{id, source, state, recipient_label, created_at}` **without** message body text. Exclude user-saved drafts (`item_id IS NOT NULL`) if the inbox only tracks agent proposals.
8. **Dedupe & queue bounds:** Within one conversation, cap open drafts (Threebot uses `12`, returning `429`), deduplicate identical agent proposals, and prune settled history beyond the latest `50` per conversation.
9. **Input validation:** Validate `text` (non-empty, max `16_000` chars, no NUL/surrogate chars), emails (no CR/LF header injection, max 20 recipients, max 254 chars each), SMS (strict E.164 `^\+[1-9]\d{6,14}$`), and never trust deep links (`mailto:`, `sms:`) generated by a model — construct them in host code with strict escaping.

---

## 2. Canonical skills sync & SHA-256 manifest

**Problem solved:** Keeps each agent's installable skills in one canonical location (`.agent/skills/<slug>/` or host-managed store), projects clean copies to runtime/harness folders, and **never overwrites or deletes user-edited or unmanaged files.**

### Layout

```text
<agent-workspace>/
├── .agent/skills/                  # Canonical source (or host-assigned shared library)
│   ├── .manifest.json              # Local only — NEVER exported or synced across machines
│   └── life-management/
│       ├── SKILL.md
│       ├── references/
│       └── scripts/
└── <projection-roots>/             # e.g. harness-specific read dirs, real copies (never symlinks)

<app-dir>/skills/<slug>/            # Shared skill library assignable to multiple agents
```

### Hard validation limits (from `server/bot-skills-sync.mts`)

| Rule | Limit / check |
| --- | --- |
| Slug format | `^[a-z0-9][a-z0-9-]{0,62}$` and not Windows-reserved (`con`, `prn`, `aux`, `nul`, `com1`–`9`, `lpt1`–`9`) |
| Path segments | No empty, `.`, `..`, leading `.` (dotfiles), `.tmp`, `node_modules`, trailing dot/space, absolute paths, `\`, or `[<>:"\|?*\x00-\x1f\x7f]` |
| Max depth | `8` levels inside a skill |
| Max files | `50` per skill, `500` per agent |
| Max size | `512 KB` per file, `2 MB` per skill, `512 KB` manifest |
| File types | Reject symlinks, junctions, FIFOs, and special files at every parent segment; re-verify `(st_ino, st_dev)` after open on POSIX |
| Case collisions | Reject two relative paths that fold to the same lowercase name |

### Manifest schema (v1 / v2)

```json
{
  "version": 2,
  "projections": {
    ".agents/skills/life-management/SKILL.md": {
      "slug": "life-management",
      "targetRoot": ".agents/skills",
      "sha256": "<64-hex-lowercase>",
      "createdByHost": true,
      "source": "shared"
    }
  },
  "createdDirs": [".agents", ".agents/skills", ".agents/skills/life-management"]
}
```

- **Fail closed:** Unknown manifest `version`, unknown `source` (v2 requires `"agent" | "shared"`), invalid `sha256`, or any `createdDirs` path outside allowed projection roots immediately stops all writes. Never guess ownership.
- **Target statuses:** `synced` (matches hash), `pending` (canonical changed, target untouched), `unmanaged` (exists on disk, absent from manifest — never touch), `modified` (listed in manifest, hash drifted — user edited it, leave alone and report), `git-tracked` (never overwrite tracked files in adopted repos), `symlink` (report; require explicit user confirmation to unlink the link itself without touching its target).
- **Precedence:** An agent's own canonical skill overrides a shared skill with the same slug (`overridden_by_agent`).
- **Atomic writes + strict lock order:** Always write temp file (`wx` / `O_EXCL`) + atomic rename. Keep a single strict lock order: `agent_registry -> shared_skills_lock -> agent_skills_lock -> git_exclude_lock` (never invert).
- **Zero-permission install:** Installing or projecting a skill grants **zero** tool or account permissions (matches `mvp.md`).
- **Honest isolation:** UI must explicitly note if an external harness also loads user-global skill directories (e.g., `~/.claude/skills`) that the host does not control.

---

## 3. Encrypted Vault & domain-locked secret fill

> **Reference only (deferred per [ADR-003](../decisions/ADR-003-infrastructure.md)).** Use OS-backed `keyring` for credentials first. Revisit a custom `AES-256-GCM` vault only if key custody, rotation, and recovery requirements justify it.

**Problem solved:** Stores logins, API tokens, and contact details encrypted at rest, and lets agents use credentials **without ever seeing plaintext passwords**.

### Encryption envelope (from `server/vault.mts`)

```json
{
  "format": "agent-vault",
  "version": 1,
  "cipher": "aes-256-gcm",
  "iv": "<base64 12 bytes>",
  "tag": "<base64 16 bytes>",
  "data": "<base64 ciphertext>"
}
```

- **Key:** 32 random bytes from CSPRNG stored separately in a `0600` key file (or OS keychain on desktop later).
- **AAD:** Bind envelope format & version (`b"agent-vault:v1"`) into AES-GCM AAD so tampered envelopes fail decryption.
- **Fail closed if key is missing:** Only auto-generate a key when creating a *new* vault. If `vault.enc` exists without its key, refuse to start unlocked — never overwrite it.
- **Atomic durability:** Serialize all writes; write temp file (`0600`) -> `os.fsync()` -> `os.replace()`.
- **Sanitized errors:** Never include plaintext, partial key material, or stack details in decryption error responses.

### Item types & exposure rules

- **Logins:** `title`, `website` / `websites[]` (max 20), `username`, `password`, `hints`, `agent_can_read: bool` (default `False`).
  - When `agent_can_read == False` (normal website passwords): agents can **only** call `vault_fill_password` / `vault_fill_username`, which return `{filled, field, site, tab_id}` — never the value.
  - When `agent_can_read == True` (explicit API token): `vault_secret_file` writes it to a `0600` temp file with a 1-hour TTL; empty the temp folder on host startup.
- **Contacts:** `label`, `name`, `email(s)`, `phone(s)`, address fields, `kind` (`home|work|other`), `hints`.
- **Redaction by default:** Listing items returns `{id, title, domain, username, has_password, ...}` and strips upstream sync IDs/passwords. Reveal requires an explicit owner action.

### Strict domain matching (anti-lookalike)

When filling a login into a browser tab, verify in deterministic code:
1. Parse both saved `website` and current `page_url`; allow only `http` or `https`.
2. Strip trailing `.` and leading `www.` from saved hostname only.
3. Match **exact** host or **dot-bounded subdomain**: `page_host == domain or page_host.endswith("." + domain)`.
   - Rejects `google.com.evil.io`, `accounts-google.com`, and deceptive lookalikes.
4. **No HTTPS -> HTTP downgrade:** If `page_url` is `http://`, only match if the saved login explicitly starts with `http://`.

---

## 4. In-process MCP token broker

**Problem solved:** Eliminates static master bearer tokens sitting in agent workspace configs or MCP JSON files.

### Python interface (from `server/mcp-token-broker.mts`)

```python
@dataclass(frozen=True, slots=True)
class BrokeredToken:
    token: str            # "ap_mcp_" + secrets.token_hex(24)
    agent_id: str
    run_id: str | None
    scopes: frozenset[str]
    issued_at: float
    expires_at: float
```

Methods:
- `issue(agent_id, *, run_id=None, scopes=frozenset(), ttl_seconds=4 * 3600) -> BrokeredToken` (prune expired first; clamp `ttl_seconds >= 1`)
- `verify(raw_token: str) -> BrokeredToken | None` (use `secrets.compare_digest` if comparing stored hashes; delete if expired)
- `revoke(token: str) -> bool`
- `revoke_agent(agent_id: str) -> int` (call immediately when an agent is disabled or permissions are revoked)
- `prune() -> int`

### Host enforcement rules

- Local MCP endpoints must reject non-loopback client addresses and requests carrying proxy/forwarding headers (`X-Forwarded-For`, `CF-Connecting-IP`, etc.) unless an explicit remote auth layer is configured.
- Bind each issued token to `agent_id` + optional `run_id` + explicit capability `scopes`. Check permissions against the host policy store **on every call**, not just at token issue time (so live revocations take effect immediately).
- Register all issued tokens with the Secret Masker (Section 5) so they cannot leak into logs or model transcripts.

---

## 5. Streaming secret masking & short-lived reveal tokens

**Problem solved:** Prevents secrets from leaking in logs, chat history, SSE/WebSocket deltas, or LiveKit transcripts — even when a secret is split across two streamed chunks.

### Core pieces (from `server/secret-mask.mts` & `shared/secret-mask.mts`)

1. **Known-secret collector:** Harvest values from:
   - Vault (passwords, API keys, sync tokens)
   - Active brokered tokens
   - Environment variables matching secret names (`TOKEN|SECRET|PASSWORD|PASSWD|PASS|API_KEY|ACCESS_KEY|PRIVATE_KEY|SIGNING_KEY|AUTH_KEY|CLIENT_SECRET|CREDENTIAL(S)|COOKIE|JWT`) while **excluding** non-secret suffixes (`_FILE|_PATH|_DIR|_URL|_URI|_HOST|_PORT|_ORG|_AUD|_DOMAIN|_EMAIL|_MODE|_ENABLED|_TTL|_MS|_SECONDS|_TIMEOUT|_LIMIT|_COUNT|_MAX|_MIN|_NAME|_USER|_ID`), plus passwords embedded in URL userinfo (`scheme://user:PASS@host`).
   - Also register `urllib.parse.quote(secret, safe="")` when different from the raw secret.
   - Enforce `min_length = 8` so short words don't cause false-positive redactions.
2. **Regex pattern specs:** High-confidence patterns (PEM private keys, `ghp_`/`github_pat_`, `AKIA`/`ASIA`, `xox[baprs]-`, `sk-`, JWTs, `Bearer <token>`), supporting custom formatters that keep safe prefixes (e.g., `Bearer [REDACTED]`).
3. **Streaming ring-buffer masker:**
   - Maintain a rolling tail buffer sized to `max(longest_known_secret - 1, pattern_prefix_holdback)` (capped at `max_stream_buffer = 8192` chars).
   - Emit only the safe prefix before the holdback window after running known-secret + regex replacement; keep incomplete trailing matches buffered until the next chunk or `flush()`.
   - This guarantees a token split as `"sk-proj-abc"` + `"def123..."` is **never** emitted unmasked.
4. **Owner-only reveal tokens:**
   - Optionally replace matches with `[REDACTED:<token>]` backed by an in-memory `RevealStore` (`ttl_seconds = 10`, `max_entries = 1000`, single-use consumption, scoped to `owner_id`).
   - Never persist raw secrets inside reveal logs or audit tables.

---

## 6. Owner-locked memory, taint queue, snapshots & search

> **Reference only.** The file-based patterns below describe the source project. For this platform use [Mem0 with host-enforced access controls](system-architecture.md#memory-provider-and-deletion). Store owner locks as fields, deletion markers without deleted text and pending suggestions outside retrieval. A Markdown marker is presentation only. Enforce access before ranking, deduplication and export.

**Problem solved:** Makes long-term agent memory safe, inspectable, user-controlled, and resilient to prompt injection and concurrent edits.

> **Architecture note for Agent Platform:** Operational data (tasks, deadlines, calendar blocks, reminders, receipts) **must live in SQLite**, never in Markdown memory (per `mvp.md` & issue `#44`). Use this subsystem strictly for **preferences, context notes, learned patterns, and approved personal facts**.

### 6a. Bounded prompt snapshot & sanitization (`shared/memory-snapshot.mts`)

| Constant | Default | Purpose |
| --- | --- | --- |
| `SNAPSHOT_AGENT_LINES` / `CHARS` | `200` / `8,000` | Per-agent memory injected into system context |
| `SNAPSHOT_SHARED_LINES` / `CHARS` | `60` / `2,500` | Cross-agent shared memory injected into context |
| `FILE_MAX_CHARS` | `200,000` | Hard write cap |
| `NEAR_LIMIT_RATIO` | `0.85` | Surface a "tidy memory" hint in UI |

- Normalize line endings (`\r\n` -> `\n`), strip control & bidi override characters (`U+0000–001F` except `\n\t`, `U+007F–009F`, `U+061C`, `U+200E–200F`, `U+202A–202E`, `U+2066–2069`).
- Escape container delimiters (`<memory>`, `</memory>`, managed markers) so memory data cannot break out of its prompt frame.
- When truncated, append a factual note naming the file and instructing the agent/user to read the full store rather than silently dropping items.

### 6b. Revision-checked writes & tombstones (`server/memory.mts`)

- `revision = sha256(normalized_text).hexdigest()`
- Every save checks `expected_revision` under a per-file async lock; mismatch returns `409` with current text + revision so neither user nor agent overwrites the other silently.
- **Automated write guard:** Automated/agent writes may only **append** (cannot silently reduce line counts of existing entries) and cannot re-add any line present in `tombstones.json` (max `200` lines recently deleted by the user).
- **Secret filter on tombstone creation:** If a user deletes a line that looks like a secret or sits inside a PEM block, **drop it completely** — do not record the secret inside `tombstones.json`.
- **Write-boundary content checks:** Reject obvious secrets (private keys, API token prefixes, JWTs, `Bearer` headers), bidi/control characters, and blatant prompt-injection phrases ("ignore all previous instructions", "reveal system prompt"). Treat this as defense-in-depth, not the primary security boundary.

### 6c. Owner locks (`<!-- yours -->`) (`server/memory-guard.mts`)

Lines tagged `<!-- yours -->` belong strictly to the user. On any `actor == "agent"` write, run a 5-pass check against the previous content:
1. Exact match (duplicate-aware multiset count).
2. Same content with `<!-- yours -->` marker stripped -> violation `marker-removed`.
3. Marker still present, wording changed -> violation `modified` (best token-similarity + line-proximity match).
4. Marker stripped AND wording changed (`token_similarity >= 0.5`) -> violation `modified`.
5. Remaining unmatched locked lines -> violation `deleted`.

Support two modes:
- **`reject` (default):** Return `409 owner_lock_violation` with a line-level unified diff; leave previous content untouched.
- **`reinject`:** Keep the agent's non-locked additions while restoring tampered/deleted locked lines near their original positions.

### 6d. External-taint review queue (`PendingMemoryStore`)

Whenever a fact originates from an untrusted external source (`web`, `email`, `external-file`, `webhook`, `mcp`), **never write it directly into confirmed memory**. Enqueue a proposal instead:

- **Fields:** `id`, `agent_id`, `scope` (`agent|shared`), `note_name`, `fact` (max `2,000` chars), `source`, `source_label` (max `200`), `source_url` (`http/https` only, no userinfo/credentials, max `2,048`), `excerpt` (max `400`), `created_at`, `expires_at` (default 7 days), `status` (`pending|kept|discarded`), `resolved_at`.
- **Dedupe key:** `(agent_id, scope, note_name ?? "", fact.strip().lower())`.
- **Cap:** `max_pending = 200` (evict oldest resolved/expired first).
- **UI:** Surface a `"Keep it?"` approval banner. Only explicit user **Keep** commits the fact to memory (recording source + date). **Discard** drops it.

### 6e. Local lexical search (`server/memory-search.mts`)

Threebot's read-only block search is included for reference. Agent Platform uses Mem0.
- Split Markdown into blocks at headings, blank lines, list items, or every `40` lines (max `256 KB`/file, max `200` note files, max depth `3`).
- Fold accents (`NFKD` strip combining marks) and lowercase for multilingual matching.
- Score per block using whole-word boundaries:
  - Exact phrase hit: `+5.0`
  - Term frequency (saturated): `log1p(count) * 2.0`
  - Term in heading: `+1.5`
  - Term in filename hint: `+1.5`
  - Query coverage: `(matched_terms / total_terms) * 5.0`
- Return `path`, `heading`, 1-based `start_line`–`end_line`, bounded `400`-char snippet centered on the first matching line, `score`, and `truncated` flag (`default limit = 10`, `max = 30`).
- Reject symlinks or paths resolving outside the agent's memory root.

---

## 7. Multi-agent Rooms turn engine

**Problem solved:** Lets a user hold one structured conversation with 2–8 agents without agents talking forever, leaking private context, or blocking on slow specialists.

### Settings & bounds (from `server/rooms.mts`)

| Parameter | Default | Allowed range |
| --- | --- | --- |
| Members per room | — | `2` to `8` |
| Turn index kept | — | `200` (running/queued kept until settled) |
| Message size | — | max `20,000` chars |
| `mode` | `panel` | `panel` (parallel) \| `roundtable` (sequential + mention waves) |
| `default_responder` | `lead` | `lead` \| `everyone` \| `mentions` |
| `mention_policy` | `anywhere` | `anywhere` \| `leading` |
| `allow_cross_mentions` | `true` | bool |
| `max_waves` | `3` | `1` to `5` |
| `max_replies` | `10` | `1` to `20` |
| `member_timeout_min` | `10` | `1` to `60` |
| `turn_deadline_min` | `20` | `1` to `120` |

### Execution semantics

1. **Single active turn per room:** Additional user messages persist as `queued` and run automatically when the active turn ends; **Stop** cancels running member requests, marks queued turns `stopped`, and clears the queue.
2. **Crash safety:** On host startup, mark any leftover `running` or `queued` turn as `interrupted` — **never silently auto-resume** multi-agent side effects after a restart.
3. **Minimal bounded context:** Each agent receives the user's message plus only room history since that agent's `last_turn_at` (capped at `24` lines × `1,200` chars). Agents **never** gain access to each other's private memory or files by joining a room.
4. **Silent pass:** Returning exact `(pass)` skips publishing a room line and does not consume `max_replies` (show a subtle `"X passed"` indicator in UI).
5. **Wave routing (`roundtable`):** Rotate first speaker per turn. If a reply `@mentions` a teammate (and `allow_cross_mentions` is true), enqueue the teammate in the next wave up to `max_waves` / `max_replies` / `turn_deadline_min`. A member that exceeds `member_timeout_min` is marked `late` — its reply may display later, tagged `late`, but **never** triggers a new wave.
6. **Inline approvals:** Any permission/approval/secret request raised by a room member renders inline tagged with that agent's identity, plus a sticky "needs you" bar. Room membership **never** raises an agent's permissions.
7. **Delegation tracking:** If a member delegates to a child task, wait for the completion wake-up within `member_timeout_min` (with a 15s grace period) and attach a compact delegated-tasks card beneath the reply.
8. **LiveKit note:** If a LiveKit room is attached to a session, LiveKit transports audio/events only. The host Rooms engine owns turn state, Turn IDs, and persistence.

---

## 8. Routine fallback chains & zero-token gate scripts

**Problem solved:** Keeps background checks reliable during provider outages/rate limits and avoids burning model tokens when nothing needs attention.

### 8a. Fallback model chains (`server/routine-fallbacks.mts`, `shared/routine-advanced.mts`)

- **Normalized list:** Deduplicate by `(instance_id, model)`, exclude the routine's primary model, preserve order.
- **Bounds:** Max `6` fallback models across max `3` distinct **provider families** (group two accounts of the same provider under one family driver so a shared outage doesn't waste slots).
- **Trigger only on capacity/availability errors:** Out of quota, rate-limited, provider unreachable — **never** retry on permission denial or invalid tool arguments. Surface any model switch visibly in the run receipt.
- **Safe deletion tracking:** When syncing routines from a scheduler subscription, only prune fallback records when a task present in one *authoritative* snapshot disappears in the next snapshot on the same connection. First snapshot after restart/reconnect only seeds known IDs.
- **Rollback on write failure:** If persisting the fallback list fails, restore the in-memory state and return `500` without leaking filesystem paths.

### 8b. Zero-token gate scripts (`server/routine-gate-test.mts`)

Run a lightweight deterministic check *before* waking the LLM for scheduled triggers:
- **Exit `0`:** Run the routine (wake model).
- **Non-zero exit:** Skip run at **0 tokens** and record `skipped_by_gate`.
- **Timeout / spawn error:** **Fail closed** — record error, reschedule, do **not** wake the model.
- **Manual "Run now"** bypasses the gate.
- **Security & hygiene rules:**
  - `stdin = DEVNULL`.
  - Run in a host-chosen working directory (never caller-supplied).
  - Strip host secrets from subprocess env (`^(HOST_|VAULT_|AUTH_|TOKEN_|SECRET_|API_|VAPID_|CF_ACCESS_)` and any brokered tokens).
  - Hard timeouts: `60s` for scheduled runs, `30s` for UI "Test gate" runs.
  - Process-tree cleanup on timeout (`start_new_session=True` + `os.killpg(pid, SIGKILL)` on POSIX; `taskkill /T /F` + bounded sweep on Windows).
  - Cap stdout/stderr at `8 KB` each, **keeping an overlap buffer** (`1 KB`–`64 KB`) so secrets straddling the truncation boundary are masked *before* cutting, and trim partial trailing UTF-8 bytes so output never ends in `U+FFFD`.
  - **Prefer Python deterministic checks first** (e.g., checking SQLite/calendar changes with zero shell spawning) and only expose shell gate scripts where explicitly authorized and sandboxed.

---

## 9. What NOT to copy from Threebot

These choices in Threebot **directly conflict** with our [accepted vision](../01-foundation/vision.md) and [MVP guide](../01-foundation/mvp.md). Do not adopt them:

| Threebot design | Why we reject it | Our requirement |
| --- | --- | --- |
| Built strictly on **T3 Code** (`t3 serve`) | Couples threads, subagents, browser, and scheduler to an external coding-agent runtime | Host runs standalone in Python + SQLite with replaceable adapters |
| **Autonomous by default** (agents send/post/delete/merge without asking) | Unsafe for personal life, money, email, and calendar | Draft/ask by default; opt-in autonomy per capability |
| **"Always Ask" enforced via prompt text** (`SECURITY.md`) | Prompt injection can bypass instruction-only rules | Deterministic permission gate enforced in code at execution time |
| **Relayed cross-agent permission** ("requests from other Bots carry your permission") | One compromised agent can escalate across every other agent | Least-privilege explicit scopes; external/sibling messages cannot expand authority |
| **Markdown-only storage for structured state** (or JSON boards without relational invariants) | Weak concurrency, time zone handling, and duplicate-reminder protection | SQLite owns tasks, calendar links, reminders, versions, and receipts |
| **No real-time voice transport** | Doesn't cover LiveKit rooms, interruption vs. cancellation | LiveKit acts as an optional session adapter; closing a call keeps jobs alive |

---

## 10. Frontend & UX notes (for Step 4+)

Once our Python API (`REST + SSE/WebSocket`) is stable, we can either borrow ideas or selectively adapt MIT-licensed components from `reference/threebot/web/`:
- **Needs You inbox** + inline approval / question / secret cards with `Always` / `Never` scope actions (wired to our real host policy engine, not prompt text).
- **Factual activity line** during runs (current tool/step, elapsed time, folded repeats, honest `offline` / `catching-up` states — no fake rotating filler text).
- **Context meter** and clear **draft / saved / blocked / uncertain** badges on every action.
- **Memory & Instructions tabs** with live snapshot-budget bars (`85%` warning) and `"Keep it?"` external-taint banner.
- **Skills Library view** showing status badges (`synced`, `modified`, `unmanaged`, `symlink`), workflow readiness (available / draft-only / blocked), and honest global-skill warning.

---

## 11. Implementation order & validation checklist

Map directly to the [MVP build order](../01-foundation/mvp.md#build-order):

| Step | Patterns to include | Minimum passing tests |
| --- | --- | --- |
| **Step 1** | #1 (core CAS claim + refusal vs. unknown inside the single `operations` table) | Double-`send` with same revision yields one write + one `409`; timeout leaves `unknown`; editing `failed` rotates `operation_id`; editing `send` body rejected. |
| **Step 2** | #2 (canonical skills + SHA-256 manifest) + memory lifecycle rules (per [ADR-002](../decisions/ADR-002-mem0.md); file-based #6a–6c are reference only) | User-edited projected copy reported `modified` and untouched; symlink/traversal rejected; automated writes cannot change owner-locked rows or revive deleted records. Deletion markers contain no text. |
| **Step 3** | #8 (Python-only eligibility gate for MVP + fallback chains; shell gates deferred) | Gate returning ineligible skips at 0 tokens; gate error fails closed; partial snapshot never deletes fallback chains. |
| **Step 4** | #6d (taint queue pattern inside host SQLite) + #5 (basic log/UI masking; reveal tokens deferred) + UI badges | Web/email fact lands in `pending` (not confirmed memory) until Keep; `mailto:` link escapes headers; secret split across two streamed chunks never emits plaintext. |
| **Step 5** | #5 (streaming masker on LiveKit/SSE transcripts) | Interrupting voice stops speech without replaying or cancelling already-committed action; ending room preserves scheduled reminders. |
| **Step 6** | #4 (MCP token broker) + #7 (Rooms engine, optional; Mem0 handles semantic search) | Revoking agent token fails next MCP call immediately; Room `roundtable` obeys `max_waves`/`max_replies`; late member opens no wave; restart marks active turn `interrupted`. |
| **Deferred** | #3 (Custom Vault + domain-locked browser fill) | Use `keyring` first per ADR-003. If built later: `google.com.evil.io` and `http://` downgrade rejected; missing key locks vault; `agent_can_read=False` never returns plaintext. |

## References

- Local reference clone: `reference/threebot` (`swk-tools/threebot` `v0.1.64`, MIT License)
  - `server/reviewed-actions.mts`, `shared/reviewed-actions.mts`
  - `server/bot-skills-sync.mts`
  - `server/vault.mts`
  - `server/mcp-token-broker.mts`
  - `server/secret-mask.mts`, `shared/secret-mask.mts`
  - `server/memory.mts`, `server/memory-guard.mts`, `server/memory-search.mts`, `shared/memory-snapshot.mts`
  - `server/rooms.mts`, `docs/architecture.md`
  - `server/routine-fallbacks.mts`, `server/routine-gate-test.mts`, `shared/routine-advanced.mts`
  - `SECURITY.md` (explicitly documents the choices we reject)
- Agent Platform docs: [MVP guide](../01-foundation/mvp.md) · [Project vision](../01-foundation/vision.md) · [Life Agent blueprint](../../agents/life-agent/README.md)
