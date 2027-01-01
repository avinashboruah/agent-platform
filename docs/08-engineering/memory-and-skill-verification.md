# Verify memory, installed skills and connections

Status: fixes implemented on December 31, 2026. Local SDK/storage checks use
synthetic records. Live embeddings and fresh Google service reads remain separate.

## Memory changes

- Mem0 lookups include the owning user and tenant. Searches also filter by the
  host-approved memory IDs before ranking. Sharing remains controlled by the host.
- Host identity and timestamps use separate metadata keys so Mem0's promoted
  fields cannot replace them. Updates use Mem0's update operation; saved results
  are checked before the host reports success.
- Recall receives the request's privacy policy. Local-only requests cannot run a
  cloud search or reuse a cloud recall cache. Cloud-backed confirmation, edits and
  sharing changes also need explicit cloud permission. Local metadata can still
  be viewed, and forgetting denies recall through the host deletion journal.
- Expired suggestions are rejected before a backend write. One service lock
  serializes confirmations, revisions, sharing and cache changes within the
  current single-worker deployment.
- Memory API work runs in the thread pool, including metadata reads that may
  wait for the memory lock. Slow embeddings must not hold up the API event loop.
- The API reports the actual selected backend. A fallback to fake memory cannot
  label itself Mem0. Fake mode restores its test index from host metadata after a
  restart; it remains a development/test backend, not semantic Mem0 verification.
- Shutdown closes the memory backend and local storage/provider clients.

Use the Memory tab to save a fact. Chat recall is connected; automatically saving
facts from ordinary conversation is not part of this repair. Forgetting a memory
does not redact old conversations, profiles, tasks or receipts; those have their
own decisions and lifecycles.

## Skill changes

The trust-checking loader validates packages. The same persistent catalog now
owns installed guidance, per-user enablement and what reaches the agent. The
administrator install endpoint persists a verified snapshot of the manifest,
capabilities and entry guidance in `host.db`; it grants no tool permissions and
runs no helper scripts. Editing the original source folder does not change the
installed snapshot.

Migration `0012_skill_packages` stores these shared snapshots. Normal backend
startup creates a pre-upgrade backup and applies the migration. Restart the
backend after updating the code.

Install, assign, update, disable and remove routes use this catalog. Updates still
need a trusted matching package; an invalid update keeps the previous snapshot.
Removing a package disables its grants, so reinstalling it does not reactivate
old enablement. Task/reminder records are preserved. Bundled skills can be
disabled; their packages are updated with the application.

External packages still require an administrator pin. Set
`AGENT_PLATFORM_SKILL_ALLOWLIST_JSON` in the server environment to a JSON array of
`TrustEntry` objects with `skill_id`, `version`, `package_sha256` and `source`.
The default is an empty list. The hash must match the reviewed package using the
existing `compute_package_sha256(_collect_safe_files(path))` helper. HTTP clients
cannot add their own trust pins. Pin changes take effect on backend restart.
The current admin install API remains the entry point; a download storefront is
not added by this repair.

## Automated checks

Keep your existing uv extras enabled. Run in the current project environment:

```sh
uv run --no-sync pytest -q \
  agent_platform/tests/integration/test_memory_skill_repairs.py \
  agent_platform/tests/integration/test_memory_isolation.py \
  agent_platform/tests/unit/test_mem0_backend.py \
  agent_platform/tests/unit/test_workspace_mcp.py
```

The real Mem0/Qdrant test replaces only embedding/model factories, persists real
vectors, closes the backend and opens a fresh one. It checks recall, identity,
revision and deletion without provider calls. Install the optional `memory` extra
using your normal uv setup command if needed; otherwise that test is skipped.

The health/responsiveness test and real stdio MCP check require asyncio worker
wakeups. They explicitly skip when a sandbox denies the relevant socket writes,
rather than hanging. A skip is not live acceptance; run them on the laptop.

## Real-use checks

With memory dependencies and credentials configured, start your usual backend
command with `--memory mem0 --allow-cloud`. Check `/api/meta` while signed in:
`memory_mode` must be `mem0`. This indicates the selected backend, not proof of a
successful embedding operation. Saving a synthetic fact exercises the backend.
Cloud embeddings disclose text to the configured provider, so keep the trial
synthetic.

1. Save a synthetic preference in Memory, recall it in a new request, restart the
   backend and recall again. Revise and forget it, then confirm it stops returning.
2. Test a local-only host/privacy setting with a local model: cloud memory must
   remain unused. Selecting a local model alone does not change the host's
   disclosure policy.
3. Install a reviewed synthetic skill through the admin API, enable it for one
   user, and verify it reaches only that user's agent after restart. Disable it
   and verify it no longer reaches the model.
4. In Tools, make a fresh Calendar/Drive read; saved “connected” flags alone are
   insufficient. Use a test account for disconnect/reconnect checks. Do not
   disconnect the user's working account just to run an automated test.

The current chat read integration covers Calendar. Drive being connected does not
yet give the reply model a Drive read capability. These repairs do not add general
tool execution, proactive messages or the proposed single-conversation redesign.
