INSERT_TOOL_REQUEST = """
INSERT INTO tool_requests
    (id, project_id, task_id, requesting_agent, tool_name, arguments, working_directory,
     permission_class, schema_validation_status, lock_keys, approval_status, status, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

UPDATE_TOOL_REQUEST_APPROVAL = "UPDATE tool_requests SET approval_status = ?, status = ? WHERE id = ?"

SELECT_TOOL_REQUEST_BY_ID = "SELECT * FROM tool_requests WHERE id = ?"

SELECT_TOOL_RESULT_BY_REQUEST_ID = "SELECT * FROM tool_results WHERE tool_request_id = ?"

SELECT_TOOL_REQUEST_APPROVALS = """
SELECT * FROM approvals
WHERE target_type = 'tool_request' AND target_id = ?
ORDER BY created_at
"""

SELECT_TOOL_REQUEST_AUDIT_EVENTS = """
SELECT * FROM audit_events
WHERE target_type = 'tool_request' AND target_id = ?
ORDER BY created_at
"""

SELECT_TOOL_REQUEST_SUMMARIES = """
SELECT
    tr.*,
    result.exit_code AS result_exit_code,
    result.error_class AS result_error_class,
    result.result_summary AS result_summary,
    result.duration_ms AS result_duration_ms
FROM tool_requests tr
LEFT JOIN tool_results result ON result.tool_request_id = tr.id
{where}
ORDER BY tr.created_at
"""

UPDATE_TOOL_REQUEST_STATUS = "UPDATE tool_requests SET status = ? WHERE id = ?"

UPDATE_TOOL_REQUEST_STARTED = "UPDATE tool_requests SET status = ?, started_at = ? WHERE id = ?"

DELETE_TOOL_RESULT_BY_REQUEST_ID = "DELETE FROM tool_results WHERE tool_request_id = ?"

INSERT_TOOL_RESULT = """
INSERT INTO tool_results
    (tool_request_id, exit_code, stdout_ref, stderr_ref, result_summary, artifacts,
     error_class, duration_ms, token_usage)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

UPDATE_TOOL_REQUEST_COMPLETED = "UPDATE tool_requests SET status = ?, completed_at = ? WHERE id = ?"

SELECT_TASK_PROJECT_BY_ID = "SELECT project_id FROM tasks WHERE id = ?"

SELECT_TASK_CONTEXT_BUNDLE_BY_ID = "SELECT context_bundle_id FROM tasks WHERE id = ?"

SELECT_ARTIFACT_CONTENT_REF_BY_ID = "SELECT content_ref FROM artifacts WHERE id = ?"

SELECT_TASK_BY_ID = "SELECT id FROM tasks WHERE id = ?"
