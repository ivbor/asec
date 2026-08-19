INSERT_TEST_COMMAND_ALLOWLIST_REQUEST = """
INSERT INTO test_command_allowlist_requests
    (id, project_id, task_id, tool_request_id, command, command_key, status, reason,
     requested_by, requested_at, reviewed_by, reviewed_at, approval_id, metadata)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_APPROVED_TEST_COMMAND_ALLOWLIST = """
SELECT *
FROM test_command_allowlist_requests
WHERE status = 'approved'
  AND command_key = ?
  AND project_id = ?
ORDER BY reviewed_at DESC, requested_at DESC
LIMIT 1
"""

SELECT_OPEN_TEST_COMMAND_ALLOWLIST_REQUEST = """
SELECT *
FROM test_command_allowlist_requests
WHERE status = 'requested'
  AND command_key = ?
  {project_clause}
ORDER BY requested_at DESC
LIMIT 1
"""

SELECT_TEST_COMMAND_ALLOWLIST_REQUEST_BY_ID = """
SELECT *
FROM test_command_allowlist_requests
WHERE id = ?
"""

SELECT_TEST_COMMAND_ALLOWLIST_REQUESTS_BASE = "SELECT * FROM test_command_allowlist_requests"

UPDATE_TEST_COMMAND_ALLOWLIST_REQUEST_REVIEW = """
UPDATE test_command_allowlist_requests
SET status = ?, reviewed_by = ?, reviewed_at = ?, approval_id = ?
WHERE id = ?
"""
