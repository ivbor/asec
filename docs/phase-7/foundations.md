# Phase 7 Foundations and Constraints

Phase 7 turns reviewed worker results into merge decisions, failure reports, or reconciliation work. It is the quality and compatibility boundary between implementation attempts and repository integration.

## Phase 7 Goal

Build a deterministic review, merge, and failure-triage loop that prevents bad worker output from merging and makes failed attempts actionable.

## Invariants

1. A merge-readiness check must be linked to an existing worker run.
2. A worker run must have a submitted result package before merge readiness can be evaluated.
3. Engineering-lead review and operator decision evidence must be present before merge approval.
4. Tool and test evidence must be traceable through Phase 4 result records or stored artifacts.
5. Merge readiness must respect task owned paths, changed files, and declared test expectations.
6. Failed attempts must produce classified failure reports instead of generic failure text.
7. Merge conflicts must create explicit reconciliation proposals rather than silent edits.
8. Post-merge validation must be recorded before a task is considered integrated.
9. Model-assisted triage must reuse Phase 3 model error classification.
10. Phase 7 must not perform architecture drift review; that remains Phase 8.

## Responsibility Boundary

Phase 7 owns:

1. Merge-readiness checks for worker outputs.
2. Failure triage after worker, tool, test, review, or merge failure.
3. Conflict and reconciliation proposal creation.
4. Post-merge validation evidence.
5. Engineering-lead recommendations for merge or remediation.

Phase 7 does not own:

1. Requirements gathering.
2. Architecture generation.
3. Sprint planning.
4. Tool execution internals.
5. Code intelligence extraction.
6. Unsupervised deployment.
7. Full lifecycle semantic drift review.

## Failure Classes

Phase 7 should classify operational failures into stable, monitoring-ready categories:

1. `unclear_requirements`
2. `architecture_conflict`
3. `implementation_error`
4. `test_failure`
5. `tool_failure`
6. `scope_too_large`
7. `dependency_blocked`
8. `ownership_violation`
9. `merge_conflict`
10. `post_merge_regression`
11. `operator_escalation`

These are separate from Phase 3 model invocation error classes. Model errors should keep using Phase 3 classes.

## Merge Readiness

A worker result is merge-ready only when:

1. Engineering-lead review recommends acceptance or merge.
2. Operator decision allows proceeding.
3. Changed files stay within owned paths or have explicit approval.
4. Required tests were run or explicitly waived.
5. Tool failures are absent or resolved.
6. No blocking audit, review, or dependency issue remains.
7. Conflict detection reports no unresolved conflict.

## Reconciliation Tasks

Reconciliation tasks are proposed when a worker result cannot be merged cleanly but the work is still valuable. They should include:

1. Source worker run ID.
2. Conflict or failure class.
3. Affected files.
4. Required resolution.
5. Test expectations.
6. Owner role and path boundaries.
7. Operator rationale.

## Non-Goals

1. No automatic merge to protected branches.
2. No deployment automation.
3. No architecture drift review.
4. No broad cleanup work without a concrete failure or conflict source.
5. No hidden retry loops.
