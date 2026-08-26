# CLI to API Command Map

This document maps every command registered by the current CLI to the HTTP API.
It describes the current implementation, not a proposed API. The CLI remains
the only interface for commands marked `CLI only`.

## Status meanings

- **Equivalent**: an API endpoint provides the same operation and scope.
- **Partial**: the API exposes related information or a narrower operation.
- **CLI only**: no equivalent API endpoint currently exists.
- **Adapter**: the command starts or configures the interface itself, rather
  than being an application operation that should become an endpoint.

## Public Commands

| CLI command | API mapping | Status |
|---|---|---|
| `asec init` | Application startup initializes storage | Adapter |
| `asec debug database status` | None | CLI only |
| `asec project create` | None | CLI only |
| `asec project list` | None | CLI only |
| `asec task create` | None | CLI only |
| `asec task show <task_id>` | `GET /control-plane/tasks/<task_id>` | Equivalent |
| `asec task transition <task_id> <status>` | None | CLI only |
| `asec task replace-scope <task_id>` | None | CLI only |
| `asec requirements show` | None | CLI only |
| `asec requirements update` | None | CLI only |
| `asec requirements check` | None | CLI only |
| `asec requirements summarize` | None | CLI only |
| `asec requirements approve` | None | CLI only |
| `asec requirements reject` | None | CLI only |
| `asec requirements history` | None | CLI only |
| `asec server tick` | `POST /control-plane/tick` | Partial |
| `asec server run` | No long-running equivalent; API server is long-running | Adapter |
| `asec server status` | `GET /control-plane/status` | Equivalent |
| `asec server async-jobs` | `GET /control-plane/queue` (mixed queue, not job-only) | Partial |
| `asec server async-job retry <job_id>` | `POST /control-plane/unblock/async-jobs/<job_id>/retry` | Equivalent |
| `asec server async-job abandon <job_id>` | `POST /control-plane/unblock/async-jobs/<job_id>/abandon` | Equivalent |
| `asec server async-job recover <job_id>` | `POST /control-plane/unblock/async-jobs/<job_id>/recover` | Equivalent |
| `asec api serve` | Starts the HTTP server | Adapter |
| `asec architecture package create` | None | CLI only |
| `asec architecture package approve` | None | CLI only |
| `asec architecture package request-revision` | None | CLI only |
| `asec architecture package approve-for-sprint` | None | CLI only |
| `asec architecture package list` | None | CLI only |
| `asec architecture package latest` | None | CLI only |
| `asec architecture package show` | None | CLI only |
| `asec architecture adr create` | None | CLI only |
| `asec architecture adr status` | None | CLI only |
| `asec architecture adr list` | None | CLI only |
| `asec architecture adr show` | None | CLI only |
| `asec architecture review create` | None | CLI only |
| `asec architecture review list` | None | CLI only |
| `asec architecture boundary create` | None | CLI only |
| `asec architecture boundary list` | None | CLI only |

The architecture command group is also registered under `asec debug
architecture ...` for compatibility with the debug namespace; it has the same
handlers and API mappings as the public `asec architecture ...` commands.

## Debug Commands

Debug commands are intentionally not part of the public CLI surface. Their
absence from the API does not mean their data is unavailable to the future
control plane; it means the corresponding API contract has not been defined.

### Planning and setup

| CLI command | API mapping | Status |
|---|---|---|
| `asec debug pm ask` | None | CLI only |
| `asec debug pm record` | None | CLI only |
| `asec debug pm answer` | None | CLI only |
| `asec debug pm list` | None | CLI only |
| `asec debug setup capability check` | None | CLI only |
| `asec debug setup capability set` | None | CLI only |
| `asec debug setup capability waiver-list` | None | CLI only |
| `asec debug setup prompt register-seeds` | None | CLI only |
| `asec debug setup prompt list` | None | CLI only |
| `asec debug lead worker triage` | None | CLI only |

### Control plane and inspection

