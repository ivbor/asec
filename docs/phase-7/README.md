# Phase 7

Phase 7 introduces review, merge, and failure triage around accepted worker outputs. Phase 6 can produce reviewable implementation attempts; Phase 7 decides whether those attempts are safe to merge, how failures should be classified, and when remediation tasks should be created.

## Current Status

Phase 7 is implemented.

Phase 6 is closed with supervised worker run/result storage, engineering-lead review, operator decisions, code audits, follow-up proposals, deterministic model-call tests, and live model checks.

## Phase 7 Goal

Prevent low-quality, incompatible, or failed worker output from accumulating by adding a deterministic merge-readiness gate, consistent failure triage, and explicit reconciliation tasks for conflicts or unresolved issues.

## Target Deliverables

1. Merge readiness records linked to worker runs, reviews, tool evidence, task state, and operator decisions.
2. Deterministic merge gate that blocks bad outputs before merge.
3. Failure triage taxonomy for task, worker, tool, test, dependency, scope, and merge failures.
4. Failure report artifacts with actionable retry/split/reformulate/escalate recommendations.
5. Conflict detection and reconciliation task proposal flow.
6. Post-merge validation evidence.
7. Engineering-lead review support for merge readiness and failure triage.
8. CLI inspection commands for merge readiness, triage reports, and reconciliation proposals.
9. Deterministic replay and opt-in live model model-call test coverage for merge readiness and failure triage.
10. Static/replay model-call test coverage for model-assisted review or triage prompts introduced in this phase.
11. Integration coverage from reviewed worker result to merge-ready/blocked/triaged outcome.

## Documents

1. `foundations.md` defines review, merge, and failure-triage boundaries.
2. `gap-analysis.md` tracks the delta from Phase 6.
3. `open-questions.md` records decisions needed before and during implementation.
4. `risk-register.md` lists quality, merge, and triage risks.
5. `implementation-slice.md` proposes the smallest useful Phase 7 build.
6. `prompt-seeds.md` records prompt needs for merge review and failure triage.
7. `build-plan.md` defines proposed modules, storage, lifecycle, tests, and build order.

## Recommended Next Step

Close Phase 7 and begin Phase 8 planning.
