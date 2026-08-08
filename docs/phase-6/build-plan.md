# Phase 6 Build Plan

This plan defines supervised worker execution and engineering-lead review/audit workflows.

## Build Principles

1. Treat workers as supervised task executors, not autonomous repo owners.
2. Reuse Phase 5 context bundles before any implementation action.
3. Reuse Phase 4 tool execution for all filesystem/test actions.
4. Reuse Phase 3 model error taxonomy for all worker/review model calls.
5. Keep engineering-lead recommendations distinct from operator decisions.
6. Make worker attempts replayable through artifacts and audit events.
7. Convert audit findings into proposed tasks, not direct edits.
8. Keep executable task queue admission operator-owned; agents may create/refine draft candidates only within role boundaries.
9. Start deterministic; add model assistance after schemas and gates are stable.

## Proposed Modules

```text
asec/workers/
  __init__.py
  runs.py
  results.py
  reviews.py
  audits.py
```

Alternative: keep modules flat under `asec/` if that better matches existing patterns during implementation.

## Worker Run Model

Recommended fields:

1. `id`
2. `task_id`
3. `project_id`
4. `context_bundle_id`
5. `status`
6. `attempt_number`
7. `plan_ref`
8. `result_ref`
9. `tool_request_ids`
10. `model_invocation_ids`
11. `started_by`
12. `started_at`
13. `submitted_at`
14. `completed_at`
15. `metadata`

Suggested statuses:

```text
created
planning
executing
blocked
submitted_for_review
reviewed
accepted
changes_requested
rejected
```

## Worker Plan

The first implementation can accept a deterministic/manual plan payload.

Required plan fields:

1. Task summary.
2. Context bundle ID.
3. Ranked paths considered.
4. Intended files to inspect/edit.
5. Tests expected to run.
6. Risks or open questions.

## Worker Result Package

Required result fields:

1. Worker run ID.
2. Task ID.
3. Changed files.
4. Tool request/result references.
5. Tests run.
6. Test status.
7. Failure summaries.
8. Acceptance criteria coverage.
9. Deviations from plan.
10. Unresolved questions.

## Engineering-Lead Review

Review input:

1. Task record.
2. Context bundle.
3. Worker plan.
4. Worker result package.
5. Tool traces.
6. Test evidence.
7. Relevant code intelligence facts.

Review output:

1. Verdict: `accept`, `request_changes`, `reject`, `escalate`.
2. Findings.
3. Required changes.
4. Risks.
5. Follow-up task proposals.
6. Review evidence references.

Operator decision remains separate and should create approval/audit evidence.

## Code Audit Workflow

Code audits are engineering-lead activities triggered by substantial accumulated change.

Suggested triggers:

1. Manual operator request.
2. Phase close.
3. Accepted worker run count threshold.
4. Changed-file count threshold.
5. Cross-ownership change threshold.
6. Repeated failures in the same area.

Audit input:

1. Changed files since last audit.
2. Context/ranking data for affected areas.
3. Code symbols, dependencies, descriptions, and ownership hints.
4. Test evidence.
5. Previous review findings.

Audit output:

1. Findings by severity.
2. Inefficiency/dead-code/legacy-code candidates.
3. Abstraction concerns: missing or unnecessary abstractions.
4. Single-use helper candidates.
5. Follow-up task proposals.
6. No-action-needed verdict when appropriate.

## Error Handling Plan

1. Tool execution errors reuse Phase 4 tool result error classes.
2. Model invocation errors reuse Phase 3 model error classes.
3. Worker run failures should classify coordination failures separately only if existing failures are insufficient.
4. Any new error class must be introduced with docs and tests in the same pass.

## Implementation Order

