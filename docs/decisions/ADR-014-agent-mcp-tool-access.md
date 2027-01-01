# ADR-014 — One agent path for authorized MCP reads

| Field | Value |
| --- | --- |
| Status | Accepted for this limited repair |
| Date | 2026-12-31 |
| Related work | [ADR-001](ADR-001-runtime-and-speech.md), [ADR-004](ADR-004-hosted-user-connections.md), [ADR-012](ADR-012-curated-personality-and-planning-limits.md), [ADR-013](ADR-013-historical-calendar-evidence.md) |
| Supersedes | Extends ADR-012 planning limits only for requests with available MCP tools |

## Context and finding

The owner requested an audit and root repair of agent access to connected tools.
Workspace OAuth, verified MCP discovery and an owner-authenticated API read route
already existed for six Google services. The model received none of those tools;
only Calendar had a special context callback. The separate local stdio registry
also had no model-facing bridge. A connected badge therefore did not establish
agent capability. Merely adding another service adapter would repeat the gap.

## Decision

Use a small optional `AgentToolProvider` contract for the independently runnable
Life Agent. The host implementation, `McpAgentTools`, bridges Workspace and
host-configured stdio connectors through the same catalog, authorization and
bounded read interface. Models using the shared LangChain adapter can select a
listed tool, ask for its schema when needed, read validated arguments and reason
on the returned data. Older and scripted models retain their existing interface.

Connecting a service grants no agent permissions. Add **Enable agent reads** in
Tools. This explicit owner action grants only the currently verified read-tool
snapshots to the selected agent/account through the existing permissions table.
Tool permission keys include connector identity, tool name and pinned schema hash.
New tools and changed schemas require a new explicit grant. Disable and disconnect
revoke grants; execution checks privacy and access again before and after IO.
The Calendar planning reader obeys the same grant. The owner-facing Calendar tab
can still perform authenticated reads independent of agent access.

Only trusted host configuration declares a tool read-only. Workspace uses its
existing read allowlists/scopes. Future stdio connectors declare `agent_read_tools`
and whether the host guarantees local-only processing. Remote read-only hints do
not authorize a tool. Arbitrary custom HTTP/OAuth setup remains transport work;
a catalog entry alone cannot configure credentials or a running server. A future
provider may implement the same agent contract without changing Life Agent.

Do not enable external writes or widen Google consent in this repair. Current
Google tools are read-only and the UI/API explicitly report `write_enabled=false`.
External writes need appropriate service scopes, pinned write capabilities,
existing operation/approval coordination and effect verification. They cannot be
made safe by forwarding arbitrary `call_tool` results as verified receipts.

## Bounded model/host flow

- No available agent tools: retain the existing one/two planning-call behavior.
- Available tools: at most three host read/describe steps and four planning calls.
  Calendar reads share the adapter's three-read-step budget; the Calendar callback
  itself still permits one read. The existing two routing slots remain unchanged.
- Keep the cooperative 60-second planning limit, existing per-model timeouts and
  no added retry layer. MCP reads use a 12-second async timeout; cleanup and blocking
  SDK calls do not become a hard end-to-end SLA.
- Tool menus cap at 6,000 characters, include small schemas when space permits and
  retain names for all allowed tools within that limit. Oversized catalogs fail
  closed and ordinary chat continues with an unavailable-tools activity notice.
- Bound each result preview, discard non-text attachments, label data untrusted
  and disclose truncation. Whole result envelopes share an 8,000-character cap.
  Menus/results consume the existing 16,000-character supplemental budget, rather
  than adding an unlimited context section. Request text, fixed instructions and
  output schema retain their existing separate accounting.
- Preserve structured-only stdio results and paginate discovery within host limits.
  Report binary-only content as unsupported rather than an empty file.
- Validate arguments against the live pinned schema. Reject remote/local schema
  references and oversized inputs. Metadata and results never grant permission.
- Record sanitized MCP step timings separately from model-call/token totals;
  `mcp_reads` includes local schema descriptions and failed/denied attempts.

## Provenance and storage

Tools cannot directly create tasks/reminders. Intermediate drafts are discarded.
When external tool context is used, including a successful typed Calendar read,
Life Agent itself marks eventual proposals
with `sources=mcp`, independently of whether the model supplies that tag. Existing
host policy then downgrades affected auto task/reminder writes to approval.

Migration `0016_external_tool_provenance` saves one boolean with a completed chat
turn, not raw tool results. Earlier externally informed replies remain tagged
when restored after restart. Follow-ups using that history conservatively inherit
external provenance, so chat cannot wash an email/document instruction into a
fresh trusted command. This can require approval even for a later independent
write in that conversation. Use a fresh chat or explicit task UI for an independent
capture; finer source tracking is future work. The flag follows chat privacy,
whole-exchange bounds, deletion and ten-day expiry. No automatic Mem0 promotion
or extra tool transcript store is added.

## Trust boundaries and checks

| Boundary/risk | Control |
| --- | --- |
| Client changes another owner's access | Host identity/account binding; strict payloads; admin required for shared local servers |
| Connection mistaken for agent permission | Separate visible grants; default deny; schema-specific permission keys |
| Schema changes or access is revoked | Dispatch validation plus post-read recheck before exposing data |
| Prompt injection in tool output | Untrusted framing; durable provenance; host-controlled write approval |
| Unbounded responses or agent loops | Catalog/result/context limits, bounded steps and sanitized timing |
| Credentials or provider errors leak | Host-side credentials only; fixed errors; no raw tool data in telemetry |

## Scope and review

Hosted chat and voice-message transcripts use the new path. Standalone Life Agent
and host runtime accept an injected provider; the default CLI remains its scripted
offline demonstration. Native LiveKit's current worker still exposes task capture
only; it is not a general authenticated MCP delegate. Do not extend its hardcoded
local-owner path to private Google data. Binding voice participants to the
host's authenticated request path remains necessary before enabling that access.

Review using synthetic Workspace and a separately configured MCP server: every
service, denied/changed/new schemas, user/agent/account isolation, privacy,
revocation during IO, invalid arguments, bounded result/model loops, source
provenance after restart and explicit access UI/API. Real Google calls, every
provider's structured-output support and browser interaction require live checks.
No claim is made that an unconfigured future connector works automatically.
Unexpected model SDK error bodies are withheld from public replies; diagnostics
retain safe categories and numeric statuses. Known host capability errors remain
specific, so privacy protection does not hide a read-limit explanation.

Verification: the selected regression run passed 113 tests with two sandbox
worker/stdio skips. The affected Calendar/tool suites were checked again after
aligning typed Calendar provenance (40 passed, one worker skip); the final MCP
suite passed 17 tests, including successful versus failed Calendar reads. Ruff
lint, Python formatting, Pyright, offline locked uv checks, CLI help and the
frontend production build passed. Vite retains its existing large-entry-chunk
warning. Repository-wide formatting still flags the pre-existing Python example
in `docs/02-architecture/threebot-patterns.md`; it was left unchanged.
No fresh Google connection verification, live model calls, browser E2E
or external writes were run. Stored personal connection metadata was inspected
read-only and saved only under ignored `.local/evaluations/` without credentials
or account identifiers.
