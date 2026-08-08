# Phase 7 Build Plan

This plan defines review, merge-readiness, failure-triage, and reconciliation workflows.

## Build Principles

1. Keep merge readiness distinct from worker acceptance.
2. Reuse Phase 6 worker result, review, operator decision, audit, and follow-up records.
3. Reuse Phase 5 ownership and context bundle evidence.
4. Reuse Phase 4 tool and test evidence.
5. Reuse Phase 3 model error taxonomy for model-assisted prompts.
6. Store deterministic failure classes for workflow failures.
7. Produce proposed reconciliation tasks, not automatic active tasks.
8. Defer architecture drift review to Phase 8.

## Proposed Modules

```text
asec/merge_readiness.py
asec/failure_triage.py
asec/reconciliation.py
asec/post_merge.py
```

Alternative: keep merge and failure helpers inside existing worker/review modules if that better matches the implementation.

## Merge Readiness Model

Recommended fields:

1. `id`
2. `project_id`
3. `task_id`
4. `worker_run_id`
5. `worker_result_artifact_id`
6. `engineering_review_id`
7. `operator_decision_id`
8. `status`
9. `blocking_reasons`
10. `checks`
11. `required_test_evidence`
12. `ownership_review`
13. `tool_failure_review`
14. `conflict_review`
15. `created_at`

Suggested statuses:

```text
pending
ready
blocked
needs_reconciliation
waiver_required
superseded
```

## Failure Report Model

Required fields:

1. Failure report ID.
2. Project ID.
3. Task ID.
4. Worker run ID when available.
5. Source type: worker, tool, test, review, merge, post-merge, operator.
6. Failure class.
7. Severity.
8. Evidence references.
9. Recommended action.
10. Operator attention required.

Recommended actions:

```text
retry
split
reformulate
substitute
remove
ask_human
create_reconciliation_task
block
```

## Reconciliation Workflow

Inputs:

1. Merge-readiness check.
2. Failure report.
3. Changed files and owned paths.
4. Conflict evidence.
5. Test expectations.

Output:

1. Proposed sprint task candidate.
2. Source failure/check references.
3. Bounded owned paths.
4. Acceptance criteria.
5. Test expectations.
6. Operator rationale.

## Post-Merge Validation

Post-merge validation records should capture:

1. Merge-readiness check ID.
2. Commit/merge reference when available.
3. Commands/tests run.
4. Status.
5. Failures.
6. Artifact references.
7. Follow-up recommendation.

## CLI Status

Implemented:

1. `asec merge-readiness create`
2. `asec merge-readiness show`
3. `asec merge-readiness list`
4. `asec failure report create`
5. `asec failure report triage`
6. `asec failure report show`
7. `asec failure report list`
8. `asec reconciliation propose`
9. `asec post-merge validation create`
10. `asec post-merge validation show`
11. `asec post-merge validation list`

Remaining:

1. No Phase 7 build-plan items remain.

## Error Handling Plan

1. Model invocation errors reuse Phase 3 model error classes.
2. Tool execution errors reuse Phase 4 tool result classes.
3. Workflow failures use Phase 7 failure classes.
4. Any new error class must be introduced with docs and tests in the same pass.

## Implementation Order

1. Add Phase 7 constants for merge statuses, failure classes, and recommended actions. Done.
2. Add merge-readiness storage and model helpers. Done.
3. Add deterministic merge-readiness gate. Done.
4. Add failure report storage and model helpers. Done.
5. Add failure triage helper using deterministic rules. Done.
6. Add reconciliation proposal helper. Done.
7. Add post-merge validation records. Done.
8. Add CLI commands for merge readiness, failure reports, reconciliation proposals, and post-merge validation. Done.
9. Add integration tests across accepted worker run, merge-readiness gate, failure report, and reconciliation proposal. Done.
10. Add prompt/model-call test support for model-assisted merge review and failure triage only after deterministic coverage is stable. Done.
11. Add opt-in real Codex CLI live model tests for Phase 7 merge-readiness, failure-triage, and end-to-end model-call test chains. Done.

## Acceptance Criteria

1. Bad outputs are rejected before merge readiness succeeds.
2. Failures are classified consistently with Phase 7 workflow failure classes.
3. Merge conflicts or blocked readiness create explicit remediation proposals.
4. Post-merge validation evidence is recorded.
5. Phase 7 does not bypass Phase 3 model errors, Phase 4 tool evidence, Phase 5 ownership/context, or Phase 6 review/operator decisions.
6. Failure triage and reconciliation should reuse the Phase 6 compact related-work packet so repeated transport failures, pre-blocker ownership stops, and structured blocker reports can be grouped without overcrowding model context.
