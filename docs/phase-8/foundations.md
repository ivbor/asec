# Phase 8 Foundations and Constraints

Phase 8 is the alignment layer after implementation work has passed review and merge-readiness gates. It checks whether the system is still building the approved product in the approved architecture, not merely whether each individual task passed.

Status: deferred into V2. The MVP is considered complete with slow but functional supervised worker execution. Drift control should be implemented after V2 worker subloops reduce top-level loop overhead.

## Phase 8 Goal

Build a supervised architecture drift review loop that detects accumulated divergence from requirements, ADRs, team boundaries, and sprint intent, then proposes bounded remediation work for operator approval.

## Invariants

1. A drift review must be linked to a project.
2. A drift review must declare its trigger: scheduled, substantial change threshold, manual operator request, post-merge regression, or code audit finding.
3. A drift review must use persisted evidence from prior phases instead of unstated model memory.
4. A drift review must compare accepted work against approved requirements, approved architecture, ADRs, sprint plans, worker results, engineering reviews, code audits, and merge-readiness records when available.
5. Deterministic evidence collection must run before model-assisted judgment.
6. Model-assisted drift review must reuse Phase 3 model invocation storage and model error classes.
7. Tool failures must reuse Phase 4 tool result handling.
8. Workflow failures must reuse existing Phase 7 failure classes unless a new Phase 8 class is documented and tested in the same pass.
9. Drift review output must not modify ADRs, requirements, sprint tasks, or code directly.
10. Remediation output must be a draft proposal that remains operator-visible and approval-gated.

## Responsibility Boundary

Phase 8 owns:

1. Drift review records.
2. Drift trigger policy.
3. Deterministic alignment evidence collection.
4. ADR and requirement alignment review.
5. Full lifecycle semantic drift checks across requirements, architecture, sprint plans, implementation, review, and merge outcomes.
6. Remediation proposal generation for operator review.
7. Engineering-lead drift review prompts and model-call tests.

Phase 8 does not own:

1. Requirements interview or approval.
2. Architecture generation or ADR approval.
3. Sprint planning approval.
4. Worker execution.
5. Merge-readiness gating.
6. Automatic refactoring.
7. Automatic ADR rewrites.
8. Benchmarking; that is now part of V2 because loop speed and task overhead must be measured while the worker subgraph is improved.

## Drift Signals

Phase 8 should inspect:

1. Changed files and modules across accepted worker runs.
2. New dependencies, removed dependencies, and changed package manifests.
3. Schema or migration changes.
4. API boundary changes.
5. Ownership boundary pressure or repeated waivers.
6. Recurring failure classes from Phase 7.
7. Code audit findings from Phase 6.
8. Code intelligence changes from Phase 5.
9. ADR references and consequences.
10. Requirement and acceptance criteria references.

## Drift Outcomes

Drift review should produce one of:

1. `no_drift`
2. `minor_drift`
3. `needs_remediation`
4. `needs_adr_update`
5. `needs_requirements_review`
6. `blocked`

These outcomes are review verdicts, not direct execution commands.

## Non-Goals

1. No automatic code edits from drift findings.
2. No automatic requirement or ADR approval.
3. No unsupervised architecture replacement.
4. No numerical confidence scoring.
