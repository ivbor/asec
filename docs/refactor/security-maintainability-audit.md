# Security And Maintainability Audit

Date: 2026-09-19

Scope: recent interface standardization work, including API, CLI parity, MCP,
A2A async tasks, tool-gap capability surfaces, portable bundle adapters, and
runtime port boundaries.

## Findings

### High: local control surfaces are not production access boundaries

The API route table exposes state-changing operations, debug CLI execution, A2A
task completion, and tool-gap lifecycle changes through the same unauthenticated
local request dispatcher. This is acceptable for the current local/test adapter,
but unsafe if the standard-library server is bound beyond a trusted operator
machine.

Current mitigation: the HTTP server disables local-only debug and adapter
completion routes by default when bound to a non-loopback host. Operators must
explicitly pass `--allow-local-control-routes` to expose them outside loopback.
The API adapter also supports an operator-configured bearer token for mutating
`/control-plane/*`, `/debug/*`, and local-control routes. This provides a
minimal network boundary for the local adapter, but it does not replace
project-scoped authentication or authorization for production use. Deferred
internet-accessibility work is tracked in
`docs/v3/internet-accessibility-backlog.md`.

Affected areas:

- `asec/interfaces/api/routes.py`: public route registration includes
  `/debug/cli`, `/a2a/v1/tasks/<task_id>/complete`, `/control-plane/tick`,
  `/control-plane/run`, and tool-gap state transitions.
- `asec/interfaces/api/debug.py`: debug CLI blocks `--root` override, but still
  executes debug commands inside the configured root.
- `asec/interfaces/mcp/server.py`: MCP exposes generic state read/write and
  artifact read/write tools.

Recommended work:

- Replace the adapter-level token with authenticated principals and scoped
  authorization before production network exposure.
- Split local-only and production-safe route sets, or require an explicit
  unsafe server mode for any additional debug-only or adapter-only routes.
- Move authorization checks into application services so API, CLI, MCP, and A2A
  enforce the same decisions.

### Medium: A2A push delivery requires explicit egress control

A2A push notifications are stored in a durable outbox. The supervised CLI worker
can POST pending callbacks, so stored task input can become outbound network
traffic when an operator explicitly runs delivery.

Current mitigation: A2A push notification configs are validated before task
persistence. Stored callback URLs must be HTTPS, include a host, omit embedded
credentials, and avoid loopback, link-local, private, reserved, multicast,
unspecified, localhost, and known metadata hosts. Operators can also configure
an exact host allowlist for accepted push targets. `asec a2a deliver-push`
requires explicit allowed hostnames, rechecks the same policy, optionally signs
payloads, bounds delivery attempts, retains only short response/error snippets,
and emits audit events. This keeps the delivery path supervised, but it still
requires production deployment egress policy.

Affected areas:

- `asec/interfaces/a2a/server.py`: `_enqueue_push_notification` stores
  client-supplied target URLs.
- `a2a_push_notifications`: stores target URL, event type, and payload for later
  delivery.

Remaining work:

- Add deployment-level network controls around the delivery worker wherever it
  runs outside a local operator environment.

### Medium: JSON-RPC error handling should keep validation useful but hide internals

A2A and MCP JSON-RPC dispatch previously returned arbitrary exception strings
for unexpected failures. That is now hardened for unexpected exceptions while
keeping typed client errors visible for invalid parameters, method misses, and
missing JSON-RPC resources/tasks.

Current mitigation:

- A2A and MCP JSON-RPC dispatchers catch typed interface/client errors and map
  them to stable JSON-RPC error codes.
- Unexpected exceptions still return generic internal server errors.

Coverage:

- Focused A2A and MCP tests assert typed invalid-parameter, method-not-found,
  missing-resource/task, and unexpected-internal-error behavior.

### Medium: MCP generic state mutation erodes capability boundaries

`asec.state.put` is useful for early interface testing, but it bypasses the more
meaningful capability methods and can write arbitrary collections if exposed to
remote agents.

Current mitigation: generic MCP mutation tools are hidden by default.
`asec.state.put` and `asec.artifact.write` are only registered when the MCP
server is created with explicit generic mutation opt-in, exposed on the CLI as
`asec mcp serve --allow-generic-mutation-tools`. Generic state read/write tools
also enforce a deny-by-default collection policy with a small built-in allowlist;
trusted local operators can add collections explicitly with
`--allow-generic-state-collection`. Project and task inspection now have named
MCP tools, and A2A now has capability-specific MCP tools for message submission,
task lifecycle reads/transitions, leases, and push outbox listing. Project,
task, and A2A tables are no longer in the default generic state allowlist.

Recommended work:

- Prefer capability-specific MCP tools for project, task, approval, tool-gap,
  bundle, and any remaining generic state usage.
- Move any repeatedly allowed generic collection into a capability-specific MCP
  tool before remote agent exposure.

### Medium: A2A completion hook is an adapter shortcut, not a domain workflow

`asec/tasks/complete` and `POST /a2a/v1/tasks/<task_id>/complete` are useful for
tests and local adapters, but completion should eventually be driven by real
workflow/job ownership rather than an externally callable state transition.

Current mitigation: the HTTP completion route and the JSON-RPC
`asec/tasks/complete` extension are blocked when local-control routes are
disabled for the API server. A2A task transitions live in `A2aTaskService` and
emit lifecycle events for submission, completion, cancellation, and lease
acquisition. Claimed A2A tasks require the active lease token before completion.
Async dispatch jobs can now claim A2A tasks at job creation time; the job stores
the lease ownership metadata, preserves it through lifecycle transitions, and
can complete the A2A task with the job-owned lease token.

Recommended work:

- Bind A2A leases to authenticated worker or service-account principals before
  allowing remote async completion.
- Add explicit lease release/transfer behavior for failed, abandoned, retried,
  or recovered async dispatch jobs.
- Keep the direct completion hook local-only until authenticated remote
  ownership exists.

## Dead Code And Erosion Targets

- `UnsupportedBundleCodec` is a useful default port stub, not dead code. Its
  error text now describes an unavailable configured port rather than claiming
  portable bundles are not implemented.
- A2A task lifecycle construction, event construction, and push outbox
  persistence now live in `A2aTaskService`; `AsecA2aServer` remains responsible
  for agent-card and JSON-RPC facade behavior. Before adding real workers or
  delivery, continue moving actor/project authorization checks into that service.
- API endpoint metadata and route registration are still parallel structures,
  but route-pattern parity is enforced by tests and local-control route policy
  is now derived from endpoint metadata. A single generated source can wait
  until the route surface stabilizes.
- MCP tool registration groups now live in dedicated modules for
  state/artifact/bundle, runtime operation, project/task, tool-gap
  registry/lifecycle, and A2A tools. Keep new MCP capabilities in their matching
  modules, and add production authorization before exposing this interface
  outside trusted local use.
- The standard-library HTTP adapter is still fine for local development. Do not
  evolve it into a production server by accretion; introduce a real web adapter
  when authentication, streaming, and deployment concerns become first-class.

## No Action Needed

- Command-backed tools use argument-vector subprocess APIs rather than
  `shell=True`.
- A2A push delivery is currently an explicit trusted-operator CLI command, not
  an automatic background internet callback service.
- The HTTP API masks unexpected exceptions with a generic `internal_error`.
- Portable bundle restore is conflict-aware and explicit about overwrite mode.
