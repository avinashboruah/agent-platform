# ADR-004 — Store hosted tool connections per user

| Field | Value |
| --- | --- |
| Status | Accepted |
| Date | 2026-12-26 |
| Related issue | [#56 — Define credentials and secrets management](https://github.com/avinashboruah/agent-platform/issues/56) |
| Supersedes or superseded by | Supersedes the local-keyring-only choice in ADR-003 for hosted deployments; local mode keeps keyring. |

## Context

The current Google Calendar helper saves one OAuth token in the machine keyring or a local file. The hosted API uses that same token after authenticating any app user. This works for one developer account, but it cannot safely serve multiple customers.

Users connect external tools from the **Tools** tab. Each hosted user's Google Calendar connection must stay attached to that user's account. The Calendar view and agent use the connection through host-controlled tool calls.

## Options and evidence

| Option | Benefit | Limit |
| --- | --- | --- |
| One shared provider token | Simple local demo | All app users act through one Google account; leaks data and mixes ownership. |
| Per-user OAuth tokens in the hosted service | Supports a consumer product and lets each user grant and revoke their own access. | The host becomes responsible for token encryption, isolation, revocation, rotation, recovery and audit redaction. |
| Store tokens only on each user's device | Keeps hosted servers away from provider tokens. | Does not support a hosted service operating for users when their devices are offline. |

## Decision

For hosted deployments, create one shared Google account connection per Agent Platform user. Start and manage connections in the **Tools** tab. Store the connection owner, provider account reference, granted scopes and encrypted refresh token in a host-controlled credential store. Resolve credentials only inside the authorized provider adapter. Never use a developer's local token for hosted requests.

Use [Google's web-server OAuth flow](https://developers.google.com/identity/protocols/oauth2/web-server). Bind the authorization response to the initiating signed-in user with a one-time state value. Keep OAuth client secrets in the deployment secret manager and provider tokens encrypted at rest using a deployment-managed key service. The cloud provider and concrete key service remain open until deployment infrastructure is selected.

Calendar reads and writes use the authenticated user's connection. Calendar writes still pass through host permission checks, action-specific approval, the operation ledger and one executor. A user-provided `confirmed` flag alone is not approval. Disconnect revokes the provider grant when possible, removes the stored token and invalidates cached credentials.

The local standalone mode may use that user's OS keyring. It must not share local credentials across hosted users. The current JSON-file fallback is not encrypted; remove it or replace it with encrypted local storage before relying on it for real accounts. File mode `0600` controls who can read the file, but does not encrypt its contents.

Request the narrowest Google scopes needed for the enabled features. Scope selection and Google OAuth verification are release gates, not reasons to store broader credentials. A missing, revoked or unavailable connection must produce a clear unavailable/reconnect state; it must never appear as an empty calendar.

## Shared Workspace connection implementation

The owner accepted sharing Google sign-in while retaining separate service cards. `host/connections/service.py` owns OAuth state, encrypted credentials and account isolation. `contracts.py` defines provider boundaries; `google_oauth.py` owns Google-specific sign-in. The legacy credential namespace `google-calendar` remains internal so existing tokens can still decrypt; it no longer restricts that account to one service.

`workspace_catalog.py` defines endpoints, read scopes and allowed tools for Calendar, Gmail, Drive, Docs, Sheets and Tasks. `connections/workspace.py` coordinates independent per-user enablement. `host/mcp/workspace.py` uses the official MCP SDK for remote transport, discovery, schema pinning, validation, deadlines and cleanup. Separate adapter implementations are not required for each service. Calendar alone has a presentation adapter to translate day requests and event results for the calendar view.

Each card requests its service's read scopes plus previously granted scopes, preserving existing consent. Pending service selection, requested scopes, account version and PKCE verifier are encrypted together and bound to the initiating session. Adding a service cannot silently change the linked Google account. Concurrent or stale sign-ins fail safely. Existing Calendar connections migrate to enabled but unverified; no card is marked connected until MCP discovery succeeds. Discovery is not proof that every provider action will succeed.

Disconnecting one card disables it locally and clears its bindings without revoking the shared account. The separate **Disconnect Google account** control revokes the Google grant and disables all cards. Old callbacks cannot restore a revoked grant. Direct API clients for the standalone Calendar CLI remain separate; the hosted Calendar route now reads through Workspace MCP.

The initial rollout intentionally permits read operations only, through Google's limited `/mcp/v1self` endpoints. Approval-protected data may be omitted, which is stated in Tools and Calendar. The host rejects writes regardless of tools advertised by the server. Full `/mcp/v1` tools require Google form elicitation integrated with host approvals, cancellation, the operation ledger and reconciliation. No form is automatically accepted. Agent workflow exposure of the additional read tools remains a separate runtime integration; connecting a card does not automatically give the model those tools.

API-key and other authentication methods may use separate adapters and reuse credential storage where appropriate. They must not pretend to be OAuth.

References: [official Workspace toolsets](https://developers.google.com/workspace/guides/mcp-server-tools), [Google approval protocol](https://developers.google.com/workspace/guides/mcp-elicitation).

## Consequences

- The Tools tab needs per-user connect, status and disconnect controls. It should show the connected account and explain the requested access.
- Hosted token storage needs tenant/user scoping, encryption, key rotation, deletion, audit redaction, backup protection and recovery tests.
- Provider API calls need action-specific authorization, conditional updates and retry reconciliation. Calendar access must not bypass the host operation ledger.
- The current shared-token API routes are local-demo behavior and must be replaced before multi-user production.
- We can implement and test this boundary before choosing a cloud vendor by using a credential-store interface and a fake key service.

## Review

Accepted by the project owner on 2026-12-26. Revisit this decision if the product becomes device-only, a provider changes its OAuth requirements, or the chosen hosting platform cannot supply isolated encryption keys and reliable revocation.
