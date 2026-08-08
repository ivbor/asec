INSERT_CODE_AUDIT_TRIGGER = """
INSERT INTO code_audit_triggers
    (id, project_id, triggering_worker_run_id, status, reason,
     worker_run_ids, changed_files, metrics, created_at, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

INSERT_CODE_AUDIT = """
INSERT INTO code_audits
    (id, project_id, trigger_id, reviewer_role, verdict, report_ref,
     findings, recommendations, follow_up_proposals,
     changed_files_reviewed, worker_run_ids_reviewed, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

INSERT_CODE_AUDIT_FOLLOW_UP_TASK_CANDIDATE = """
INSERT INTO code_audit_follow_up_task_candidates
    (id, code_audit_id, sprint_task_candidate_id, proposal_index, created_at)
VALUES (?, ?, ?, ?, ?)
"""

SELECT_CODE_AUDIT_TRIGGER_BY_ID = "SELECT * FROM code_audit_triggers WHERE id = ?"

SELECT_PENDING_CODE_AUDIT_TRIGGER_BY_PROJECT = """
SELECT id FROM code_audit_triggers
WHERE project_id = ? AND status = 'pending'
ORDER BY created_at DESC
LIMIT 1
"""

SELECT_LAST_CODE_AUDIT_TRIGGER_BY_PROJECT = """
SELECT created_at FROM code_audit_triggers
WHERE project_id = ?
ORDER BY created_at DESC
LIMIT 1
"""

SELECT_CODE_AUDIT_TRIGGERS_BASE = "SELECT * FROM code_audit_triggers"

COUNT_CODE_AUDIT_TRIGGERS = "SELECT COUNT(*) AS count FROM code_audit_triggers WHERE {where}"

SELECT_CODE_AUDIT_BY_ID = "SELECT * FROM code_audits WHERE id = ?"

SELECT_CODE_AUDITS_BASE = "SELECT * FROM code_audits"

SELECT_CODE_AUDIT_BY_TRIGGER_ID = "SELECT id FROM code_audits WHERE trigger_id = ?"

SELECT_CODE_AUDIT_FOLLOW_UP_TASK_CANDIDATE = """
SELECT sprint_task_candidate_id
FROM code_audit_follow_up_task_candidates
WHERE code_audit_id = ? AND proposal_index = ?
"""

SELECT_ACCEPTED_WORKER_RUNS_BY_PROJECT = """
SELECT * FROM worker_runs
WHERE project_id = ? AND status = 'accepted'
ORDER BY completed_at, started_at
"""

SELECT_ACCEPTED_WORKER_RUNS_BY_PROJECT_AFTER = """
SELECT * FROM worker_runs
WHERE project_id = ?
  AND status = 'accepted'
  AND completed_at > ?
ORDER BY completed_at, started_at
"""

SELECT_SPRINT_PLAN_BY_ID = "SELECT * FROM sprint_plans WHERE id = ?"

UPDATE_CODE_AUDIT_TRIGGER_STATUS = "UPDATE code_audit_triggers SET status = ?, updated_at = ? WHERE id = ?"
