# Future Internet Accessibility Backlog

ASEC is currently designed as a local, trusted-operator control plane. The
items below are postponed until the project intentionally targets a paid hosted
or multi-user product with internet accessibility, hosted deployments, multiple
users, or untrusted clients. They should not block local capability
development, but they are required before promoting the current interfaces
beyond a trusted machine or private operator environment.

This backlog is intentionally not part of the local core completion gate. See
`docs/core-completion-plan.md` for the local single-user core plan.

## Multi-User Introduction Gate

The items in this section become required when ASEC introduces a paid
multi-user flow, hosted access, organization/project membership, remote agents,
or any internet-reachable control surface. Until then, the current interfaces
remain trusted local-operator surfaces and should not grow partial production
auth models by accretion.

Do not expose API, MCP, A2A, GUI, debug, recovery, or worker-control surfaces
to untrusted users until the identity, RBAC, throttling, audit, and isolation
work below is implemented together.

## Authentication And Session Management

- Introduce authenticated principals with organization, project, role, and
  service-account scopes.
- Replace the local adapter bearer token with production authentication,
  credential expiry, rotation, revocation, and replay protection.
- Choose and document supported principal types: human users, service accounts,
  remote workers, remote agents, and internal system actors.
- Define login/session behavior for browser clients and token behavior for API,
  MCP, A2A, and worker clients.
- Add credential lifecycle operations: issuance, expiry, refresh, rotation,
  revocation, recovery, and forced logout.
- Store credential material and session state using production-safe hashing,
  encryption, and secret-management practices.
- Add replay protection and idempotency rules for mutating requests, async job
  claims, A2A completion, MCP tool calls, and push-delivery operations.

## Authorization And RBAC

- Define an RBAC model before multi-user exposure. At minimum, cover
  organization owner/admin, project admin, project operator, reviewer,
  contributor/worker, read-only observer, service account, and break-glass
  recovery roles.
- Define permission groups for project reads, task mutation, worker dispatch,
  model execution, tool execution, approvals, capability changes, allowlist
  changes, artifact reads/writes, bundle export/import, push delivery, A2A task
  completion, MCP tool calls, debug routes, and administrative recovery.
- Make project, repository, workspace, artifact, event, log, model transcript,
  approval, capability, and async job access project-scoped by default.
- Bind service-account and remote-worker permissions to explicit projects,
  repositories, leases, and task/job ownership rather than broad global access.
- Require privileged role checks for debug CLI execution, unsafe generic MCP
  state/artifact mutation, local-control API routes, push delivery, tool-gap
  lifecycle changes, recovery operations, and policy/allowlist edits.
- Move authorization checks into application services so API, CLI, MCP, and A2A
  enforce the same project and role decisions.
- Separate local-only routes from production-safe routes. Keep `/debug/cli`,
  A2A completion hooks, unsafe generic MCP tools, and administrative recovery
  behind explicit trusted-operator modes.
- Add audit records for privileged actions, denied authorization attempts,
  policy changes, and recovery operations.
- Add explicit authorization-denied response semantics that do not leak whether
  cross-project resources exist.
- Add approval flows for permission elevation, service-account creation,
  emergency recovery, and sensitive policy changes.

## Throttling, Quotas, And Abuse Controls

- Add rate limits per user, service account, organization, project, IP/client,
  and route/tool category before internet exposure.
- Add separate concurrency limits for long-running work: control-plane runs,
  async dispatch jobs, worker teams, model calls, tool executions, A2A streams,
  MCP tool calls, and push delivery.
- Add request size limits, artifact size limits, bundle size limits, stream
  limits, pagination caps, timeout policy, and backpressure behavior.
- Add cost and resource quotas for model usage, token spend, repository scans,
  code-intelligence indexing, workspace creation, artifact storage, event/log
  retention, and outbound push delivery.
- Define throttling responses, retry-after semantics, queueing behavior, and
  operator-visible quota/audit records.
- Add abuse detection for repeated denied authorization attempts, credential
  failures, path traversal attempts, command-policy bypass attempts, excessive
  MCP tool calls, excessive A2A event streams, and suspicious push targets.
- Make throttling and quota decisions observable without leaking secrets,
  prompts, repository content, or tenant identifiers across boundaries.

## A2A Internet Exposure

- Bind A2A task leases to authenticated worker or service-account principals
  before allowing remote async completion. Local async dispatch jobs can own
  leases, but that ownership is not yet an internet-facing authorization model.
