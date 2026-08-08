INSERT_CAPABILITY_CHECK_REPORT = """
INSERT INTO capability_check_reports
    (id, sprint_plan_id, project_id, available_capabilities, missing_capabilities,
     waived_capabilities, ready, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_CAPABILITY_CHECK_REPORT_BY_ID = "SELECT * FROM capability_check_reports WHERE id = ?"

SELECT_CAPABILITY_CHECK_REPORTS_BASE = "SELECT * FROM capability_check_reports"

SELECT_REQUIRED_CAPABILITIES_FOR_SPRINT_PLAN = """
SELECT required_capabilities FROM sprint_task_candidates WHERE sprint_plan_id = ?
"""

SELECT_AVAILABLE_CAPABILITIES_FOR_PROJECT = """
SELECT name FROM capabilities
WHERE (project_id = ? OR project_id IS NULL)
  AND status = 'available'
  AND name IN ({placeholders})
"""
