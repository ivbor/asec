SELECT_TASK_PROJECT_BY_ID = "SELECT project_id FROM tasks WHERE id = ?"

SELECT_TASK_OWNED_PATHS_BY_ID = "SELECT owned_paths FROM tasks WHERE id = ?"

SELECT_WORKER_RUN_TASK_BY_ID = "SELECT task_id FROM worker_runs WHERE id = ?"

INSERT_PATH_EXPANSION_REQUEST = """
INSERT INTO path_expansion_requests
    (id, project_id, task_id, worker_run_id, requested_paths, reason,
     deliverable_ids, evidence, status, reviewed_by, review_reason,
     created_at, reviewed_at, expired_at, expiration_reason)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_PATH_EXPANSION_REQUEST_BY_ID = "SELECT * FROM path_expansion_requests WHERE id = ?"

SELECT_PATH_EXPANSION_REQUESTS_FILTERED = "SELECT * FROM path_expansion_requests {where} ORDER BY created_at"

UPDATE_PATH_EXPANSION_REVIEW = """
UPDATE path_expansion_requests
SET status = ?, reviewed_by = ?, review_reason = ?, reviewed_at = ?
WHERE id = ?
"""

UPDATE_PATH_EXPANSION_REVOCATION = """
UPDATE path_expansion_requests
SET status = 'revoked',
    reviewed_by = ?,
    review_reason = ?,
    revoked_at = ?,
    revocation_reason = ?
WHERE id = ?
"""

SELECT_APPROVED_PATH_EXPANSION_PATHS_FOR_TASK = """
SELECT requested_paths
FROM path_expansion_requests
WHERE task_id = ?
  AND status = 'approved'
ORDER BY reviewed_at, created_at
"""

SELECT_APPROVED_PATH_EXPANSIONS_FOR_TASK = """
SELECT id, requested_paths
FROM path_expansion_requests
WHERE task_id = ?
  AND status = 'approved'
ORDER BY reviewed_at, created_at
"""

UPDATE_PATH_EXPANSION_EXPIRATION = """
UPDATE path_expansion_requests
SET status = 'expired', expired_at = ?, expiration_reason = ?
WHERE id = ?
"""

SELECT_PATH_EXPANSION_PROMPT_ROWS_FOR_TASK = """
SELECT id, requested_paths, reason, deliverable_ids, evidence, status, reviewed_by, review_reason
FROM path_expansion_requests
WHERE task_id = ?
ORDER BY created_at
"""

SELECT_LOCKS_FOR_CONFLICT_CHECK = "SELECT key, owner FROM locks ORDER BY key"

SELECT_PENDING_PATH_EXPANSIONS_EXCEPT_ID = """
SELECT id, task_id, requested_paths
FROM path_expansion_requests
WHERE status = 'requested'
  AND id != ?
ORDER BY created_at
"""

SELECT_ACTIVE_TASK_OWNED_PATHS_EXCEPT_ID = """
SELECT id, owned_paths
FROM tasks
WHERE id != ?
  AND status IN ('ready', 'running', 'needs_review')
ORDER BY created_at
"""

SELECT_PENDING_PATH_EXPANSION_IDS_FOR_WORKER_RUN = """
SELECT id
FROM path_expansion_requests
WHERE worker_run_id = ?
  AND status = 'requested'
ORDER BY created_at
"""
