# Phase 2 Foundations and Constraints

Phase 2 turns approved requirements into an architecture package that can be reviewed by a human and later used for sprint planning.

## Phase 2 Goal

Create architecture artifacts with enough structure for downstream task generation.

The system should:

1. Consume approved requirements.
2. Produce architecture decisions.
3. Record alternatives and consequences.
4. Track technical constraints.
5. Define team boundaries.
6. Maintain a risk register.
7. Require human approval before sprint planning.

## Baseline Assumptions

1. Phase 2 cannot start until requirements are approved.
2. Architecture artifacts are proposals until approved.
3. Architecture decisions must include alternatives and consequences.
4. PM constraints review cannot override technical safety gates.
5. Engineering lead critique is required before human approval.
6. Architecture packages must be auditable and versioned.
7. No worker execution starts during Phase 2.
8. Model-generated architecture must remain reviewable and editable.

## Core Entities

### Architecture Package

Represents the current architecture bundle for a project.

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

Recommended statuses:

1. `draft`
2. `under_review`
3. `changes_requested`
4. `approved`
5. `superseded`
6. `rejected`

### Architecture Decision Record

Represents one architecture decision.

Fields already planned in Phase 0:

1. `id`
2. `project_id`
3. `title`
4. `context`
5. `decision`
6. `consequences`
7. `alternatives_considered`
8. `status`
9. `owner`
10. `created_at`
11. `supersedes`

### Architecture Review

Represents critique or approval input.

Recommended fields:

1. `id`
2. `architecture_package_id`
3. `reviewer_role`
4. `verdict`
5. `findings`
6. `required_changes`
7. `risks`
8. `created_at`

Verdicts:

1. `approve`
2. `request_changes`
3. `block`
4. `needs_human`

### Team Boundary

Represents a future ownership boundary for sprint planning.

Recommended fields:

1. `id`
2. `architecture_package_id`
3. `name`
4. `responsibilities`
5. `owned_paths`
6. `interfaces`
7. `dependencies`
8. `risks`

## Gate Rules

1. Architecture cannot start without approved requirements.
2. Architecture cannot be approved without at least one ADR.
3. ADRs require alternatives and consequences.
4. Architecture approval requires engineering-lead review.
5. Architecture approval creates an approval record and audit event.
6. Changing approved requirements moves approved architecture packages that depend on them to `changes_requested`.
7. Sprint planning readiness requires an approved architecture package and an approval ledger record for that package.

## Artifacts

Phase 2 should write:

1. Architecture package snapshots.
2. ADR artifacts.
3. Engineering-lead critique artifacts.
4. PM constraints review artifacts.
5. Risk register artifacts.
6. Team boundary artifacts.
7. Approval records.
