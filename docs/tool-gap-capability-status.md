# Tool-Gap Capability Status

The tool-gap capability handles missing tool or capability requests as supervised
work. It is not owned by MCP. MCP, CLI, and API are interfaces over the same
capability.

## Interfaces

- CLI: `asec tool-gap ...`
- API: `/control-plane/tool-gaps...`
- MCP: `asec.tool_gap.*`

All interfaces share the same behavior:

1. Create an auditable proposal for a missing capability.
2. Detect duplicate open proposals.
3. Let an operator approve implementation as a normal ASEC task.
4. Let an operator reject a proposal.
5. Track lifecycle state: `needs_operator_approval`,
   `implementation_task_created`, `implemented`, `enabled`, `disabled`, and
   `rejected`.
6. Keep approval for implementing a tool separate from approval for executing
   privileged actions.

## Current State

- Proposal lifecycle state is persisted in `tool_gap_proposals`.
- Capability availability is registered in the existing `capabilities` table:
  implemented or disabled tool-gap capabilities are `missing`, and enabled
  tool-gap capabilities are `available`.
- Custom tool metadata is registered in `custom_tool_capabilities`, including
  entry point, schema references, implementation task, provenance,
  compatibility metadata, disable reason, version, and execution approval
  status.
- Operators can inspect and edit custom tool registry metadata through:
  `asec tool-gap registry ...`, `/control-plane/custom-tool-capabilities...`,
  and `asec.tool_gap.registry.*`.
- Capability lifecycle is separate from command allowlists and per-execution
  approvals. Enabling a capability only makes it available to ASEC capability
  checks; it does not approve privileged tool execution.
- Approval-to-task creation is guarded by a proposal-scoped lock and is
  idempotent.
- API routes are declared in OpenAPI and covered by response-schema contract
  tests.
- CLI commands are top-level capability commands, not MCP subcommands.
- CLI/API parity is enforced through `PUBLIC_CLI_API_PARITY` for
  `asec tool-gap ...` commands.
- MCP tools expose the same capability for connected agents.
- Project and task inspection now use named MCP tools
  (`asec.projects.*`, `asec.tasks.*`) instead of default generic table access.
- A2A also has capability-specific MCP tools for message submission, task
  get/list/events/stream, claim/complete/cancel, and push outbox listing. A2A
  tables are no longer part of the default generic MCP state collection policy.
- Concurrent local API approval calls converge on one implementation task in
  focused SQLite-backed tests. The current stress case sends 32 simultaneous
  approval requests over 16 worker threads and was repeated five times without
  duplicate approvals or implementation tasks.
- PostgreSQL-backed focused tests cover tool-gap lifecycle registry writes,
  proposal approval locking/idempotency, runtime bundle adapters, and migration
  bookkeeping. The 32-request concurrent approval case was also repeated five
  times against PostgreSQL.
- Portable bundle restore is conflict-aware. `restore` inserts missing rows and
  refuses changed existing rows; `restore_overwrite` is required to replace
  conflicts. Imports write audit rows when audit storage is available.
- Portable bundle exports include redaction metadata and redact secret-looking
  columns. Artifact database rows can be exported, but artifact file bytes are
  not embedded in the bundle.
- A2A surface is available through agent-card discovery, async direct message
  send, JSON-RPC dispatch, task get/list routes, task event snapshots, SSE task
  event streams, and a durable push-notification outbox backed by `a2a_tasks`
  and `a2a_push_notifications` records. It exposes ASEC as a supervised
  control-plane agent and does not grant tool execution approval.

## Deferred Remote Exposure Work

Tool-gap parity across CLI, API, and MCP is implemented for the local
trusted-operator surface. Remaining work is tied to remote or multi-user
exposure and is tracked in `docs/v3/internet-accessibility-backlog.md`:

- Add production identity, RBAC, throttling, quotas, and audit decisions before
  exposing tool-gap mutation outside trusted local operation.
- Keep generic MCP state/artifact mutation local-only unless a concrete
  multi-user permission model exists.
- Add per-route and per-tool authorization metadata when API/MCP surfaces become
  internet-facing.
