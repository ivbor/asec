# Interfaces

Interfaces are adapters between operators, tests, future APIs, or future UIs and the
application/domain layers.

They own input parsing, interface-specific validation, output formatting, and small
presentation helpers. They should not own workflow sequencing, model-provider details,
tool execution, SQL, or durable state transitions.

Current interface packages:

- `cli/`: the command-line interface.
- `api/`: a small HTTP-shaped control-plane API over app and domain services.
- `a2a/`: a dependency-free Agent2Agent-shaped facade over the application
  boundary for agent card discovery, async message submission, task inspection,
  task event streaming, and push-notification outbox inspection.
- `mcp/`: a dependency-free MCP-shaped facade over the same application
  boundary.

Future UI surfaces should call the same app, graph, and domain services used by the CLI
and API instead of duplicating command handlers.

## Start Here

- `cli/arguments.py`: top-level argument parser.
- `cli/registry.py`: command registration.
- `cli/core.py`: shared CLI context helpers.
- Domain-named CLI modules such as `cli/worker_runs.py`, `cli/review.py`, and `cli/tools.py`: presentation and command handlers only.
- `api/routes.py`: pure request routing for API tests and server adapters.
- `api/server.py`: standard-library HTTP adapter for local API serving.

## A2A Boundary

A2A is an interface over ASEC capabilities, not a separate execution engine.
`message/send` and `POST /a2a/v1/message:send` create durable submitted tasks;
they do not grant tool execution approval and do not run model or tool work by
themselves. Task completion is represented as a later state transition, currently
through the local completion hook used by tests and adapters.

The A2A facade exposes:

- Agent-card discovery at `/.well-known/agent.json` and `/a2a/v1/card`.
- JSON-RPC task operations for send, get, list, cancel, and local completion.
- `GET /a2a/v1/tasks/<task_id>/events` for a JSON snapshot of durable task
  events.
- `GET /a2a/v1/tasks/<task_id>/stream` for a Server-Sent Events rendering of
  the same durable event log.
- `GET /a2a/v1/push-notifications` for durable push-notification outbox
  records.

Push notifications are persisted as an outbox. Outbound callback delivery is an
explicit trusted-operator CLI action through `asec a2a deliver-push`; the
interface layer does not run an automatic background internet callback worker.
Remote or hosted delivery hardening is tracked in
`docs/v3/internet-accessibility-backlog.md`.

## MCP Boundary

MCP exposes capability-specific tools over the same application boundary. Generic
state tools enforce a deny-by-default collection policy with a small built-in
allowlist for common runtime records. Generic state and artifact write tools are
hidden by default because they bypass capability-level workflows and
authorization decisions. For trusted local development only,
`asec mcp serve --allow-generic-mutation-tools` exposes `asec.state.put` and
`asec.artifact.write`, and `--allow-generic-state-collection <name>` can extend
the generic state collection allowlist.

Production MCP exposure, per-tool RBAC, throttling, quotas, output redaction,
and remote-agent authorization are postponed until the multi-user/internet
accessibility track.
