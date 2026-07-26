# Phase 6

Phase 6 introduces the supervised worker implementation loop and expands the engineering lead from a narrow architecture reviewer into the lifecycle review owner for worker outputs and scheduled code audits.

## Current Status

Phase 6 is closed as a supervised worker execution, review, code-audit, and follow-up proposal phase.

Phase 5 is closed with deterministic code intelligence, context bundles, ownership hints, and context ranking. Phase 6 should consume that context instead of rediscovering repository structure through raw search.

## Phase 6 Goal

Enable a worker to take an approved, ready task, use the Phase 5 context bundle, execute bounded Phase 4 tools, record implementation evidence, and submit the result for engineering-lead review and operator decision.

## Target Deliverables

1. Worker run records linked to tasks, context bundles, tool requests, model invocations, and artifacts.
2. Worker planning step that uses the ranked context bundle before tool execution.
3. Guarded worker execution loop over existing Phase 4 tools.
4. Worker result package with changed files, test evidence, tool trace references, failure summaries, and completion notes.
5. Engineering-lead review for worker outputs before operator acceptance.
6. Operator accept/reject/request-changes decision after engineering-lead recommendation.
7. Triggered engineering-lead code audit pass after accumulated substantial changes.
8. Follow-up task creation from review or audit findings.
9. Integration coverage from approved sprint task to worker run, review, and operator decision.
10. Worker implementation prompt static and replay eval coverage.

## Documents

1. `foundations.md` defines worker/reviewer boundaries and invariants.
2. `gap-analysis.md` tracks missing implementation pieces.
3. `open-questions.md` records decisions needed before and during implementation.
4. `risk-register.md` lists worker and review risks.
5. `implementation-slice.md` proposes the smallest useful Phase 6 build.
6. `prompt-seeds.md` records prompt needs for worker planning, engineering-lead review, and code audits.
7. `build-plan.md` defines proposed modules, storage, lifecycle, tests, and build order.

## Recommended Next Step

Begin Phase 7 review, merge, and failure-triage planning. Full lifecycle semantic drift checks remain deferred to Phase 8, where the complete requirements-to-implementation-to-review feedback loop can be tested.