| CLI command | API mapping | Status |
|---|---|---|
| `asec debug queue show` | `GET /control-plane/queue` | Equivalent |
| `asec debug unblock async-job retry <job_id>` | `POST /control-plane/unblock/async-jobs/<job_id>/retry` | Equivalent |
| `asec debug unblock async-job abandon <job_id>` | `POST /control-plane/unblock/async-jobs/<job_id>/abandon` | Equivalent |
| `asec debug unblock async-job recover <job_id>` | `POST /control-plane/unblock/async-jobs/<job_id>/recover` | Equivalent |
| `asec debug unblock worker-run safe-decide <run_id>` | `POST /control-plane/unblock/worker-runs/<run_id>/safe-decide` | Equivalent |
| `asec debug unblock worker-team apply-review <team_id>` | `POST /control-plane/unblock/worker-teams/<team_id>/apply-review` | Equivalent |
| `asec debug cost accepted-changes` | `GET /control-plane/benchmarks` (aggregate only) | Partial |
| `asec debug model-invocation backfill-token-usage` | None | CLI only |
| `asec debug audit show` | `GET /control-plane/evidence` (recent evidence, not audit-only) | Partial |
| `asec debug approval list` | None | CLI only |
| `asec debug lock list` | None | CLI only |
| `asec debug trace list` | `GET /control-plane/evidence` (recent traces, not filtered list) | Partial |
| `asec debug trace show <event_id>` | `GET /control-plane/traces/<event_id>` | Equivalent |
| `asec debug runtime-log list` | `GET /control-plane/evidence` (recent runtime logs, not filtered list) | Partial |
| `asec debug runtime-log show <log_id>` | None | CLI only |
| `asec debug artifact check` | None | CLI only |
| `asec debug artifact repair-context` | None | CLI only |

### Code intelligence and tools

| CLI command | API mapping | Status |
|---|---|---|
| `asec debug code-map init` | None | CLI only |
| `asec debug code-map scan` | None | CLI only |
| `asec debug code-map embed` | None | CLI only |
| `asec debug code-map rule add` | None | CLI only |
| `asec debug code-map rule list` | None | CLI only |
| `asec debug code-map show` | None | CLI only |
| `asec debug code-map list` | None | CLI only |
| `asec debug code-map list-files` | None | CLI only |
| `asec debug code-map list-symbols` | None | CLI only |
| `asec debug code-map list-symbol-descriptions` | None | CLI only |
| `asec debug code-map list-dependencies` | None | CLI only |
| `asec debug code-map list-embeddings` | None | CLI only |
| `asec debug tool request` | None | CLI only |
| `asec debug tool approve` | None | CLI only |
| `asec debug tool run` | None | CLI only |
| `asec debug tool show` | None | CLI only |
| `asec debug tool list` | None | CLI only |
| `asec debug tool allowlist list` | None | CLI only |
| `asec debug tool allowlist approve` | None | CLI only |
| `asec debug tool allowlist reject` | None | CLI only |

### Sprint planning and reviews

| CLI command | API mapping | Status |
|---|---|---|
| `asec debug sprint plan create` | None | CLI only |
| `asec debug sprint plan approve` | None | CLI only |
| `asec debug sprint plan approve-for-execution` | None | CLI only |
| `asec debug sprint plan list` | None | CLI only |
| `asec debug sprint plan show` | None | CLI only |
| `asec debug sprint plan readiness` | None | CLI only |
| `asec debug sprint task add` | None | CLI only |
| `asec debug sprint task promote` | None | CLI only |
| `asec debug sprint task list` | None | CLI only |
| `asec debug sprint capability-check` | None | CLI only |
| `asec debug merge-readiness create` | None | CLI only |
| `asec debug merge-readiness show` | None | CLI only |
| `asec debug merge-readiness list` | None | CLI only |
| `asec debug failure report create` | None | CLI only |
| `asec debug failure report triage` | None | CLI only |
| `asec debug failure report show` | None | CLI only |
| `asec debug failure report list` | None | CLI only |
| `asec debug reconciliation propose` | None | CLI only |
| `asec debug post-merge validation create` | None | CLI only |
| `asec debug post-merge validation show` | None | CLI only |
| `asec debug post-merge validation list` | None | CLI only |
| `asec debug product-validation collect` | None | CLI only |
| `asec debug product-validation run` | None | CLI only |
| `asec debug code-audit trigger evaluate` | None | CLI only |
| `asec debug code-audit trigger show` | None | CLI only |
| `asec debug code-audit trigger list` | None | CLI only |
| `asec debug code-audit report create` | None | CLI only |
| `asec debug code-audit report show` | None | CLI only |
| `asec debug code-audit report list` | None | CLI only |
| `asec debug code-audit follow-up create` | None | CLI only |

