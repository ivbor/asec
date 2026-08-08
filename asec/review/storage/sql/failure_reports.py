INSERT_FAILURE_REPORT = """
INSERT INTO failure_reports
    (id, project_id, task_id, worker_run_id, merge_readiness_check_id,
     source_type, failure_class, severity, summary, root_cause,
     evidence_refs, recommended_action, operator_attention_required,
     metadata, status, report_ref, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_FAILURE_REPORT_BY_ID = "SELECT * FROM failure_reports WHERE id = ?"

SELECT_FAILURE_REPORTS_BASE = "SELECT * FROM failure_reports"

SELECT_FAILURE_REPORT_FOR_MERGE_CHECK = """
SELECT id
FROM failure_reports
WHERE merge_readiness_check_id = ?
  AND failure_class = ?
  AND source_type = ?
ORDER BY created_at
LIMIT 1
"""
