SELECT_TASK_BY_ID = """
SELECT *
FROM tasks
WHERE id = ?
"""

SELECT_READY_TEAM_PACKAGES = """
SELECT *
FROM engineering_team_plan_packages
WHERE engineering_team_plan_id = ?
ORDER BY sequence
"""

SELECT_TEAM_PLAN_PACKAGE_BY_ID = """
SELECT *
FROM engineering_team_plan_packages
WHERE id = ?
"""

UPDATE_TEAM_PLAN_PACKAGE_STARTED = """
UPDATE engineering_team_plan_packages
SET status = ?, worker_team_id = ?
WHERE id = ?
"""

UPDATE_TEAM_PLAN_PACKAGE_STATUS = """
UPDATE engineering_team_plan_packages
SET status = ?
WHERE id = ?
"""

SELECT_TEAM_PLAN_FOR_UPDATE = """
SELECT id
FROM engineering_team_plans
WHERE id = ?
FOR UPDATE
"""

SELECT_TEAM_PLAN_BY_ID = """
SELECT *
FROM engineering_team_plans
WHERE id = ?
"""

SELECT_TEAM_PLAN_PACKAGES_BY_PLAN = """
SELECT *
FROM engineering_team_plan_packages
WHERE engineering_team_plan_id = ?
ORDER BY sequence
"""

SELECT_ACTIVE_TEAM_PLAN_BY_TASK = """
SELECT *
FROM engineering_team_plans
WHERE task_id = ? AND status IN ('created', 'running')
ORDER BY created_at DESC
LIMIT 1
"""

INSERT_TEAM_PLAN = """
INSERT INTO engineering_team_plans
    (id, task_id, project_id, status, rationale, max_parallel_teams,
     created_by, model_invocation_id, created_at, metadata)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

INSERT_TEAM_PLAN_PACKAGE = """
INSERT INTO engineering_team_plan_packages
    (id, engineering_team_plan_id, task_id, project_id, sequence, title, goal,
     owned_paths, acceptance_criteria, test_expectations, dependencies,
     team_lead_role, status, worker_team_id, created_at, metadata)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_TEAM_PLAN_PACKAGE_STATUSES = """
SELECT status
FROM engineering_team_plan_packages
WHERE engineering_team_plan_id = ?
"""

UPDATE_TEAM_PLAN_STATUS = """
UPDATE engineering_team_plans
SET status = ?
WHERE id = ?
"""

SELECT_TEAM_PLAN_METADATA = """
SELECT metadata
FROM engineering_team_plans
WHERE id = ?
"""

UPDATE_TEAM_PLAN_METADATA = """
UPDATE engineering_team_plans
SET metadata = ?
WHERE id = ?
"""
