# Phase 7 Implementation Slice

This is the smallest useful deterministic implementation slice for review, merge readiness, and failure triage.

## Objective

Create auditable merge-readiness and failure-triage records for reviewed worker outputs, with deterministic gates that block bad outputs before merge and produce actionable remediation proposals.

## Suggested First Build

1. Add merge-readiness schema and model. Done.
2. Add merge-readiness create/show/list helpers. Done.
3. Require worker run, worker result, engineering-lead review, and operator decision evidence. Done.
4. Gate readiness on test expectations, tool failures, ownership boundaries, and unresolved review findings. Done.
5. Add Phase 7 workflow failure taxonomy. Done.
6. Add failure report artifact creation linked to worker runs and readiness checks. Done.
7. Add failure report create/show/list helpers. Done.
8. Add deterministic failure triage from merge-readiness checks. Done.
9. Add reconciliation proposal helper for merge conflicts or blocked readiness. Done for failure reports with `create_reconciliation_task` recommendations.
10. Add post-merge validation record shape. Done.
11. Add merge-readiness CLI commands. Done for deterministic create/show/list.
12. Add integration test from accepted worker run -> merge readiness -> failure report or merge-ready outcome. Done for ready post-merge validation and conflict triage/reconciliation paths.
13. Add failure-report CLI commands. Done for explicit create/show/list and deterministic merge-readiness triage.
14. Add reconciliation CLI command. Done for `propose`.
15. Add post-merge validation CLI commands. Done for create/show/list.
16. Add deterministic model-call test prompt only after schemas are stable. Done for merge-readiness review and failure-triage review.

## Minimal CLI Commands

```text
asec merge-readiness create
asec merge-readiness show
asec merge-readiness list
```

Done for deterministic merge-readiness create/show/list.

```text
asec failure report create
asec failure report triage
asec failure report show
asec failure report list
```

Done for explicit failure-report create/show/list and deterministic merge-readiness triage.

```text
asec reconciliation propose
```

Done for reconciliation proposal creation from failure reports.

```text
asec post-merge validation create
asec post-merge validation show
asec post-merge validation list
```

Done for post-merge validation create/show/list.

The exact command names should follow the current `asec` CLI structure.

## Storage Recommendation

Likely new tables:

1. `merge_readiness_checks`
2. `failure_reports`
3. `reconciliation_proposals` if existing sprint task proposal records are not sufficient
4. `post_merge_validations`

Recommended artifacts:

1. Merge-readiness report.
2. Failure triage report.
3. Conflict/reconciliation proposal bundle.
4. Post-merge validation report.

## First Acceptance Tests

1. Merge readiness cannot be created without a worker run.
2. Merge readiness cannot pass without submitted worker result evidence.
3. Merge readiness cannot pass without engineering-lead review evidence.
4. Merge readiness cannot pass without operator acceptance evidence.
5. Merge readiness fails when required test expectations have no evidence.
6. Merge readiness fails on ownership violations without waiver evidence.
7. Failure reports store stable Phase 7 failure classes.
8. Conflict or blocked readiness can create a proposed reconciliation task, not an active task.
9. Post-merge validation records command/test evidence and final status. Done.

## Phase 7 Non-Goals

1. No automatic merge to protected branches.
2. No deployment automation.
3. No full lifecycle semantic drift scoring.
4. No architecture drift review.
5. No hidden retry loops.
6. No broad cleanup task generation without concrete failure evidence.
