# ADR-006 — Share verified skill packages and isolate routing per user

| Field | Value |
| --- | --- |
| Status | Accepted |
| Date | 2026-12-27 |
| Related issue | [#28 — Skill packaging](https://github.com/avinashboruah/agent-platform/issues/28), [#65 — Life Agent workflows](https://github.com/avinashboruah/agent-platform/issues/65) |
| Supersedes or superseded by | None |

## Context

The host already has strict skill manifest validation (`skill.json`, `capabilities.json`, SHA-256 allowlist) and a hardened loader that enforces zero tool permissions and disables helper scripts. However, installed skills are currently held only in memory, never reach the task model, and have no install or per-user enable/disable UX.

We need a design that works simply for one person running locally today and scales cleanly to multiple users on a hosted server later — without duplicating skill files, leaking one user's enabled skills into another user's prompt, or adding unnecessary local model infrastructure before skill count justifies it.

## Options and evidence

| Record | Status | Issue |
| --- | --- | --- |
| **Gemini Decision 2** (`v1beta/decisions`, live tested 2026-12-27) | `10/10` skill routing (`0.70–0.99`), `9/10` explicit save-intent (`0.95–0.99` commands, `0.01–0.03` non-commands, `0.49` mixed), `348 ms` avg, `0 MB` local RAM/disk, `$0` output tokens, works on existing `GOOGLE_API_KEY` free tier | Cloud call (blocked in `local_only`); free tier allows Google product improvement per AI Studio terms; paid tier `$0.10 / 1M` input tokens. |
| **Laya** (`laya==0.7.0`, local CPU tested 2026-12-27) | `10/10` skill routing; `7/10` explicit save-intent (`0.01` miss on `"Add buy milk"` with `multilingual`; improved with `english` + `choice >= 0.70`) | `5.7 GB` RAM dual / `2.77 GB` RAM single English checkpoint, `854–1,365 ms` CPU, `transformers==5.27.1` conflicts with `tools/speech-worker` (`transformers<5`). |
| Inject every enabled `SKILL.md` into every prompt | Zero routing logic | Wastes tokens, slows responses, and degrades quality once users have many skills. |
| **Shared read-only packages + per-user enable state + replaceable `SkillRouter` (`Gemini Decision 2` when `cloud_allowed`, LLM menu fallback, optional `Laya` later)** | One verified copy serves all users; one fast `348 ms` call handles **both** skill routing and explicit save-intent gating; zero extra RAM/dependencies | Requires strict `local_only` cloud guard and deterministic host verification before loading `SKILL.md` or saving tasks. |

## Decision

Adopt **shared read-only skill packages**, **per-user enablement**, and **progressive-disclosure routing behind a replaceable `SkillRouter` interface**:

1. **Package storage (shared, read-only):** Store verified curated skill folders (`skill.json`, `capabilities.json`, `SKILL.md`) once on disk (`.local/skills/` locally; one shared read-only directory when hosted), validated by `loader.py` and pinned by SHA-256. Future private user-uploaded skills will be scoped under `(tenant_id, user_id)`.
2. **Enablement state (per user):** Persist which skills are enabled for each `(tenant_id, user_id, agent_id, skill_id)` in `host.db`. Enabling, disabling, or removing a skill for one user never affects another user and never modifies saved tasks, reminders, or calendar records.
3. **Progressive disclosure via `SkillRouter`:**
   - Put routing behind a small stateless interface: `select_skill(text, enabled_skills) -> skill_id | None`.
   - Pass only the current user's enabled skills (`id` + 1-line description) into the router.
   - Start with **`Gemini Decision 2`** (`gemini-decision-2`, gated strictly by `privacy_policy == "cloud_allowed"` and existing `GOOGLE_API_KEY`) to handle **both** skill routing (`choice`) and explicit save-intent gating (`noul >= 0.70`) in one ~350 ms call. Fall back cleanly to the LLM menu router or `None` when offline / `local_only`.
   - Keep **Laya** as the preferred future optional *local* `SkillRouter` when running `local_only` at scale (10+ skills) in its own isolated environment (avoids the `transformers 5` conflict with `tools/speech-worker`). **Kev** remains an option for GPU-hosted routing.
4. **Host authority & safety boundaries:**
   - Before loading `SKILL.md`, the host independently verifies that the chosen `skill_id` is installed and enabled for the calling `(tenant_id, user_id, agent_id)`.
   - Loaded `SKILL.md` content is fenced as workflow guidance only — it cannot grant tool permissions, read private memory, bypass `local_only`, skip approvals, or execute scripts.
   - Executable helper scripts remain disabled until real sandboxing is approved and tested.
   - All actions still pass through the single host executor (`executor.py`).

## Consequences

- **Benefits:** Works immediately with zero extra model downloads or background workers; scales cleanly from solo laptop use to multi-user hosting; one shared package directory and stateless router serve all users without mixing user data; disabling/removing a skill takes effect on the very next message.
- **Costs / risks:** LLM menu routing adds a second model call only when a skill is actually selected. Router thresholds (when `Laya` is added later) will need evaluation so false positives do not trigger unnecessary skill loads.
- **Affected boundaries:** `agent_platform/host/skills/`, `agent_platform/host/storage/`, `agent_platform/agents/life_agent/`, `agent_platform/host/api/`, and `frontend/src/components/SkillsView.tsx`.
- **Rollback:** Disabling all skills or removing the router returns Life Agent to single-call native task handling with zero data loss.

## Review

Implementation note (2026-12-31): the trusted loader validates the source package;
the host persists its non-executable manifest/capability/guidance snapshot in
`skill_packages`. This supplies one catalog across restart and installation paths,
without rereading mutable source files. Administrator pins remain required;
per-user enablement remains separate. Helpers and automatic tool grants stay
disabled. See [verification steps](../08-engineering/memory-and-skill-verification.md).

Accepted by the project owner on 2026-12-27. Revisit when the curated catalog grows past ~10 skills, when adding automatic model-tier routing, or if sandboxed executable skill helpers are proposed.