- Define lease release, transfer, retry, recovery, and expiry semantics for
  failed or abandoned remote workers.
- Keep `POST /a2a/v1/tasks/<task_id>/complete` and the JSON-RPC
  `asec/tasks/complete` extension local-only until completion is driven by real
  workflow ownership.
- Add per-project and per-principal visibility checks for A2A task reads,
  event streams, push outbox inspection, and task mutation.
- Define retention and redaction rules for A2A task history, artifacts, events,
  and push payloads.

## Push Delivery Egress

- Treat `asec a2a deliver-push` as a trusted local operator command until a
  production deployment model exists.
- Add deployment-level deny-by-default outbound network policy for any hosted
  push delivery worker.
- Allow outbound callback traffic only to configured destinations owned by the
  relevant tenant/project.
- Block cloud metadata services, local services, private networks, loopback,
  link-local, reserved, multicast, and unspecified address ranges at the
  deployment/network layer.
- Add DNS-resolution checks before callback delivery so allowed hostnames cannot
  resolve to blocked address ranges at delivery time.
- Define redirect policy. Prefer no redirects for push callbacks unless every
  redirect target passes the same egress policy.
- Disable ambient proxy use by default for push delivery, or make proxy use an
  explicit deployment setting.
- Define allowed callback ports. Prefer `443` by default, with explicit
  per-deployment exceptions.
- Record egress-policy decision metadata for push attempts without leaking
  secrets or excessive network details.

## MCP Remote-Agent Exposure

- Prefer capability-specific MCP tools for project, task, approval, tool-gap,
  bundle, and A2A operations before exposing MCP to remote agents.
- Move repeatedly allowed generic state collections into dedicated capability
  tools.
- Keep generic state and artifact mutation tools disabled by default and require
  explicit trusted-operator opt-in.
- Keep MCP tool registration groups in dedicated capability modules as new
  remote-agent-facing tools are added.
- Add per-tool authorization, RBAC mapping, rate limits, concurrency limits,
  input schemas, output redaction, and audit events for remote MCP use.
- Decide which MCP tools are safe for remote users, remote service accounts,
  and local trusted operators. Keep unsafe generic mutation tools local-only
  unless a concrete multi-user permission model exists.

## API and Server Runtime

- Introduce a production web adapter when authentication, streaming,
  concurrency, deployment health, and observability become first-class.
- Keep the standard-library HTTP adapter scoped to local development and tests.
- Unify API endpoint metadata and route registration as part of the public
  exposure pass, alongside authentication, per-route RBAC metadata, OpenAPI
  security schemes, throttling, and local-vs-public route separation. Until
  then, tests should keep the executable route table and generated metadata in
  parity.
- Add CSRF protections where browser-based authenticated sessions are used.
- Add rate limits, request size limits, timeout policy, and structured access
  logs for public endpoints.
- Add OpenAPI/security-scheme definitions that match production authentication
  rather than local development tokens.
- Add per-route RBAC metadata and keep it in parity with generated OpenAPI
  docs, API request handling, CLI/admin equivalents, and MCP/A2A capabilities.

## Data, Secrets, and Isolation

- Define tenant/project data isolation rules for state, artifacts, workspaces,
  model transcripts, events, and logs.
- Encrypt sensitive data in transit and at rest where deployment boundaries
  require it.
- Add secret redaction for prompts, traces, artifacts, logs, API responses, and
  push payload records.
- Define retention, export, deletion, and backup behavior for production data.
- Add workspace isolation suitable for untrusted project code and concurrent
  users.

## Verification Before Exposure

- Test cross-organization and cross-project access denial.
- Test expired, revoked, replayed, and privilege-escalated credentials.
- Test role boundaries for every high-risk permission group, including debug
  execution, recovery, policy edits, MCP mutation, A2A completion, worker
  dispatch, model execution, bundle import/export, and artifact access.
- Test rate limits, quota exhaustion, retry-after behavior, stream limits,
  request-size limits, and concurrent long-running operation caps.
- Test path traversal, command-policy bypasses, artifact leakage, and secret
  leakage.
- Test A2A completion without ownership, stolen/expired leases, and push
  callbacks across project boundaries.
- Test DNS rebinding, redirects to blocked networks, ambient proxy behavior, and
  cloud metadata access attempts for push delivery.
- Test remote MCP tools for authorization, schema validation, unsafe generic
  collection access, and audit coverage.
