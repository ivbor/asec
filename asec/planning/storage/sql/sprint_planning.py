SELECT_ARCHITECTURE_PACKAGE_BY_ID = "SELECT * FROM architecture_packages WHERE id = ?"

SELECT_REQUIREMENTS_APPROVAL_STATUS_BY_PROJECT = "SELECT approval_status FROM requirements WHERE project_id = ?"

SELECT_APPROVED_ARCHITECTURE_PACKAGE_APPROVAL = """
SELECT id FROM approvals
WHERE target_type = 'architecture_package'
  AND target_id = ?
  AND decision = 'approved'
LIMIT 1
"""
