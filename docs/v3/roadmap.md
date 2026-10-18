# V3 Roadmap

V3 is the remote and production-use track for a future paid hosted or
multi-user product. It is postponed until the local single-user core is complete
and the project intentionally chooses to pursue hosted/product operation. Each
milestone must retain the observable graph, durable evidence, and policy
boundaries established in the local core.

Do not treat authentication, RBAC, organizations, quotas, throttling,
tenant-isolation, or internet-facing API/MCP/A2A/GUI exposure as local core
requirements. They are V3 requirements because partial production security is
worse than an explicit local trusted-operator boundary.

## V3.1 Production Application Boundary

1. Define a versioned API contract independent of CLI and GUI adapters.
2. Separate HTTP/application services from workflow and domain modules.
3. Add durable lifecycle management for long-running runs.
4. Make operations resumable and recoverable after process or host restart.

## V3.2 Identity and Authorization

1. Add authentication and session/token management.
2. Define organization, project, repository, and role scopes.
3. Enforce authorization in application services, not only in interfaces.
4. Define RBAC permissions for API, MCP, A2A, GUI, worker, model, tool,
   approval, artifact, debug, recovery, and policy operations.
5. Add throttling, quotas, request limits, stream limits, and concurrency caps
   before any multi-user or internet-facing exposure.
6. Audit privileged actions, policy changes, approvals, throttling decisions,
   quota failures, and access failures.

## V3.3 Repository and Data Isolation

1. Isolate workspaces, artifacts, logs, traces, and database records by
   organization and project.
2. Prevent cross-project path, identifier, artifact, and event access.
3. Define retention, deletion, export, and redaction behavior.
4. Add encryption and secret-handling controls appropriate to client data.

## V3.4 Distributed Execution

1. Introduce a durable broker/job boundary when production workload requires
   it; PostgreSQL remains the source of truth for workflow state.
2. Add leases, heartbeats, duplicate protection, and restart-safe dispatch.
3. Keep API availability independent from worker availability.
4. Bound concurrency per organization, project, provider, and resource.

## V3.5 Production Observability

1. Persist and expose structured request, workflow, node, model, tool, lock,
   retry, and recovery events.
2. Report model/provider usage separately from local token estimates.
3. Add alerts and operational views for failures, latency, queue age, and
   cost-to-accept.
4. Preserve diff, evidence, and trace links for support and incident review.

## V3.6 Production Validation

1. Run API, browser, worker, database, and provider integration suites in CI.
2. Test restart, duplicate delivery, partial failure, timeout, and recovery.
3. Load-test large repositories, large files, and concurrent projects.
4. Execute a controlled pilot before public or broad customer exposure.

V3 is complete only when access control, isolation, auditability, and recovery
are demonstrated in a deployed environment; a working local GUI alone is not
production readiness.
