# Phase 6 Gap Analysis

This document records the Phase 6 closeout state.

## Existing Baseline

| Area | Current State | Phase 6 Need |
| --- | --- | --- |
| Tasks | Tasks have lifecycle state, owned paths, capabilities, acceptance criteria, test expectations, and context bundle IDs | Implemented: worker runs and result packages link to tasks |
| Sprint readiness | Approved sprint plans can promote task candidates; task readiness checks require capabilities and context bundles | Implemented: worker run creation requires ready/running task state and context bundle |
| Tool execution | Phase 4 supports audited bounded tools with permission, lock, ownership, and result records | Implemented: worker results consume validated Phase 4 tool request references |
| Code intelligence | Phase 5 provides ranked context bundles, symbols, dependencies, ownership hints, and unsupported paths | Implemented: worker run creation requires a context bundle |
| Review | Phase 2 has architecture reviews; Phase 0 has task review records | Implemented: engineering-lead review links to worker result packages |
| Audit | Audit events and artifacts exist | Implemented: worker lifecycle, review, audit, and follow-up paths emit audit evidence |
| Model errors | Phase 3 model error taxonomy exists | Implemented: worker, review, audit, and follow-up model-call tests reuse model error classification |

## Missing Technical Infrastructure

| Gap | Impact | Proposed Default |
| --- | --- | --- |
| No worker run record | Implemented with `worker_runs`, create/list/show helpers, attempt numbering, context bundle linkage, optional plan artifact, audit events, and task `running` transition on start | Closed |
| No worker result package | Implemented with `worker_result` artifacts linked to worker runs, tasks, changed files, tool requests, tests, failures, notes, and optional blocker reports | Closed |
| No worker planning boundary | Implemented with task context bundle requirement and optional initial plan artifact | Closed; richer plan schema can be considered in a later phase only if needed |
| No worker execution coordinator | Worker results link Phase 4 tool requests after task/project validation | Closed with `worker run execute` for one task and `worker dispatch run` for parallel-safe batches; dispatch records model invocations, snapshots changed files, submits reviewable results, skips dependency-blocked tasks, refuses overlapping owned paths, and runs dispatched workers in isolated git worktrees by default |
| Worker edits could bypass Phase 4 tool records | Worker execution now defaults to tool-loop enforcement: model output must contain Phase 4 `tool_execution_requests`; the executor runs a bounded model/tool feedback loop, records tool traces, rejects direct filesystem edits, and explicitly fails non-read-only requests outside the configured repo root | Closed; direct edits require explicit `--allow-direct-edits` |
| No implementation review package | Implemented by linking engineering-lead task reviews to submitted worker runs | Closed |
| No operator completion decision | Implemented for reviewed worker runs with accept/request-changes/reject decisions, approval records, audit events, worker-run outcome states, and task transitions to `merged`, `changes_requested`, or `failed` | Closed |
| No triggered code audit workflow | Trigger records and engineering-lead audit result packages are implemented for pending or manual audits | Closed |
| No follow-up task generation from review/audit | Implemented as proposed follow-up task candidates from code audit proposals, worker-review required changes, and worker blocker reports with suggested task candidates | Closed |
| No operational server logging | Long-running orchestration would be hard to debug from audit events alone | Closed with runtime logs for main ticks, node steps, tool requests, and tool executions; compact rows link to full payload artifacts |
| No external-service integration path for server operation | Cross-process orchestration will need a real broker, durable store option, and process logs before a daemon is worth running | Closed at the infrastructure level with Docker compose services for Redis, PostgreSQL, the dev ASEC container, a stdout/file logging sidecar, PostgreSQL adapter selection, and explicit SQLite fallback reporting; Redis publishing remains deferred |

## Missing Prompt/Model-Call Test Infrastructure

Prompts and model-call tests are implemented for:

1. Worker implementation planning.
2. Worker result summarization.
3. Engineering-lead implementation review.
4. Engineering-lead code audit.
5. Follow-up task proposal from findings.

Each model-assisted prompt has deterministic static/replay coverage, live model-call test CLI support, and reuses existing model error handling.

## Build Readiness

Phase 6 is closed. Full lifecycle semantic drift checks are intentionally deferred to Phase 8, where all lifecycle phases can be exercised together.

Engineering-lead audit guidance now requires follow-up proposals to consider parallel-safe batches instead of emitting only tiny serial tasks. Proposals may share a `parallel_group` only when owned paths do not overlap, dependencies are explicit, and shared public contracts are not edited concurrently.

Parallel dispatch is path-lock and git-worktree based. It intentionally does not merge, accept, or post-merge validate worker results; each dispatched task still moves through engineering-lead review, operator decision, merge readiness, and post-merge validation. Worktree copy-back is limited to the task's owned paths, and worker results still record out-of-scope changes separately.

Worker execution now enforces Phase 4 edit-loop evidence by default. Direct model edits are treated as invalid execution evidence unless the operator explicitly uses the direct-edit escape hatch for a local/manual run.

Runtime logs are intentionally separate from audit events. Audit events remain the durable governance ledger, while runtime logs provide operational observability for server ticks, node calls, tool requests, and tool executions.

The Docker compose stack now provides a PostgreSQL-backed execution path when the dev service and optional driver are available, with SQLite fallback when they are not. Local in-process pub/sub remains the current application broker. Redis publishing is deferred until runtime logs have a live consumer or task volume requires cross-process event collection.

Nested Codex CLI calls use an ephemeral execution mode with explicit writable runtime, cache, and temp directories under `.asec/codex-cli/`, declare that directory through `--add-dir`, and remove outer-session runtime flags before spawning. Server-dispatched live workers default to a permissive model sandbox so Codex can initialize, but permissive model sandboxes require git worktree isolation. Some managed Codex host sandboxes still block nested Codex app-server initialization before the prompt runs; in that case the server command must be launched with host-level permission, while ASEC still refuses unsafe repository actions through Phase 4 tool requests and owned-path checks.

The server now runs deterministic engineering-lead handling for previously submitted worker results. It creates approve/request-changes reviews from stored implementation evidence, triage reviews for transport/init failures and pre-structured ownership blockers, and linked draft follow-up candidates from structured blocker reports when the task has sprint-plan lineage. It does not make operator decisions, merge work, or promote follow-up candidates automatically.
