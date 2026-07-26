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
8. Start deterministic; add model assistance after schemas and gates are stable.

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
13. Add optional model-assisted prompts and evals. Worker implementation, worker result summary, engineering-lead worker review, engineering-lead code audit, and follow-up proposal prompts have static/replay/live eval support and CLI commands. Code-audit coverage includes both follow-up-recommended and no-action-needed outcomes.

## Acceptance Criteria

1. A worker run cannot start without a ready task and context bundle.
2. Worker actions cannot bypass Phase 4 tools.
3. Worker results are reviewable through stored artifacts.
4. Engineering-lead review is required before acceptance.
5. Operator acceptance/rejection is auditable.
6. Code audit findings do not directly execute changes.
7. The phase has integration coverage across task, context, worker, tools, review, and operator decision.
