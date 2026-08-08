# Architecture Drift Control

Architecture drift control is moved from immediate Phase 8 implementation into V2 and is explicitly postponed until after 2-5 satisfactory dogfood iterations.

This is deliberate: the MVP now proves the worker loop can execute supervised code changes, but the system still needs faster worker subloops before architecture drift review can observe a realistic flow of accumulated work.

A satisfactory iteration means the system starts from PM or approved task input, decomposes work through team leads, executes worker changes, handles local review/retry, preserves useful result evidence, and reaches an operator-visible acceptance point without manual repair of the control flow.

## Goal

Detect when accepted implementation work stops matching approved requirements, ADRs, architecture boundaries, or sprint intent.

## Triggers

Initial triggers:

1. Manual operator request.
2. Multiple accepted worker runs.
3. Dependency or package manifest changes.
4. Schema or migration changes.
5. Recurring failure classes.
6. Code audit finding that indicates architecture or ownership pressure.

## Evidence

Drift review should collect:

1. Approved requirements.
2. Architecture packages and ADRs.
3. Team boundaries.
4. Sprint plans and task lineage.
5. Accepted worker runs and changed files.
6. Worker reviews and code audits.
7. Tool requests and test evidence.
8. Merge-readiness and post-merge validation records.
9. Code intelligence maps and ranked affected paths.

## Outcomes

Use discrete outcomes only:

1. `no_drift`
2. `minor_drift`
3. `needs_remediation`
4. `needs_adr_update`
5. `needs_requirements_review`
6. `blocked`

## Guardrails

1. Drift review does not edit code.
2. Drift review does not rewrite ADRs or requirements.
3. Remediation output is a draft proposal for operator approval.
4. Model-assisted review must use persisted evidence only.
5. Existing model, tool, and workflow error classes must be reused unless V2 introduces a documented new class with tests.
