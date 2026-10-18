SELECT_TASK_BY_ID = "SELECT * FROM tasks WHERE id = ?"

INSERT_WORKER_TEAM = """
INSERT INTO worker_teams
    (id, task_id, project_id, status, team_lead_role, max_internal_tasks,
     started_by, started_at, completed_at, metadata)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_WORKER_TEAM_BY_ID = "SELECT * FROM worker_teams WHERE id = ?"

SELECT_WORKER_TEAMS_FILTERED = "SELECT * FROM worker_teams {where} ORDER BY started_at"

SELECT_WORKER_TEAM_METADATA_BY_ID = "SELECT metadata FROM worker_teams WHERE id = ?"

SELECT_WORKER_TEAM_TASK_COUNT = "SELECT COUNT(*) AS count FROM worker_team_tasks WHERE worker_team_id = ?"

INSERT_WORKER_TEAM_TASK = """
INSERT INTO worker_team_tasks
    (id, worker_team_id, task_id, project_id, sequence, title, goal, status,
     owned_paths, acceptance_criteria, test_expectations, dependencies,
     assigned_role, worker_subloop_id, result_ref, blocker, started_at,
     completed_at, metadata)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

UPDATE_WORKER_TEAM_STATUS = "UPDATE worker_teams SET status = ? WHERE id = ?"

UPDATE_WORKER_TEAM_REOPEN = "UPDATE worker_teams SET status = ?, completed_at = NULL WHERE id = ?"

UPDATE_WORKER_TEAM_METADATA = "UPDATE worker_teams SET metadata = ? WHERE id = ?"

SELECT_WORKER_TEAM_TASK_BY_ID = "SELECT * FROM worker_team_tasks WHERE id = ?"

SELECT_WORKER_TEAM_TASKS_FOR_TEAM = """
SELECT * FROM worker_team_tasks
WHERE worker_team_id = ?
ORDER BY sequence
"""

SELECT_WORKER_TEAM_MAX_SEQUENCE = "SELECT COALESCE(MAX(sequence), 0) AS max_sequence FROM worker_team_tasks WHERE worker_team_id = ?"

SELECT_WORKER_TEAM_TASKS_FILTERED = "SELECT * FROM worker_team_tasks WHERE {where} ORDER BY sequence"

SELECT_WORKER_TEAM_TASK_OWNER_BY_ID = "SELECT worker_team_id FROM worker_team_tasks WHERE id = ?"

UPDATE_WORKER_TEAM_TASK_COMPLETION = """
UPDATE worker_team_tasks
SET status = ?, worker_subloop_id = ?, result_ref = ?, blocker = ?, completed_at = ?
WHERE id = ?
"""

UPDATE_WORKER_TEAM_COMPLETION = "UPDATE worker_teams SET status = ?, completed_at = ? WHERE id = ?"

SELECT_WORKER_SUBLOOP_METADATA_BY_ID = "SELECT metadata FROM worker_subloops WHERE id = ?"

UPDATE_WORKER_SUBLOOP_METADATA = "UPDATE worker_subloops SET metadata = ? WHERE id = ?"

UPDATE_WORKER_TEAM_TASK_STATUS_STARTED = """
UPDATE worker_team_tasks
SET status = ?, started_at = COALESCE(started_at, ?)
WHERE id = ?
"""

UPDATE_WORKER_TEAM_TASK_RETRY_PENDING = """
UPDATE worker_team_tasks
SET status = 'pending',
    worker_subloop_id = NULL,
    result_ref = NULL,
    blocker = NULL,
    started_at = NULL,
    completed_at = NULL
WHERE id = ?
"""

UPDATE_WORKER_TEAM_TASK_METADATA = "UPDATE worker_team_tasks SET metadata = ? WHERE id = ?"

UPDATE_WORKER_TEAM_TASK_SKIPPED_FOR_REPLAN = """
UPDATE worker_team_tasks
SET status = 'skipped',
    blocker = ?,
    completed_at = ?
WHERE id = ?
"""
