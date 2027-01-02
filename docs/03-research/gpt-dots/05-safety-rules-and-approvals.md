# 05 — Safety, Custom Rules, Approvals & Risks

Back to [index](README.md).

## Multi-layer control model

Because a dot runs in the background with connected tools and its own computer, OpenAI layers several safety checks around it:

### 1. Shared permissions, 1Password & app connections
- **Documented:** Dots reuse your ChatGPT / ChatGPT Work / Codex plugin connections. You can revoke any app at any time from the Plugins tab or workspace capability settings.
- **Documented (Dec 22, 2026 — ChatGPT Work & Business):** **1Password integration** lets dots prompt secure logins without exposing raw passwords to the model.
- **Documented (Business/Enterprise):** Workspace admins get role-based access control (RBAC), toggles for local computer/browser access, messaging controls, data residency / EKM (excluding certain restricted compliance environments), and audit logs via the **Compliance API**.

### 2. Custom Rules
- **Documented:** Plain-English standing rules telling your dot what it may do independently, what needs your OK, and what it must never do (for example: *"never send external emails"*).
- **Documented / Reported:** Action levels generally fall into four buckets:
  1. **Take action without asking**
  2. **Take action when you say so**
  3. **Ask before taking action**
  4. **Hand off to you** (for sensitive steps like passwords, bank/payment actions, or CAPTCHAs)
- **Documented (critical limit):** Custom rules **cannot override** core platform safety requirements or mandatory app permissions.

### 3. Auto-review
- **Documented:** Before a consequential action (sending data, modifying accounts, external messages, financial actions), an automated safety layer (**Auto-review**) checks the planned steps against your instructions, custom rules, and safety baselines.
- It decides whether the action can proceed, must wait for your explicit approval, or must be handed off to you manually.

### 4. Live intervention controls
- **Documented:**
  - **Pause / resume** your dot at any time
  - **Take over / return control** on its cloud browser/computer
  - **Revoke** connected apps
  - **Delete** the dot entirely (erases its cloud context and memories; external files remain where they were saved)

## Known security risks (even with all those layers)

| Risk | Plain-language explanation | Evidence |
| --- | --- | --- |
| **Indirect prompt injection** | Because a dot reads untrusted emails (`@dotmail`), webpages, and documents, a hidden instruction inside someone else's email or webpage can try to trick the dot into leaking private data or breaking Custom Rules. OpenAI trains models to resist this, but it is **not** solved completely. | Documented (OpenAI docs acknowledge defense training) + Reported (`cyera.com`, `openai.com` safety notes) |
| **"Shadow egress" via `@dotmail`** | Giving an AI its own email address (`handle@workspace.dotmail.com`) can let outbound replies bypass traditional company DLP / email security gateways unless monitored at the workspace level. | Reported (`alekseialeinikov.com`, `cyera.com`) |
| **Rules are instructions, not hard walls** | A plain-English Custom Rule relies on model compliance (and Auto-review). Unlike deterministic host code, an LLM can still misread or be socially engineered around soft rules. | Reported (`medium.com`) + Inferred |
| **Approval fatigue** | When an autonomous agent pauses frequently to ask for confirmation, users start clicking "Approve" without carefully reading the details. | Reported (`medium.com`) |
| **Orphaned background work** | Pausing a dot or disconnecting one tool may not instantaneously clear every already-queued sub-step or residual context — users still need to inspect the Activity View. | Reported (`alekseialeinikov.com`) |
| **Zero Data Retention (ZDR) gaps** | Strict ZDR is generally unavailable for certain local-computer execution tasks. | Documented |

## What this means for Agent Platform

**Our host-enforced permission model is stricter and more deterministic than plain-English rules:**
- In Agent Platform, permissions (`allow_auto` / `needs_approval` / `deny`) are checked in **deterministic Python code** before any write executes, **not** just in a prompt.
- External/untrusted content (`mcp`, `calendar`, etc.) is tracked with source provenance and automatically downgraded to `needs_approval` for writes.
- Every write leaves a verified read-back **receipt**.
- **Keep this advantage!** Do **not** replace deterministic code checks with prompt-only "Custom Rules" or let an LLM Auto-reviewer override denied permissions.
