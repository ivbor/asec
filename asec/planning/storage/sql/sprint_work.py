INSERT_SPRINT_PLAN = """
INSERT INTO sprint_plans
    (id, project_id, architecture_package_id, architecture_revision_id, number,
     goal, status, task_candidate_ids, capacity_budget, token_budget,
     approved_by, approved_at, created_at, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_SPRINT_PLAN_BY_ID = """
SELECT *
FROM sprint_plans
WHERE id = ?
"""

SELECT_SPRINT_PLANS_BASE = """
SELECT *
FROM sprint_plans
"""

UPDATE_SPRINT_PLAN_APPROVED = """
UPDATE sprint_plans
SET status = 'approved', approved_by = ?, approved_at = ?, updated_at = ?
WHERE id = ?
"""

SELECT_ARCHITECTURE_PACKAGE_REVISION_BY_ID = """
SELECT *
FROM architecture_package_revisions
WHERE id = ?
"""

SELECT_SPRINT_TASK_CANDIDATES_BY_PLAN = """
SELECT *
FROM sprint_task_candidates
WHERE sprint_plan_id = ?
ORDER BY created_at
"""

SELECT_LATEST_CAPABILITY_REPORT_BY_PLAN = """
SELECT *
FROM capability_check_reports
WHERE sprint_plan_id = ?
ORDER BY created_at DESC
LIMIT 1
"""

INSERT_SPRINT_TASK_CANDIDATE = """
INSERT INTO sprint_task_candidates
    (id, sprint_plan_id, project_id, team_boundary_id, title, goal, owner_role,
     owned_paths, dependencies, required_capabilities, acceptance_criteria,
     test_expectations, risk_notes, status, created_at, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_SPRINT_TASK_CANDIDATE_BY_ID = """
SELECT *
FROM sprint_task_candidates
WHERE id = ?
"""

SELECT_SPRINT_TASK_CANDIDATES_BASE = """
SELECT *
FROM sprint_task_candidates
"""

UPDATE_SPRINT_TASK_CANDIDATE_PROMOTED = """
UPDATE sprint_task_candidates
SET status = 'promoted', promoted_task_id = ?, updated_at = ?
WHERE id = ?
"""

SELECT_TEAM_BOUNDARY_BY_ID = """
SELECT *
FROM team_boundaries
WHERE id = ?
"""

SELECT_SPRINT_PLAN_TASK_CANDIDATE_IDS = """
SELECT task_candidate_ids
FROM sprint_plans
WHERE id = ?
"""

UPDATE_SPRINT_PLAN_TASK_CANDIDATE_IDS = """
UPDATE sprint_plans
SET task_candidate_ids = ?, updated_at = ?
WHERE id = ?
"""

INSERT_TEAM_BOUNDARY = """
INSERT INTO team_boundaries
    (id, architecture_package_id, name, responsibilities, owned_paths,
     interfaces, dependencies, risks, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_TEAM_BOUNDARIES_BY_ARCHITECTURE_PACKAGE = """
SELECT *
FROM team_boundaries
WHERE architecture_package_id = ?
ORDER BY created_at
"""
