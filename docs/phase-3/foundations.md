# Phase 3 Foundations and Constraints

Phase 3 consumes approved architecture and creates supervised sprint plans that can later feed worker execution.

## Phase 3 Goal

Create sprint artifacts with enough structure for safe task dispatch.

The system should:

1. Consume an approved architecture package.
2. Link sprint plans to the exact architecture package they use.
3. Decompose architecture into bounded tasks.
4. Respect team boundaries and owned paths.
5. Check required capabilities before dispatch.
6. Require human approval before worker execution.
7. Preserve auditability across sprint plans, tasks, reviews, and approvals.

## Baseline Assumptions

1. Sprint planning cannot start without Phase 2 sprint-planning readiness.
2. Sprint plans are proposals until approved.
3. Generated tasks must have owners, owned paths, acceptance criteria, and tests.
4. Team boundaries guide task ownership.
5. Capability gaps block task execution, not planning or sprint approval.
6. Worker execution remains supervised.
7. No deployment automation starts in Phase 3.
8. Architecture package versioning becomes important because sprint plans depend on architecture revisions.

## Core Entities

### Sprint Plan

Represents a proposed implementation sprint.

Recommended fields:

1. `id`
2. `project_id`
3. `architecture_package_id`
4. `architecture_revision_id`
5. `number`
6. `goal`
7. `status`
8. `task_candidate_ids`
9. `capacity_budget`
10. `token_budget`
11. `approved_by`
12. `approved_at`
13. `created_at`
14. `updated_at`

Recommended statuses:

1. `draft`
2. `under_review`
3. `approved`
4. `blocked`
5. `active`
6. `completed`
7. `cancelled`

### Sprint Task Candidate

Represents a task proposal before dispatch.

Recommended fields:

1. `id`
2. `sprint_plan_id`
3. `project_id`
4. `title`
5. `goal`
6. `owner_role`
7. `team_boundary_id`
8. `owned_paths`
9. `dependencies`
10. `required_capabilities`
11. `acceptance_criteria`
12. `test_expectations`
13. `risk_notes`
14. `status`

### Architecture Package Revision

Represents the architecture version consumed by a sprint plan.

Recommended fields:

1. `architecture_package_id`
2. `version`
3. `supersedes_package_id`
4. `created_from_requirements_history_id`
5. `approval_id`
6. `created_at`

## Gate Rules

1. Sprint planning requires approved architecture and human approval evidence.
2. Sprint plan approval requires all tasks to have owners, owned paths, acceptance criteria, and test expectations.
3. Task execution requires required capabilities to be available or explicitly waived by a human.
4. Sprint plans must link to one architecture package revision.
5. Stale architecture blocks sprint approval.
6. Worker execution cannot start from an unapproved sprint plan.
7. A missing capability waiver authorizes work to implement the capability, not silent execution without it.
8. If the system is not allowed to implement or possess a waived missing capability, it must analyze the waiver reason and propose acceptable alternatives before execution.

## Artifacts

Phase 3 should write:

1. Sprint plan snapshots.
2. Task decomposition artifacts.
3. Capability check reports.
4. Sprint approval records.
5. Architecture package revision records.
6. Worker readiness summaries.
