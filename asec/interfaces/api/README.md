# API Interface

The API package exposes HTTP-shaped adapters over application and control-plane
services. It must not call CLI handlers or own workflow state transitions.

Current endpoints are intentionally small and focused on control-plane inspection and
unblock operations:

- `GET /health`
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
- `POST /control-plane/tick`
- `POST /control-plane/projects`
- `POST /control-plane/projects/<project_id>/requirements`
- `POST /control-plane/projects/<project_id>/requirements/approve`
- `POST /control-plane/projects/<project_id>/requirements/reject`
- `POST /control-plane/architecture/packages`
- `POST /control-plane/architecture/packages/<package_id>/approve`
- `POST /control-plane/architecture/packages/<package_id>/request-revision`
- `POST /control-plane/architecture/decisions`
- `POST /control-plane/architecture/decisions/<decision_id>/status`
- `POST /control-plane/architecture/packages/<package_id>/reviews`
- `POST /control-plane/architecture/packages/<package_id>/boundaries`
- `POST /control-plane/architecture/revisions`
- `POST /control-plane/architecture/packages/<package_id>/approve-for-sprint`

The graph endpoint supports `main`, `pm_interview`, `architecture_council`,
`sprint_planning`, and `worker_team_task`. It returns executable node/edge
topology and current top-level request markers; use the inspection endpoints
for full task, review, trace, and artifact details.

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
must be obtained from application monitoring rather than the HTTP response.

This package currently uses the Python standard library HTTP server adapter to avoid
forcing a web framework before the larger interaction plane is settled.
