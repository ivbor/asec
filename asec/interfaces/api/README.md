# API Interface

The API package exposes HTTP-shaped adapters over application and control-plane
services. Public routes must not call CLI handlers or own workflow state
transitions. Debug-only CLI compatibility is isolated behind `/debug/cli`.

Current endpoints expose the public CLI workflow surface plus control-plane
inspection and unblock operations. Debug-only CLI diagnostics are separated under
`/debug`.

- `GET /health`
- `GET /.well-known/agent.json`
- `GET /a2a/v1/card`
- `GET /a2a/v1/tasks?status=<status>&contextId=<context_id>`
- `GET /a2a/v1/tasks/<task_id>`
- `GET /a2a/v1/tasks/<task_id>/events`
- `GET /a2a/v1/tasks/<task_id>/stream`
- `GET /a2a/v1/push-notifications?taskId=<task_id>&status=<status>`
- `GET /api/parity`
- `GET /control-plane/status?project_id=<id>`
- `GET /control-plane/queue?project_id=<id>&limit=<n>`
- `GET /control-plane/evidence?project_id=<id>&limit=<n>`
- `GET /control-plane/graph?project_id=<id>&graph=<name>`
- `GET /control-plane/benchmarks?project_id=<id>`
- `GET /control-plane/tasks/<task_id>?project_id=<id>`
- `GET /control-plane/worker-teams/<team_id>/inspect?project_id=<id>`
- `GET /control-plane/artifacts/<artifact_id>?project_id=<id>`
- `GET /control-plane/traces/<event_id>?project_id=<id>`
- `GET /control-plane/projects`
- `GET /control-plane/async-jobs?project_id=<id>&status=<status>`
- `GET /control-plane/custom-tool-capabilities?project_id=<id>&lifecycle_status=<status>`
- `GET /control-plane/custom-tool-capabilities/<registry_id>`
- `GET /control-plane/tool-gaps?project_id=<id>&status=<status>`
- `GET /control-plane/tool-gaps/<proposal_artifact_id>`
- `GET /control-plane/projects/<project_id>/requirements`
- `GET /control-plane/projects/<project_id>/requirements/check`
- `GET /control-plane/projects/<project_id>/requirements/history`
- `GET /control-plane/architecture/packages?project_id=<id>`
- `GET /control-plane/architecture/packages/latest?project_id=<id>`
- `GET /control-plane/architecture/packages/<package_id>`
- `GET /control-plane/architecture/decisions?project_id=<id>`
- `GET /control-plane/architecture/decisions/<decision_id>`
- `GET /control-plane/architecture/packages/<package_id>/reviews`
- `GET /control-plane/architecture/packages/<package_id>/boundaries`
- `GET /control-plane/architecture/revisions?project_id=<id>&package_id=<id>`
- `GET /control-plane/architecture/revisions/<revision_id>`
- `GET /control-plane/runs/<run_id>`
- `GET /openapi.json`
- `POST /control-plane/init`
- `POST /control-plane/tick`
- `POST /control-plane/run`
- `POST /control-plane/runs`
- `POST /control-plane/runs/execute-queued`
- `POST /control-plane/runs/<run_id>/execute`
- `POST /control-plane/runs/<run_id>/cancel`
- `POST /a2a/v1/rpc`
- `POST /a2a/v1/message:send`
- `POST /a2a/v1/tasks/<task_id>/complete`
- `POST /control-plane/custom-tool-capabilities/<registry_id>`
- `POST /control-plane/tool-gaps`
- `POST /control-plane/tool-gaps/<proposal_artifact_id>/approve`
- `POST /control-plane/tool-gaps/<proposal_artifact_id>/reject`
- `POST /control-plane/tool-gaps/<proposal_artifact_id>/mark-implemented`
- `POST /control-plane/tool-gaps/<proposal_artifact_id>/enable`
- `POST /control-plane/tool-gaps/<proposal_artifact_id>/disable`
- `POST /control-plane/projects`
- `POST /control-plane/tasks`
- `POST /control-plane/tasks/<task_id>/transition`
- `POST /control-plane/tasks/<task_id>/replace-scope`
- `POST /control-plane/projects/<project_id>/requirements`
- `POST /control-plane/projects/<project_id>/requirements/approve`
- `POST /control-plane/projects/<project_id>/requirements/reject`
- `POST /control-plane/projects/<project_id>/requirements/summarize`
- `POST /control-plane/architecture/packages`
- `POST /control-plane/architecture/packages/<package_id>/approve`
- `POST /control-plane/architecture/packages/<package_id>/request-revision`
- `POST /control-plane/architecture/decisions`
- `POST /control-plane/architecture/decisions/<decision_id>/status`
- `POST /control-plane/architecture/packages/<package_id>/reviews`
- `POST /control-plane/architecture/packages/<package_id>/boundaries`
- `POST /control-plane/architecture/revisions`
- `POST /control-plane/architecture/packages/<package_id>/approve-for-sprint`
- `POST /debug/cli`

