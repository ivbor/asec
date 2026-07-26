# Phase 6 Implementation Slice

This is the smallest useful deterministic implementation slice for supervised worker execution and engineering-lead review.

## Objective

Create an auditable implementation attempt record that consumes a ready task and Phase 5 context bundle, coordinates Phase 4 tool usage, and produces a reviewable worker result package.

## Suggested First Build

1. Add worker run schema and model. Done.
2. Add worker run create/list/show helpers. Done.
3. Require task existence, task readiness, and `context_bundle_id`. Done for worker run creation using existing task execution readiness gates.
4. Store worker plan artifact before execution. Done for optional initial plan payloads.
5. Link worker run to tool request IDs created during the run. Done for submitted result packages with task/project validation.
6. Add worker result package artifact with changed files, tool traces, test evidence, failures, and notes. Done.
7. Add engineering-lead worker review schema or reuse/extend review records for worker result packages. Done by reusing task reviews and linking them to worker runs.
8. Add operator accept/request-changes/reject approval flow. Done for reviewed worker runs with approval ledger records and worker-run outcome status.
9. Add task transition integration for reviewed worker results. Done for worker start, result submission, and operator accept/request-changes/reject decisions.
10. Add code audit trigger records after accepted worker runs. Done for pending trigger records after accepted-run and changed-file thresholds.
11. Add engineering-lead code audit result package for triggered/manual audits. Done with `code_audits` records and `code_audit_report` artifacts.
12. Add proposed follow-up task creation from review/audit findings. Done for code audit follow-up proposals and worker-review required changes.
13. Add CLI/helper inspection for worker runs and review packages. Done for worker run/result/review/operator-decision commands and code-audit trigger/report/follow-up commands.
14. Add integration test from approved task -> context bundle -> worker run -> tool execution -> result package -> engineering-lead review -> operator decision. Done.

## Minimal CLI Commands

```text
asec worker run create
asec worker run show
asec worker run list
asec worker result submit
asec worker review create
asec worker review list
asec worker run decide
asec code-audit trigger evaluate
asec code-audit trigger show
asec code-audit trigger list
asec code-audit report create
asec code-audit report show
asec code-audit report list
asec code-audit follow-up create
```

The exact command names should follow the current `asec` CLI structure.

## Storage Recommendation

Likely new tables:

1. `worker_runs`
2. `worker_run_tools` or JSON-linked tool request IDs
3. `worker_reviews` if existing `reviews` is not sufficient
4. `code_audits`
5. `code_audit_findings`

Recommended artifacts:

1. Worker plan.
2. Worker result package.
3. Engineering-lead review package.
4. Code audit report.
5. Follow-up task proposal bundle.

## First Acceptance Tests

1. Worker run cannot start without a task.
2. Worker run cannot start without a context bundle unless explicitly waived.
3. Worker run records the context bundle ID it used.
4. Worker run can link Phase 4 tool requests/results. Done for tool request IDs in result packages.
5. Worker result package stores changed files, tests, failures, and notes. Done.
6. Engineering-lead review is required before operator acceptance. Done.
7. Operator acceptance creates approval/audit evidence and advances task state. Done.
8. Request-changes keeps task open and records required changes. Done by moving the task to `changes_requested` after operator decision.
9. Code audit trigger fires after configured substantial-change threshold. Done for default accepted-run and changed-file thresholds.
10. Code audit findings can propose follow-up tasks without automatically executing them. Done by creating draft sprint task candidates linked to the source audit proposal. Worker-review required changes can also become linked draft sprint task candidates.

## Phase 6 Non-Goals

1. No unsupervised merge.
2. No deployment automation.
3. No arbitrary shell execution outside Phase 4 tools.
4. No code deletion directly from audits.
5. No full lifecycle semantic drift scoring; that remains deferred until later lifecycle phases.
6. No cross-process worker scheduler.
