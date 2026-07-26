# Phase 8

Phase 8 introduces architecture drift review and full lifecycle semantic drift checks. Phase 7 can now gate reviewed worker outputs before integration; Phase 8 checks whether accumulated accepted work still matches approved requirements, ADRs, team boundaries, and sprint intent.

## Current Status

Phase 8 is planned.

Phase 7 is closed with deterministic merge readiness, failure triage, reconciliation proposals, post-merge validation records, CLI coverage, integration tests, and opt-in live model checks.

## Phase 8 Goal

Detect implementation drift before it becomes systemic by comparing accepted changes, worker reviews, code audits, code intelligence data, ADRs, requirements, and sprint plans, then produce operator-visible alignment findings or remediation proposals.

## Target Deliverables

1. Drift review records linked to project, sprint, ADRs, requirements, accepted worker runs, code audits, and merge-readiness checks.
2. Trigger policy for scheduled reviews and reviews after multiple substantial changes.
3. Deterministic drift evidence collector for dependencies, boundaries, schema changes, changed files, and accepted work summaries.
4. ADR and architecture alignment checks.
5. Full lifecycle semantic drift evals from requirements to architecture, sprint plan, worker result, review, and merge outcome.
6. Engineering-lead prompt support for drift review.
7. Remediation proposal helper that creates draft follow-up work, not active tasks.
8. CLI commands to create, inspect, list, and propose remediation from drift reviews.
9. Static, replay, deterministic integration, and opt-in live eval coverage for drift review.
10. Phase 8 docs and error-handling rules that reuse existing model, tool, and workflow failure classes.

## Documents

1. `foundations.md` defines drift-review scope and invariants.
2. `gap-analysis.md` tracks the delta from Phase 7.
3. `open-questions.md` records decisions needed before and during implementation.
4. `risk-register.md` lists drift-review risks and guardrails.
5. `implementation-slice.md` proposes the smallest useful Phase 8 build.
6. `prompt-seeds.md` records prompt and eval needs.
7. `build-plan.md` defines proposed modules, storage, lifecycle, tests, and build order.

## Recommended Next Step

Start with drift review records and deterministic evidence collection before adding model-assisted drift judgment.