The graph endpoint supports `main`, `pm_interview`, `architecture_council`,
`sprint_planning`, and `worker_team_task`. It returns executable node/edge
topology and current top-level request markers; use the inspection endpoints
for full task, review, trace, and artifact details.

## A2A Async Surface

The A2A routes expose ASEC as a supervised control-plane agent. Direct message
send is asynchronous: `POST /a2a/v1/message:send` stores a submitted task and
returns immediately. Completion is a separate state transition through
`POST /a2a/v1/tasks/<task_id>/complete`, which exists as a local adapter hook
rather than as a grant to execute privileged tools.

Task events are durable. Clients can read a JSON event snapshot from
`GET /a2a/v1/tasks/<task_id>/events` or an SSE-formatted rendering from
`GET /a2a/v1/tasks/<task_id>/stream`. Push notification configs supplied as
`pushNotification` or `pushNotificationConfig` are stored in a pending outbox
visible through `GET /a2a/v1/push-notifications`. Operators can drain that
outbox with `asec a2a deliver-push --allow-host <hostname>`; the worker rechecks
egress policy, optionally signs payloads with `--shared-secret`, records bounded
delivery attempts, and emits audit events.

The A2A agent card advertises streaming and push-notification support because
those transports are represented by the event stream and durable outbox. The
capability still preserves ASEC's normal supervision boundary: implementation
approval, tool availability, and tool execution approval remain separate.

The tick and run endpoints accept the same public execution controls as the server CLI:
`project_id`, `actor`, `dispatch_workers`, `execute_planning_models`,
`model_sandbox`, `model`, `model_timeout_seconds`, `no_worktree_isolation`, `max_workers`,
`max_tool_rounds`, `allow_direct_edits`, `async_worker_dispatch`, and
`background_async_worker_dispatch`. The run endpoint also accepts `interval_seconds`,
and `max_ticks`; `max_ticks` is required for direct `POST /control-plane/run`
so HTTP requests stay bounded. `sync_worker_dispatch` is no longer supported on
main execution surfaces.

`POST /debug/cli` accepts `{"argv": [...]}` and executes `asec debug ...` against the
same configured root. The `argv` value must omit the `debug` prefix and cannot
override `--root`. This intentionally separates debug-only CLI parity for PM,
sprint, setup, worker, review, code-map, inspection, tool, artifact, and database
commands from the public API surface.

`POST /control-plane/runs` creates a persisted run resource. If `max_ticks` is
provided, the bounded run executes immediately and records request, status, results,
and errors in `api_run_jobs`. If `max_ticks` is omitted, the run is persisted as
queued so the API can represent the unbounded `server run` CLI shape without holding
the HTTP request open. `POST /control-plane/runs/<run_id>/execute` executes one
queued run job later, while `POST /control-plane/runs/execute-queued` drains queued
jobs in FIFO order with optional `project_id` and `limit` controls. Both HTTP
execution routes require `max_ticks` in the effective request so execution is
bounded. `POST /control-plane/run` remains the direct bounded run endpoint.
Run-job execution state transitions live in `run_job_executor.py` so direct HTTP
execution, queued draining, and future background workers share the same
completion/failure behavior.