### Worker execution

| CLI command | API mapping | Status |
|---|---|---|
| `asec debug worker run create` | None | CLI only |
| `asec debug worker run execute` | None | CLI only |
| `asec debug worker run decide` | None | CLI only |
| `asec debug worker result submit` | None | CLI only |
| `asec debug worker blocker propose-follow-up` | None | CLI only |
| `asec debug worker subloop create` | None | CLI only |
| `asec debug worker subloop execute-attempt` | None | CLI only |
| `asec debug worker subloop review-attempt` | None | CLI only |
| `asec debug worker subloop retry` | None | CLI only |
| `asec debug worker subloop run-local` | None | CLI only |
| `asec debug worker subloop complete` | None | CLI only |
| `asec debug worker subloop extend-attempts` | None | CLI only |
| `asec debug worker subloop escalate` | None | CLI only |
| `asec debug worker review create` | None | CLI only |
| `asec debug worker review list` | None | CLI only |
| `asec debug worker run show` | `GET /control-plane/tasks/<task_id>` only when task scope is known | Partial |
| `asec debug worker run list` | `GET /control-plane/queue` (project/status filtered) | Partial |
| `asec debug worker subloop show` | None | CLI only |
| `asec debug worker subloop list` | None | CLI only |
| `asec debug worker subloop attempts` | None | CLI only |
| `asec debug worker team show` | `GET /control-plane/worker-teams/<team_id>/inspect` | Equivalent |
| `asec debug worker team list` | `GET /control-plane/queue` (team rows only in mixed response) | Partial |
| `asec debug worker team tasks` | `GET /control-plane/worker-teams/<team_id>/inspect` | Partial |
| `asec debug worker team task show` | None | CLI only |
| `asec debug worker team review show` | `GET /control-plane/worker-teams/<team_id>/inspect` (summary only) | Partial |
| `asec debug worker team review list` | `GET /control-plane/queue` (review rows only in mixed response) | Partial |
| `asec debug worker team review apply` | `POST /control-plane/unblock/worker-teams/<team_id>/apply-review` | Equivalent |
| `asec debug worker team task complete` | None | CLI only |
| `asec debug worker dispatch run` | None | CLI only |
| `asec debug worker dispatch show` | `GET /control-plane/queue` (mixed queue) | Partial |
| `asec debug worker dispatch list` | `GET /control-plane/queue` (mixed queue) | Partial |
| `asec debug worker path-expansion show` | None | CLI only |
| `asec debug worker path-expansion list` | None | CLI only |
| `asec debug worker path-expansion revoke` | None | CLI only |

## API Coverage Summary

The current API is suitable for graph navigation, queue inspection, evidence
inspection, benchmark summaries, ticking, and selected unblock actions. It is
not yet a replacement for the full CLI.

The largest missing API domains are:

1. project, requirements, architecture, and sprint-plan mutations;
2. worker creation, execution, retry, and detailed subloop inspection;
3. tools, allowlists, capabilities, and path-expansion controls;
4. filtered audit, runtime-log, approval, lock, and model-invocation views;
5. code-map and product-validation operations.

These should be added behind domain service APIs and represented in the graph
control plane. The UI should consume those APIs rather than reproduce CLI
handlers or query the database directly.
