SELECT_PROJECT_BY_ID = """
SELECT id
FROM projects
WHERE id = ?
"""

SELECT_REQUIREMENTS_EXISTS = """
SELECT 1
FROM requirements
WHERE project_id = ?
"""

INSERT_REQUIREMENTS = """
INSERT INTO requirements (project_id)
VALUES (?)
"""

SELECT_REQUIREMENTS_BY_PROJECT = """
SELECT *
FROM requirements
WHERE project_id = ?
"""

UPDATE_REQUIREMENTS_VALUES = """
UPDATE requirements SET
    target_users = ?,
    core_workflows = ?,
    data_model_expectations = ?,
    integrations = ?,
    confirmed_requirements = ?,
    assumptions = ?,
    open_questions = ?,
    acceptance_criteria = ?,
    non_functional_requirements = ?,
    out_of_scope = ?,
    summary = ?,
    approval_status = CASE WHEN approval_status = 'approved' THEN 'pending' ELSE approval_status END,
    approved_by = CASE WHEN approval_status = 'approved' THEN NULL ELSE approved_by END,
    approved_at = CASE WHEN approval_status = 'approved' THEN NULL ELSE approved_at END
WHERE project_id = ?
"""

UPDATE_REQUIREMENTS_SUMMARY = """
UPDATE requirements
SET summary = ?
WHERE project_id = ?
"""

UPDATE_REQUIREMENTS_APPROVED = """
UPDATE requirements
SET approval_status = 'approved',
    approved_by = ?,
    approved_at = ?,
    rejected_by = NULL,
    rejected_at = NULL
WHERE project_id = ?
"""

UPDATE_REQUIREMENTS_REJECTED = """
UPDATE requirements
SET approval_status = 'rejected',
    rejected_by = ?,
    rejected_at = ?,
    approved_by = NULL,
    approved_at = NULL
WHERE project_id = ?
"""

INSERT_REQUIREMENTS_HISTORY = """
INSERT INTO requirements_history
    (id, project_id, change_type, actor, changed_fields, before_values, after_values,
     approval_status_before, approval_status_after, reason, artifact_id, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_REQUIREMENTS_HISTORY_BY_PROJECT = """
SELECT *
FROM requirements_history
WHERE project_id = ?
ORDER BY created_at
"""

INSERT_PM_INTERVIEW_TURN = """
INSERT INTO pm_interview_turns
    (id, project_id, question, answer, source, origin, origin_id, purpose, metadata, created_at, answered_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_PM_INTERVIEW_TURN_BY_ID = """
SELECT *
FROM pm_interview_turns
WHERE id = ?
"""

UPDATE_PM_INTERVIEW_TURN_ANSWER = """
UPDATE pm_interview_turns
SET answer = ?, answered_at = ?
WHERE id = ?
"""

SELECT_PM_INTERVIEW_TURNS_BY_PROJECT = """
SELECT *
FROM pm_interview_turns
WHERE project_id = ?
ORDER BY created_at
"""