`GET /openapi.json` is generated from endpoint metadata in `metadata.py`.
It includes path/query parameters, request schemas, stable response envelopes,
and endpoint-specific success statuses such as `201` create responses and `202`
queued run-job responses. `GET /api/parity` exposes the public CLI mapping,
public API exceptions, and debug CLI adapter metadata for clients and tests. The
local `LocalApiClient` wrapper in `client.py` exercises the same HTTP-shaped
request path without requiring a socket. It exposes named helpers for public
endpoints, keeps debug access behind `debug_cli()`, and raises `LocalApiError`
with the API status, code, and message for failed requests.
Stable success and error envelopes, including requirements, architecture records,
and inspection responses, are covered by contract tests that validate real API
responses against the generated OpenAPI schemas.
Queue items, workflow gates, worker teams, and worker-team internal tasks use
typed nested schemas while still allowing additive fields.

The benchmark endpoint is read-only and reports observed aggregates from
persisted worker runs and accepted-change evidence. It does not execute a
benchmark command or decide whether a result passes a quality gate.
- `POST /control-plane/unblock/async-jobs/<job_id>/retry`
- `POST /control-plane/unblock/async-jobs/<job_id>/abandon`
- `POST /control-plane/unblock/async-jobs/<job_id>/recover`
- `POST /control-plane/unblock/worker-runs/<worker_run_id>/safe-decide`
- `POST /control-plane/unblock/worker-teams/<worker_team_id>/apply-review`

Request bodies are JSON objects. `actor` is optional and defaults to the same actor as
the called control-plane service. `reason` is required for abandon and recover.

Responses use a JSON object with an `error` member for failures. Invalid input and
unknown resources return `400 invalid_request` or `404 not_found`. Unexpected service
failures return `500 internal_error` with a generic message; implementation details
must be obtained from application monitoring rather than the HTTP response. The
OpenAPI document uses the same `{"error": {"code": "...", "message": "..."}}`
schema for documented `400`, `404`, `409`, and `500` responses.
Service-level missing resource errors are normalized to `404 not_found` at the
API boundary.

This package currently uses the Python standard library HTTP server adapter to avoid
forcing a web framework before the larger interaction plane is settled.

The HTTP adapter is currently intended for local development and controlled test
environments. Local-only routes such as `/debug/cli` and
`/a2a/v1/tasks/<task_id>/complete`, plus the A2A JSON-RPC
`asec/tasks/complete` extension, are enabled by default only for loopback server
binds. When binding to a non-loopback host, pass
`--allow-local-control-routes` only inside a trusted operator boundary.
Operators can configure a bearer token with `ASEC_API_AUTH_TOKEN`,
`[api].auth_token`, `AppContext(api_auth_token=...)`, or
`asec api serve --auth-token ...`. When configured, mutating
`/control-plane/*`, `/debug/*`, and local-control routes require either
`Authorization: Bearer <token>` or `X-ASEC-API-Token: <token>`. This is an
adapter-level operator guard, not a production identity system. Production
exposure still requires the multi-user access-control work tracked in
`docs/v3/internet-accessibility-backlog.md`: authenticated principals, RBAC,
project scoping, throttling/quotas, CSRF/replay protection where applicable,
and explicit policy around debug, A2A completion, MCP tools, and push delivery
workers.

A2A push notification target URLs are validated before they enter the durable
outbox. Targets must use HTTPS, must not include embedded credentials, and must
not point at localhost, metadata hosts, private, loopback, link-local, reserved,
multicast, or unspecified IP ranges. Operators can additionally restrict
accepted push targets with `ASEC_A2A_PUSH_ALLOWED_HOSTS` or
`[a2a].push_allowed_hosts`; values are exact hostnames. The CLI delivery worker
also requires explicit `--allow-host` values and rechecks the same policy before
making outbound calls. The A2A service prepares delivery request material before
transport I/O; preparation revalidates the target URL and can include an HMAC
signature header when a shared secret is supplied. Delivery attempt records are
bounded, retain short response/error snippets only, and emit lifecycle events
for audit.

A2A task leases are available for async ownership handoff. Claimed tasks require
the active lease token before completion, and lease acquisition emits a
lifecycle event. The HTTP completion hook remains local-control only until
leases are connected to real worker ownership.

`PUBLIC_CLI_API_PARITY` in `metadata.py` is the enforced public CLI-to-API mapping.
`PUBLIC_CLI_API_EXCEPTIONS` documents public CLI commands that are not HTTP actions,
such as starting the API server process itself.
