# Phase 3 Implementation Slice

This is the smallest useful deterministic implementation slice for Phase 3.

## Objective

Create auditable sprint plans from approved architecture without starting autonomous worker execution.

## Suggested First Build

1. Add architecture package version/supersession fields or revision table. Done.
2. Add sprint plan model. Done.
3. Add sprint task candidate model. Done.
4. Add sprint plan schema and lightweight migrations. Done.
5. Implement sprint plan create/list/show. Done.
6. Implement task candidate create/list. Done.
7. Add sprint plan validation:
   - approved architecture readiness exists. Done.
   - architecture package revision is linked. Done.
   - every task has owner, owned paths, acceptance criteria, and tests. Done.
   - tasks map to team boundaries where possible
8. Add capability readiness report. Done.
9. Add sprint approval through approval ledger. Done.
10. Add CLI commands for sprint plan and approval inspection. Done.
11. Add sprint-planner prompt contract and deterministic architecture-to-sprint model-call test fixtures. Done.

## Minimal CLI Commands

```text
asec sprint plan create. Done.
asec sprint plan show. Done.
asec sprint plan list. Done.
asec sprint plan approve. Done.
asec sprint task add. Done.
asec sprint task list. Done.
asec sprint task promote. Done.
asec sprint capability-check. Done.
```

## Storage Recommendation

Continue using SQLite plus artifacts.

Suggested new tables:

1. `architecture_package_revisions`. Done.
2. `sprint_plans`. Done.
3. `sprint_task_candidates`. Done.
4. `capability_check_reports`. Done.

Reuse:

1. `architecture_packages`
2. `team_boundaries`
3. `tasks`
4. `approvals`
5. `artifacts`
6. `audit_events`

## First Acceptance Tests

1. Sprint plan cannot be created without approved architecture readiness. Done.
2. Sprint plan links to an exact architecture package revision. Done.
3. Task candidates require owner, owned paths, acceptance criteria, and tests. Done for model validation and persistence helper validation.
4. Sprint approval is blocked when task candidates are incomplete. Done.
5. Sprint approval creates approval and audit records. Done.
6. Capability readiness report identifies unavailable capabilities. Done.
7. Dispatch readiness is blocked without sprint approval. Done.
8. Approved sprint task candidates can be promoted to executable tasks. Done.
9. Task execution is blocked on missing capabilities unless an explicit implementation or alternative-analysis waiver exists. Done.
10. Sprint-planner output is regression-tested against typical architecture-to-sprint transitions. Done.

## Phase 3 Non-Goals

1. No autonomous worker execution.
2. No merge/reconciliation automation.
3. No deployment automation.
4. No dashboard.
5. No distributed execution.
6. No full lifecycle semantic drift scoring; that belongs to Phase 8 when the delivery loop exists.
