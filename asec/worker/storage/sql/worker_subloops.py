SELECT_TASK_BY_ID = "SELECT * FROM tasks WHERE id = ?"

SELECT_TASK_STATUS_BY_ID = "SELECT status FROM tasks WHERE id = ?"

INSERT_WORKER_SUBLOOP = """
INSERT INTO worker_subloops
    (id, task_id, project_id, status, max_attempts, started_by,
     started_at, completed_at, metadata)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_WORKER_SUBLOOP_BY_ID = "SELECT * FROM worker_subloops WHERE id = ?"

SELECT_WORKER_SUBLOOPS_FILTERED = "SELECT * FROM worker_subloops {where} ORDER BY started_at"

SELECT_WORKER_RUN_BY_ID = "SELECT * FROM worker_runs WHERE id = ?"

INSERT_WORKER_ATTEMPT = """
INSERT INTO worker_attempts
    (id, worker_subloop_id, worker_run_id, attempt_number, status,
     review_id, critique, started_at, completed_at, metadata)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_WORKER_ATTEMPT_BY_ID = "SELECT * FROM worker_attempts WHERE id = ?"

SELECT_WORKER_ATTEMPTS_FOR_SUBLOOP = "SELECT * FROM worker_attempts WHERE worker_subloop_id = ? ORDER BY attempt_number"

SELECT_LAST_WORKER_ATTEMPT_NUMBER = """
SELECT COALESCE(MAX(attempt_number), 0) AS last_attempt
FROM worker_attempts
WHERE worker_subloop_id = ?
"""

UPDATE_WORKER_SUBLOOP_STATUS = "UPDATE worker_subloops SET status = ? WHERE id = ?"

UPDATE_WORKER_SUBLOOP_REOPEN_FOR_RETRY = """
UPDATE worker_subloops
SET status = 'running', completed_at = NULL
WHERE id = ?
"""

UPDATE_WORKER_SUBLOOP_COMPLETION = "UPDATE worker_subloops SET status = ?, completed_at = ? WHERE id = ?"

UPDATE_WORKER_SUBLOOP_METADATA = "UPDATE worker_subloops SET metadata = ? WHERE id = ?"

UPDATE_WORKER_SUBLOOP_MAX_ATTEMPTS = "UPDATE worker_subloops SET max_attempts = ? WHERE id = ?"

UPDATE_WORKER_ATTEMPT_REVIEW = """
UPDATE worker_attempts
SET status = ?, review_id = ?, critique = ?, completed_at = ?
WHERE id = ?
"""
