# MCP agent wiring and verification

Status: shared read path implemented December 31, 2026. See
[ADR-014](../decisions/ADR-014-agent-mcp-tool-access.md) for limits and trust rules.

## What was missing

Connection/discovery and authenticated API reads were available, but the model
could not select those tools. Calendar alone had a direct planning callback.
The repair connects the existing transports through an optional agent interface;
adding a new per-service Python wrapper is not the default.

| Capability | Connection implementation | Agent path now | Remaining requirement |
| --- | --- | --- | --- |
| Google Calendar | Shared Workspace OAuth/MCP | Generic reads and typed planning read | Enabled connection, verified tools, explicit agent read grant |
| Gmail | Same | Generic reads | Same |
| Drive | Same | Generic search/read | Same |
| Docs | Same | Generic reads | Same |
| Sheets | Same | Generic reads | Same |
| Google Tasks | Same | Generic reads | Same |
| Local Notes card | Local stdio registry | Same gateway when configured | Actual server, trusted declared reads, admin provisioning/grant |
| Future stdio MCP | Existing SDK registry | Same optional provider | Registered server parameters, discovered schemas, host read classification/grant |
| Future custom remote HTTP/OAuth | No general custom URL setup UI | Provider contract is reusable | Implement/configure transport and owner-scoped authentication first |
| External MCP writes | Current Google scopes do not permit them | Explicitly unavailable | Write scopes/capabilities, executor integration and verified effects |
| Native live conversation | Existing task-capture worker | No general MCP bridge | Authenticated participant-to-host delegation |

A connected badge, a catalog entry and agent permission are separate facts.
Scripted/offline models do not gain semantic tool selection merely by connecting
a service. The Tools details warn when the selected model lacks this interface.

## Use it

1. Restart the backend so the normal startup migration runs. No new package is
   required. Existing pre-upgrade backups apply.
2. Open **Tools**, connect/verify the desired Google service, then open its details.
3. Select **Enable agent reads**. This grants the currently verified read tools to
   Life Agent for your account. Use a cloud-permitted request for Google tools.
4. Choose a configured model using the shared chat adapter, rather than the offline
   scripted test model.
5. Ask a real read-only question such as “Find my resume in Drive and summarize it.”
   If there are several files, the agent should ask or use supported evidence to
   choose. It must not invent file contents or successful reads.
6. Disable agent reads and repeat. Access should be unavailable while the service
   can remain connected. Disconnecting also revokes the agent grants.

Older Calendar planning connections also need the explicit agent read grant.
Historical Calendar metadata remains historical and cannot bypass a denial.
External tool context in a saved conversation can cause subsequent chat writes
in that conversation to require approval; this is conservative provenance, not
an extra permission to execute tool instructions.

## Synthetic verification

```sh
uv run --locked pytest -q agent_platform/tests/integration/test_agent_mcp_tools.py
uv run --locked pytest -q agent_platform/tests/integration/test_mcp_boundary.py
uv run --locked ruff check .
uv run --locked pyright
cd frontend
npm run build
```

Tests use temporary databases and fake services, never personal Google data.
The real stdio transport test explicitly skips when the sandbox denies subprocess
or asyncio worker wakeups. Live provider decisions, fresh remote reads and browser
clicks are separate checks; passing fakes does not prove those work.

To add a future server, configure its transport on the host, declare the trusted
read tools in its `McpConnectorSpec`, discover/pin schemas and grant agent access.
A host-configured stdio server can use the same Connect endpoint in Tools; it
requires an administrator and never accepts a command supplied by the model.
A local-only declaration is a host guarantee, not something to infer from stdio
or accept from the server's own annotation. Unknown/mutating tools stay unavailable.
