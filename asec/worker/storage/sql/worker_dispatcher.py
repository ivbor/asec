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
WHERE status IN ('created', 'running')
ORDER BY started_at DESC
"""

UPDATE_WORKER_TEAM_TASK_SUBLOOP = "UPDATE worker_team_tasks SET worker_subloop_id = ? WHERE id = ?"

SELECT_TASK_PROJECT_BY_ID = "SELECT project_id FROM tasks WHERE id = ?"

SELECT_TASK_STATUS_BY_ID = "SELECT status FROM tasks WHERE id = ?"
SELECT_TASK_OWNED_PATHS_BY_ID = "SELECT owned_paths FROM tasks WHERE id = ?"

SELECT_RUNNING_TASK_IDS = "SELECT id FROM tasks WHERE {where} ORDER BY updated_at"

SELECT_TASKS_BY_IDS = "SELECT * FROM tasks WHERE id IN ({placeholders}) ORDER BY created_at"

SELECT_CANDIDATE_TASKS = "SELECT * FROM tasks WHERE {where} ORDER BY created_at"

UPDATE_TASK_STATUS = "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?"

SELECT_LOCK_WORKER_PATH_KEYS = "SELECT key FROM locks WHERE key LIKE 'worker:path:%' ORDER BY key"

SELECT_ASYNC_DISPATCH_JOB_BY_ID = "SELECT * FROM async_dispatch_jobs WHERE id = ?"

SELECT_ASYNC_DISPATCH_JOBS_FILTERED = "SELECT * FROM async_dispatch_jobs {where} ORDER BY created_at"

COUNT_ASYNC_DISPATCH_JOBS_FILTERED = "SELECT COUNT(*) AS count FROM async_dispatch_jobs {where}"

INSERT_ASYNC_DISPATCH_JOB = """
INSERT INTO async_dispatch_jobs
    (id, project_id, sprint_plan_id, status, dispatch_options,
     sprint_worker_run_id, error, requested_by, created_at,
     started_at, completed_at, metadata)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

UPDATE_ASYNC_DISPATCH_JOB_STARTED = """
UPDATE async_dispatch_jobs
SET status = 'running', started_at = ?, metadata = ?
WHERE id = ?
"""

UPDATE_ASYNC_DISPATCH_JOB_COMPLETED = """
UPDATE async_dispatch_jobs
SET status = 'completed', sprint_worker_run_id = ?, completed_at = ?, metadata = ?
WHERE id = ?
"""

UPDATE_ASYNC_DISPATCH_JOB_FAILED = """
UPDATE async_dispatch_jobs
SET status = 'failed', error = ?, completed_at = ?, metadata = ?
WHERE id = ?
"""

UPDATE_ASYNC_DISPATCH_JOB_ABANDONED = """
UPDATE async_dispatch_jobs
SET status = 'abandoned', error = ?, completed_at = ?, metadata = ?
WHERE id = ?
"""