1. Add worker run/result storage. Done.
2. Add worker run create/show/list helpers. Done.
3. Enforce task readiness and context bundle requirement. Done for worker run creation.
4. Add worker result package artifact creation. Done.
5. Link worker runs to Phase 4 tool requests/results. Done for validated tool request IDs in result packages.
6. Add engineering-lead worker review records. Done by linking existing review records to worker runs.
7. Add operator decision flow. Done for worker-run outcome decisions and approval/audit records.
8. Add task lifecycle transitions around worker start, result submission, and operator decision. Done.
9. Add integration test for approved task -> worker result -> review -> operator decision -> task state. Done.
10. Add code audit trigger records. Done for pending triggers after accepted-run and changed-file thresholds.
11. Add manual code audit result package. Done for manual and triggered engineering-lead audit reports.
12. Add follow-up task proposal helper. Done for code audit proposals and worker-review required changes.
13. Add optional model-assisted prompts and model-call tests. Worker implementation, worker result summary, engineering-lead worker review, engineering-lead code audit, and follow-up proposal prompts have static/replay/live model-call test support and CLI commands. Code-audit coverage includes both follow-up-recommended and no-action-needed outcomes.
14. Add supervised worker execution command. Done with `asec worker run execute`, which creates a worker run, invokes the configured worker model, records invocation evidence, snapshots changed files, and submits the worker result for review.
15. Teach engineering-lead audit follow-up guidance to propose parallel-safe task batches when independent work can run concurrently. Done through `parallel_group`, explicit dependencies, and non-overlapping ownership rules.
16. Add parallel dispatcher. Done with `asec worker dispatch run`, which selects ready tasks with non-overlapping owned paths, respects task dependencies, takes path locks, starts worker executions concurrently up to `--max-workers`, and reports skipped tasks without forcing unsafe overlap.
17. Add git worktree isolation for worker execution. Done for dispatched workers by default, with owned-path copy-back into the main workspace and `--no-worktree-isolation` as an explicit escape hatch. Single worker execution can opt in with `worker run execute --worktree-isolation`.
18. Enforce the Phase 4 edit loop. Done by default for worker execution: workers must return `tool_execution_requests`, the supervisor creates/runs Phase 4 tool requests, feeds tool traces back to the worker for a bounded loop, direct model filesystem edits are reported as failures, non-read-only requests outside the configured repo root fail explicitly, and `--allow-direct-edits` is an explicit escape hatch.
19. Add local orchestrator server loop. Done with `asec server tick`, `asec server run`, and `asec server status`; the loop scans stale code maps, assembles planned-task context, moves dispatchable tasks to ready, optionally dispatches ready workers, creates deterministic engineering-lead implementation reviews for previously submitted implementation results, evaluates code-audit triggers, and keeps operator acceptance as a separate gate.
20. Add runtime logging infrastructure before relying on the server loop. Done with `runtime_logs`, full-payload `runtime_log` artifacts, `asec runtime-log list/show`, main tick/node-step logs, and Phase 4 tool request/execution logs with short redacted argument summaries.
21. Add dev infrastructure integration path. Done with Docker compose services for the ASEC dev container, Redis broker, PostgreSQL, and a logging sidecar that writes broker messages to stdout and file. The tool probes the known dev PostgreSQL address, uses the PostgreSQL adapter when the service and optional driver are available, and falls back to SQLite otherwise. The local broker remains active; Redis publishing is deferred until runtime logs have a live consumer or task volume requires cross-process event collection.
22. Add worker blocker escalation packages. Done with optional `blocker_report` payloads in worker results, model-executor extraction from structured worker output, and `asec worker blocker propose-follow-up` for engineering-lead/operator-facing draft sprint task candidates. Workers still cannot create, promote, or dispatch tasks directly.
23. Add compact engineering-lead related-work context. First deterministic slice done with `asec.engineering_lead`: review and blocker-handling nodes can receive a bounded related-work packet containing source task lineage, sibling worker runs, existing blocker reports, existing draft candidates, overlapping owned paths, and matching blocker types. The packet classifies items as unrelated, related, duplicate, same-task attempt, or superseding without sending an unbounded project task dump.
24. Add blocker-triage node helper. First deterministic slice done with `triage_worker_result`, which recommends reject for transport-only attempts, request changes for pre-structured ownership blockers, follow-up creation for structured blocker reports, and implementation review for changed-file results.
25. Expose deterministic engineering-lead worker triage for operator inspection. Done with read-only `asec lead worker triage --worker-run-id <run-id> --sprint-plan-id <plan-id>`, which prints the recommendation and compact related-work packet without creating reviews, decisions, or task candidates.
26. Add server handling for structured worker blockers. Done for submitted worker runs linked to a sprint plan: the orchestrator creates one linked draft follow-up candidate from a structured blocker report and leaves operator promotion as a separate queue gate.
27. Move transport-failure and pre-structured ownership-blocker handling into triage review. Done: the orchestrator now creates engineering-lead triage reviews for transport/init failures and legacy ownership blockers, using review verdicts while preserving operator reject/request-changes decisions as a separate gate.
28. Add dynamic worker write-scope expansion. Done for the first slice: workers can request additional in-repo write paths through structured result payloads, team-lead local review evaluates the argumentation, safe non-conflicting requests can be approved for retry, approved paths become effective task ownership for write/edit tools, and denied/operator-required requests include actionable feedback.

## Acceptance Criteria

1. A worker run cannot start without a ready task and context bundle.
2. Worker actions cannot bypass Phase 4 tools.
3. Worker results are reviewable through stored artifacts.
4. Engineering-lead review is required before acceptance.
5. Operator acceptance/rejection is auditable.
6. Code audit findings do not directly execute changes.
7. The phase has integration coverage across task, context, worker, tools, review, and operator decision.
8. Parallel dispatch starts only dependency-clear tasks with non-overlapping path ownership and emits one reviewable worker result per task.
9. Parallel workers run in isolated git worktrees by default and copy back only files inside the task's owned paths.
10. Worker result changed files come from executed Phase 4 write/edit requests unless direct edits were explicitly allowed.
11. Enforced worker execution fails clearly if the model attempts write/edit/test-command access outside the configured repo root.
12. Local server automation advances deterministic ready work, creates deterministic implementation and triage reviews, and creates linked draft blocker follow-ups, but does not approve sprints, promote candidates, waive capabilities, accept/reject worker results, or merge.
13. Server and tool activity is inspectable through runtime logs with compact fields for filtering and artifact refs for full payload detail.
14. Worker blockers are preserved as review evidence and can become linked draft candidates without bypassing operator queue admission.
15. Engineering-lead review can distinguish unrelated work from duplicate or related blocker/task chains using compact lineage and overlap evidence before proposing follow-up work.
16. Dev compose infrastructure provides Redis, PostgreSQL, a mounted ASEC container, stdout/file logging, PostgreSQL adapter selection, and explicit SQLite fallback reporting.
17. Dynamic path expansion is explicit: in-repo, non-conflicting, team-lead-approved expansion can proceed locally, while conflicting or poorly justified requests remain blocked or escalate to the operator.
