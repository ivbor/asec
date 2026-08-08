# Phase 8 Build Plan

This plan defines architecture drift review, lifecycle semantic drift checks, and remediation proposal workflows.

Status: deferred into V2. See `docs/v2/architecture-drift.md` and `docs/v2/roadmap.md`.

## Build Principles

1. Keep drift review distinct from code audit.
2. Reuse persisted records from Phases 1 through 7.
3. Run deterministic evidence collection before model-assisted review.
4. Use discrete outcomes instead of numeric confidence.
5. Generate remediation proposals, not active tasks.
6. Require operator approval for ADR, requirement, sprint, or code changes.
7. Reuse Phase 3 model errors, Phase 4 tool errors, and Phase 7 workflow failure classes.
8. Keep benchmarking in V2 alongside drift control and worker-loop speed improvements.

## Proposed Modules

```text
asec/drift_reviews.py
asec/drift_evidence.py
asec/drift_remediation.py
tests/model_calls/drift_review_runner.py
tests/model_calls/drift_review_scoring.py
```

Alternative: keep remediation proposal generation inside existing follow-up proposal helpers if that better matches implementation.

## Drift Review Model

Recommended fields:

1. `id`
2. `project_id`
3. `trigger_type`
4. `trigger_ref`
5. `scope`
6. `evidence_refs`
7. `deterministic_signals`
8. `outcome`
9. `findings`
10. `recommended_actions`
11. `operator_attention_required`
12. `remediation_proposal_ids`
13. `created_at`

Suggested trigger types:

```text
manual
scheduled
substantial_change_threshold
dependency_change
schema_change
post_merge_regression
code_audit_finding
operator_request
```

Suggested outcomes:

```text
no_drift
minor_drift
needs_remediation
needs_adr_update
needs_requirements_review
blocked
```

## Evidence Bundle

The deterministic evidence bundle should include:

1. Project and sprint refs.
2. Requirement refs and acceptance criteria refs.
3. Architecture package and ADR refs.
4. Team boundary refs.
5. Accepted worker run refs.
6. Changed files and touched paths.
7. Dependency/package manifest changes.
8. Schema/migration changes.
9. Code intelligence refs and ranked affected areas.
10. Worker review and code audit refs.
11. Merge-readiness, failure report, reconciliation, and post-merge validation refs.

## Remediation Workflow

Inputs:

1. Drift review.
2. Finding or outcome.
3. Evidence bundle.
4. Existing sprint plan when available.
5. Team boundary and owner role data.

Output:

1. Draft follow-up proposal.
2. Source drift review reference.
3. Bounded owned paths.
4. Acceptance criteria.
5. Test expectations.
6. Operator rationale.

## CLI Plan

Planned:

1. `asec drift review create`
2. `asec drift review show`
3. `asec drift review list`
4. `asec drift remediation propose`

## Error Handling Plan

1. Model invocation errors reuse Phase 3 model error classes.
2. Tool execution errors reuse Phase 4 tool result classes.
3. Workflow failures reuse Phase 7 failure classes.
4. Drift outcomes are not error classes.
5. Any new error or failure class must be introduced with docs and tests in the same pass.

## Implementation Order

This order is retained as the drift-control implementation order inside V2 after worker subloops are introduced.

1. Add V2 constants for drift triggers and outcomes.
2. Add drift review storage and model helpers.
3. Add deterministic evidence collector.
4. Add rule-based drift signal detection.
5. Add remediation proposal helper.
6. Add CLI commands for drift review and remediation proposal inspection.
7. Add integration tests from accepted worker output and merge-readiness records into drift review.
8. Add full lifecycle semantic drift replay fixtures.
9. Add engineering-lead drift review prompt/model-call test support after deterministic coverage is stable.
10. Add opt-in live model tests when replay behavior is stable.

## Acceptance Criteria

1. Drift review records are persisted and auditable.
2. Deterministic evidence links accepted implementation work to requirements, architecture, ADRs, sprint tasks, reviews, and merge outcomes.
3. New dependencies, schema changes, boundary pressure, and recurring failures are surfaced as drift signals.
4. No-drift cases can be recorded without creating remediation work.
5. Remediation proposals are draft and operator-gated.
6. Full lifecycle semantic drift model-call tests cover requirement-to-architecture-to-task-to-result-to-review-to-merge transitions.
7. Phase 8 does not bypass model error handling, tool evidence, ownership/context, worker review, operator decisions, or merge-readiness gates.
