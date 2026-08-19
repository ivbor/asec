SELECT_TOOL_REQUEST_STATUS_BY_ID = "SELECT status, approval_status, tool_name FROM tool_requests WHERE id = ?"

SELECT_TASK_BY_ID = """
SELECT tasks.*, projects.repo_path AS repo_path
FROM tasks
JOIN projects ON projects.id = tasks.project_id
WHERE tasks.id = ?
"""

SELECT_ARTIFACT_BY_ID = "SELECT * FROM artifacts WHERE id = ?"

SELECT_WORKER_RUN_INVOCATION_IDS_BY_ID = "SELECT model_invocation_ids FROM worker_runs WHERE id = ?"

UPDATE_WORKER_RUN_INVOCATION_IDS = "UPDATE worker_runs SET model_invocation_ids = ? WHERE id = ?"
