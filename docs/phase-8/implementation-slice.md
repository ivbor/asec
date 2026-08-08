# Phase 8 Implementation Slice

This is the smallest useful deterministic implementation slice for architecture drift review.

Status: deferred into V2. This slice should be implemented after worker subloops and task packaging improvements.

## Slice Goal

Create auditable drift reviews from persisted lifecycle evidence and produce operator-visible remediation proposals without changing code, requirements, ADRs, or sprint tasks directly.

## Step 1: Drift Review Model

Add drift review records with:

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
12. `created_at`

Suggested outcomes:

```text
no_drift
minor_drift
needs_remediation
needs_adr_update
needs_requirements_review
blocked
```

## Step 2: Evidence Collection

Collect deterministic signals from:

1. Approved requirements.
2. Architecture package and ADRs.
3. Team boundaries.
4. Sprint plans and tasks.
5. Accepted worker results.
6. Engineering-lead reviews.
7. Code audit records.
8. Merge-readiness checks.
9. Failure reports.
10. Post-merge validation records.
11. Code intelligence maps and dependency data.

## Step 3: Drift Rules

Initial deterministic rules should identify:

1. New dependencies without ADR or architecture reference.
2. Schema/migration changes without architecture reference.
3. Changed files outside assigned boundaries across multiple accepted runs.
4. Repeated waivers for the same boundary or failure class.
5. Accepted work missing requirement or acceptance-criteria traceability.
6. Post-merge regressions linked to architecture-sensitive files.

## Step 4: Remediation Proposals

Generate draft proposals with:

1. Source drift review ID.
2. Outcome and finding reference.
3. Project and sprint refs.
4. Owner role.
5. Owned paths.
6. Goal.
7. Acceptance criteria.
8. Test expectations.
9. Required capabilities.
10. Operator rationale.

Proposals must remain inactive until operator approval.

## Step 5: CLI

Add:

1. `asec drift review create`
2. `asec drift review show`
3. `asec drift review list`
4. `asec drift remediation propose`

## Step 6: Tests

Add tests for:

1. Drift review storage and retrieval.
2. Deterministic evidence collection.
3. Rule-based no-drift result.
4. Dependency drift detection.
5. Boundary drift detection.
6. Schema drift detection.
7. Remediation proposal generation.
8. CLI commands.
9. Integration from accepted worker results through merge readiness to drift review.
10. Model error handling for drift review model-call tests.

## Phase 8 Non-Goals

1. No automatic background scheduler in the first slice.
2. No direct code edits.
3. No direct ADR or requirements edits.
4. No numeric drift score.
5. No direct performance optimization inside drift review itself; benchmarking is handled by the V2 benchmarking plan.
