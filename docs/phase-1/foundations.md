# Phase 1 Foundations and Constraints

Phase 1 turns a vague project goal into structured requirements that can be inspected, completed, approved, rejected, and historically reconstructed before architecture begins.

## Phase 1 Goal

Create a deterministic requirements control plane around the PM role.

The system should:

1. Track structured requirements.
2. Ask questions for missing requirement fields.
3. Persist interview turns.
4. Apply deterministic answers to known checklist fields.
5. Refuse approval while required fields are missing.
6. Record approval and rejection decisions.
7. Preserve history of meaningful requirements changes.

## Baseline Assumptions

1. Human approval is required before architecture.
2. The deterministic completeness checklist runs before any model judgment.
3. PM answers are not architecture decisions.
4. PM answers can update requirements only when the question maps to a known checklist field.
5. Arbitrary interview turns remain raw interview history until manually interpreted.
6. Approved requirements become pending again when edited.
7. Requirements history is stored in SQLite, not inferred from Git.
8. Prompt seeds are not trusted production agents until evaluated.

## Core Entities

### Requirements

Represents structured project understanding.

Fields:

1. `project_id`
2. `target_users`
3. `core_workflows`
4. `data_model_expectations`
5. `integrations`
6. `confirmed_requirements`
7. `assumptions`
8. `open_questions`
9. `acceptance_criteria`
10. `non_functional_requirements`
11. `out_of_scope`
12. `summary`
13. `approval_status`
14. `approved_by`
15. `approved_at`
16. `rejected_by`
17. `rejected_at`

Approval statuses:

1. `pending`
2. `approved`
3. `rejected`

### PM Interview Turn

Represents a question and optional answer.

Fields:

1. `id`
2. `project_id`
3. `question`
4. `answer`
5. `source`
6. `created_at`
7. `answered_at`

### Requirements History

Represents a meaningful requirements state change.

Fields:

1. `id`
2. `project_id`
3. `change_type`
4. `actor`
5. `changed_fields`
6. `before_values`
7. `after_values`
8. `approval_status_before`
9. `approval_status_after`
10. `reason`
11. `artifact_id`
12. `created_at`

Change types:

1. `update`
2. `approve`
3. `reject`

## Completeness Checklist

Requirements are complete only when these fields have meaningful content:

1. `target_users`
2. `core_workflows`
3. `data_model_expectations`
4. `integrations`
5. `acceptance_criteria`
6. `non_functional_requirements`
7. `assumptions`

## Gate Rules

1. Incomplete requirements cannot be approved.
2. Approved requirements become pending when meaningful fields change.
3. No-op updates do not create history rows.
4. Rejection clears approval metadata.
5. Approval and rejection create approval records and requirements history records.

## Artifacts

Phase 1 writes:

1. Audit events.
2. Approval records.
3. Requirements history artifacts.
4. PM model-call test outputs when live or replay model-call tests are run.
