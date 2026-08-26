INSERT_ARCHITECTURE_PACKAGE = """
INSERT INTO architecture_packages
    (id, project_id, requirements_history_id, status, summary, stack_direction,
     data_model_direction, api_boundaries, testing_strategy, deployment_assumptions,
     security_assumptions, observability_assumptions, integration_list,
     approved_by, approved_at, created_at, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_ARCHITECTURE_PACKAGE_BY_ID = """
SELECT *
FROM architecture_packages
WHERE id = ?
"""

SELECT_ARCHITECTURE_PACKAGES = """
SELECT *
FROM architecture_packages
ORDER BY created_at DESC
"""

SELECT_ARCHITECTURE_PACKAGES_BY_PROJECT = """
SELECT *
FROM architecture_packages
WHERE project_id = ?
ORDER BY created_at DESC
"""

SELECT_LATEST_ARCHITECTURE_PACKAGE_BY_PROJECT = """
SELECT *
FROM architecture_packages
WHERE project_id = ?
ORDER BY created_at DESC
LIMIT 1
"""

UPDATE_ARCHITECTURE_PACKAGE_VALUES = """
UPDATE architecture_packages SET
    summary = ?,
    stack_direction = ?,
    data_model_direction = ?,
    api_boundaries = ?,
    testing_strategy = ?,
    deployment_assumptions = ?,
    security_assumptions = ?,
    observability_assumptions = ?,
    integration_list = ?,
    updated_at = ?
WHERE id = ?
"""

UPDATE_ARCHITECTURE_PACKAGE_APPROVED = """
UPDATE architecture_packages
SET status = 'approved', approved_by = ?, approved_at = ?, updated_at = ?
WHERE id = ?
"""

SELECT_APPROVED_ARCHITECTURE_PACKAGES_BY_PROJECT = """
SELECT id, status
FROM architecture_packages
WHERE project_id = ? AND status = 'approved'
ORDER BY created_at
"""

UPDATE_ARCHITECTURE_PACKAGE_INVALIDATED = """
UPDATE architecture_packages
SET status = 'changes_requested',
    approved_by = NULL,
    approved_at = NULL,
    updated_at = ?
WHERE id = ?
"""

UPDATE_ARCHITECTURE_PACKAGE_CHANGES_REQUESTED = """
UPDATE architecture_packages
SET status = 'changes_requested', approved_by = NULL, approved_at = NULL, updated_at = ?
WHERE id = ?
"""

INSERT_ARCHITECTURE_DECISION = """
INSERT INTO architecture_decisions
    (id, project_id, title, context, decision, consequences, alternatives_considered,
     status, owner, created_at, supersedes)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_ARCHITECTURE_DECISION_BY_ID = """
SELECT *
FROM architecture_decisions
WHERE id = ?
"""

SELECT_ARCHITECTURE_DECISIONS = """
SELECT *
FROM architecture_decisions
ORDER BY created_at DESC
"""

SELECT_ARCHITECTURE_DECISIONS_BY_PROJECT = """
SELECT *
FROM architecture_decisions
WHERE project_id = ?
ORDER BY created_at DESC
"""

UPDATE_ARCHITECTURE_DECISION_STATUS = """
UPDATE architecture_decisions
SET status = ?
WHERE id = ?
"""

SELECT_REQUIREMENTS_APPROVAL_STATUS_BY_PROJECT = """
SELECT approval_status
FROM requirements
WHERE project_id = ?
"""

SELECT_APPROVABLE_ARCHITECTURE_DECISION = """
SELECT id
FROM architecture_decisions
WHERE project_id = ? AND status IN ('proposed', 'approved')
LIMIT 1
"""

SELECT_ENGINEERING_LEAD_ARCHITECTURE_REVIEW = """
SELECT id
FROM architecture_reviews
WHERE architecture_package_id = ?
  AND (reviewer_role = 'engineering_lead' OR reviewer_role = 'engineering-lead')
LIMIT 1
"""

SELECT_PROJECT_BY_ID = """
SELECT id
FROM projects
WHERE id = ?
"""

SELECT_LATEST_REQUIREMENTS_HISTORY_ID = """
SELECT id
FROM requirements_history
WHERE project_id = ?
ORDER BY created_at DESC
LIMIT 1
"""

INSERT_ARCHITECTURE_REVIEW = """
INSERT INTO architecture_reviews
    (id, architecture_package_id, reviewer_role, verdict, findings,
     required_changes, risks, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_ARCHITECTURE_REVIEWS_BY_PACKAGE = """
SELECT *
FROM architecture_reviews
WHERE architecture_package_id = ?
ORDER BY created_at
"""

INSERT_ARCHITECTURE_PACKAGE_REVISION = """
INSERT INTO architecture_package_revisions
    (id, architecture_package_id, project_id, version, supersedes_package_id,
     requirements_history_id, approval_id, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_ARCHITECTURE_PACKAGE_REVISION_BY_ID = """
SELECT *
FROM architecture_package_revisions
WHERE id = ?
"""

SELECT_ARCHITECTURE_PACKAGE_REVISIONS_BASE = """
SELECT *
FROM architecture_package_revisions
"""

SELECT_LATEST_ARCHITECTURE_PACKAGE_APPROVAL = """
SELECT id
FROM approvals
WHERE target_type = 'architecture_package'
  AND target_id = ?
  AND decision = 'approved'
ORDER BY created_at DESC
LIMIT 1
"""

SELECT_ARCHITECTURE_PACKAGE_APPROVAL = """
SELECT id
FROM approvals
WHERE id = ?
  AND target_type = 'architecture_package'
  AND target_id = ?
  AND decision = 'approved'
"""

SELECT_ARCHITECTURE_PACKAGE_PROJECT_ID = """
SELECT project_id
FROM architecture_packages
WHERE id = ?
"""

SELECT_NEXT_ARCHITECTURE_PACKAGE_VERSION = """
SELECT COALESCE(MAX(version), 0) + 1 AS next_version
FROM architecture_package_revisions
WHERE project_id = ?
"""
