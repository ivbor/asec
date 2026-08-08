SELECT_TASK_CAPABILITY_CONTEXT = """
SELECT required_capabilities, project_id
FROM tasks
WHERE id = ?
"""

SELECT_AVAILABLE_CAPABILITIES_FOR_TASK = """
SELECT name, status
FROM capabilities
WHERE (project_id = ? OR project_id IS NULL) AND name IN ({placeholders})
"""

SELECT_CAPABILITY_WAIVERS_FOR_TASK = """
SELECT reason, metadata
FROM approvals
WHERE target_type = 'capability_waiver'
  AND target_id = ?
  AND decision = 'approved'
ORDER BY created_at DESC
"""

SELECT_APPROVED_REVIEW_FOR_TASK = """
SELECT id
FROM reviews
WHERE task_id = ? AND verdict = 'approve'
LIMIT 1
"""

SELECT_TASK_TEST_EXPECTATIONS = """
SELECT test_expectations
FROM tasks
WHERE id = ?
"""

SELECT_PASSED_TEST_COMMAND_ARGUMENTS = """
SELECT tr.arguments
FROM tool_requests tr
JOIN tool_results result ON result.tool_request_id = tr.id
WHERE tr.task_id = ?
  AND tr.tool_name = 'test_command'
  AND tr.status = 'succeeded'
  AND result.exit_code = 0
"""

SELECT_TASK_EXECUTION_CONTEXT = """
SELECT *
FROM tasks
WHERE id = ?
"""

SELECT_SPRINT_PLAN_FOR_DISPATCH = """
SELECT *
FROM sprint_plans
WHERE id = ?
"""

SELECT_LATEST_SPRINT_APPROVAL = """
SELECT id
FROM approvals
WHERE target_type = 'sprint_plan'
  AND target_id = ?
  AND decision = 'approved'
ORDER BY created_at DESC
LIMIT 1
"""

SELECT_PROMOTED_SPRINT_TASK_CANDIDATE = """
SELECT id
FROM sprint_task_candidates
WHERE sprint_plan_id = ?
  AND promoted_task_id = ?
  AND status = 'promoted'
LIMIT 1
"""

SELECT_TASK_STATUS = """
SELECT status
FROM tasks
WHERE id = ?
"""

UPDATE_TASK_STATUS = """
UPDATE tasks
SET status = ?, updated_at = ?
WHERE id = ?
"""
