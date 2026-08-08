# Phase 2 Build Plan

This plan defines the first implementation pass for architecture artifacts.

## Build Principles

1. Do deterministic schema and lifecycle work before model-generated architecture.
2. Require approved requirements before architecture approval.
3. Keep ADRs structured and auditable.
4. Require engineering-lead review before human approval.
5. Record team boundaries for future sprint planning, but do not enforce them yet.
6. Reuse the approval ledger and audit system.
7. Keep Phase 2 independent from worker execution.

## Proposed File Tree

```text
asec/
  architecture.py
  architecture_reviews.py
  team_boundaries.py
  models.py
  cli.py
  storage/schema.sql
tests/
  test_architecture.py
  test_architecture_reviews.py
  test_team_boundaries.py
```

## Schema Additions

`architecture_packages`

Recommended fields:

1. `id`
2. `project_id`
3. `requirements_history_id`
4. `status`
5. `summary`
6. `stack_direction`
7. `data_model_direction`
8. `api_boundaries`
9. `testing_strategy`
10. `deployment_assumptions`
11. `security_assumptions`
12. `observability_assumptions`
13. `integration_list`
14. `approved_by`
15. `approved_at`
16. `created_at`
17. `updated_at`

`architecture_reviews`

Recommended fields:

1. `id`
2. `architecture_package_id`
3. `reviewer_role`
4. `verdict`
5. `findings`
6. `required_changes`
7. `risks`
8. `created_at`

`team_boundaries`

Recommended fields:

1. `id`
2. `architecture_package_id`
3. `name`
4. `responsibilities`
5. `owned_paths`
6. `interfaces`
7. `dependencies`
8. `risks`
9. `created_at`

## Module Responsibilities

`asec/architecture.py`

1. Create/list/show architecture packages.
2. Update package fields.
3. Create/list architecture decisions.
4. Enforce approval guards.
5. Mark packages stale when needed.

`asec/architecture_reviews.py`

1. Create architecture reviews.
2. Validate review verdicts.
3. List reviews for a package.

`asec/team_boundaries.py`

1. Create team boundaries.
2. Validate responsibilities and interfaces.
3. List package boundaries.

`asec/cli.py`

Add `architecture` command group.

## Build Order

1. Add models. Done.
2. Add schema tables and migrations. Done.
3. Add architecture package create/list/show. Done.
4. Add architecture package update. Done.
5. Add ADR creation/listing/status updates. Done.
6. Add architecture review records. Done.
7. Add team boundary records. Done.
8. Add package approval guard. Done.
9. Add CLI commands.
10. Add docs and tests.

## Verification

Run:

```bash
python -m pytest
```

## Exit Criteria

1. Approved requirements can produce an architecture package.
2. Architecture package approval is blocked without review and ADRs.
3. Approval creates audit and approval records.
4. Team boundaries are available for Phase 3 sprint planning.
