SELECT_SPRINT_WORKER_RUN_BY_ID = "SELECT * FROM sprint_worker_runs WHERE id = ?"

SELECT_SPRINT_WORKER_RUNS_FILTERED = "SELECT * FROM sprint_worker_runs {where} ORDER BY started_at"

INSERT_SPRINT_WORKER_RUN = """
INSERT INTO sprint_worker_runs
    (id, project_id, sprint_plan_id, status, selected_task_ids,
     skipped_tasks, task_results, max_workers, started_by,
     started_at, completed_at, metadata)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

UPDATE_SPRINT_WORKER_RUN_COMPLETION = """
UPDATE sprint_worker_runs
SET status = ?, selected_task_ids = ?, skipped_tasks = ?,
    task_results = ?, completed_at = ?
WHERE id = ?
"""

SELECT_SPRINT_PLAN_PROJECT_BY_ID = "SELECT project_id FROM sprint_plans WHERE id = ?"

SELECT_WORKER_RUN_RESULT_REF_BY_ID = "SELECT result_ref FROM worker_runs WHERE id = ?"

SELECT_TERMINAL_WORKER_SUBLOOPS = """
SELECT * FROM worker_subloops
WHERE status NOT IN ('created', 'running')
ORDER BY completed_at DESC
"""

SELECT_RUNNING_WORKER_SUBLOOPS = """
SELECT * FROM worker_subloops
WHERE status = 'running'
ORDER BY started_at DESC
"""

UPDATE_WORKER_TEAM_TASK_SUBLOOP = "UPDATE worker_team_tasks SET worker_subloop_id = ? WHERE id = ?"

SELECT_TASK_PROJECT_BY_ID = "SELECT project_id FROM tasks WHERE id = ?"

SELECT_TASK_STATUS_BY_ID = "SELECT status FROM tasks WHERE id = ?"

SELECT_RUNNING_TASK_IDS = "SELECT id FROM tasks WHERE {where} ORDER BY updated_at"

SELECT_TASKS_BY_IDS = "SELECT * FROM tasks WHERE id IN ({placeholders}) ORDER BY created_at"

SELECT_CANDIDATE_TASKS = "SELECT * FROM tasks WHERE {where} ORDER BY created_at"

UPDATE_TASK_READY = "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?"

SELECT_LOCK_WORKER_PATH_KEYS = "SELECT key FROM locks WHERE key LIKE 'worker:path:%' ORDER BY key"
