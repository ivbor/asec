SELECT_TASK_BY_ID = "SELECT * FROM tasks WHERE id = ?"

SELECT_TASK_BY_ID_FOR_UPDATE = "SELECT * FROM tasks WHERE id = ? FOR UPDATE"

SELECT_TASK_STATUS_BY_ID = "SELECT status FROM tasks WHERE id = ?"

SELECT_WORKER_RUN_BY_ID = "SELECT * FROM worker_runs WHERE id = ?"

SELECT_WORKER_RUNS_FOR_MAIN_REVIEW = "SELECT * FROM worker_runs WHERE {where} ORDER BY completed_at, started_at"

COUNT_WORKER_RUNS_BY_STATUS = "SELECT COUNT(*) AS count FROM worker_runs WHERE {where}"

SELECT_WORKER_RUNS_FILTERED = "SELECT * FROM worker_runs {where} ORDER BY started_at, attempt_number"

SELECT_LAST_WORKER_RUN_ATTEMPT_NUMBER = """
SELECT COALESCE(MAX(attempt_number), 0) AS last_attempt
FROM worker_runs
WHERE task_id = ?
"""

INSERT_WORKER_RUN = """
INSERT INTO worker_runs
    (id, task_id, project_id, context_bundle_id, status, attempt_number,
     plan_ref, result_ref, tool_request_ids, model_invocation_ids,
     started_by, started_at, submitted_at, completed_at, metadata)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

UPDATE_WORKER_RESULT_SUBMITTED = """
UPDATE worker_runs
SET status = ?, result_ref = ?, tool_request_ids = ?, submitted_at = ?
WHERE id = ?
"""

SELECT_WORKER_REVIEW_LINK_BY_RUN_ID = "SELECT id FROM worker_reviews WHERE worker_run_id = ?"

INSERT_WORKER_REVIEW_LINK = """
INSERT INTO worker_reviews
    (id, worker_run_id, review_id, policy_outcome, created_at)
VALUES (?, ?, ?, ?, ?)
"""

UPDATE_WORKER_RUN_STATUS = "UPDATE worker_runs SET status = ? WHERE id = ?"

UPDATE_WORKER_RUN_DECISION = "UPDATE worker_runs SET status = ?, completed_at = ? WHERE id = ?"

SELECT_SPRINT_PLAN_BY_ID = "SELECT * FROM sprint_plans WHERE id = ?"

SELECT_WORKER_REVIEW_FOLLOW_UP_LINK = """
SELECT sprint_task_candidate_id
FROM worker_review_follow_up_task_candidates
WHERE worker_review_id = ? AND required_change_index = ?
"""

INSERT_WORKER_REVIEW_FOLLOW_UP_LINK = """
INSERT INTO worker_review_follow_up_task_candidates
    (id, worker_review_id, sprint_task_candidate_id, required_change_index, created_at)
VALUES (?, ?, ?, ?, ?)
"""

SELECT_WORKER_BLOCKER_FOLLOW_UP_LINK = """
SELECT sprint_task_candidate_id
FROM worker_blocker_follow_up_task_candidates
WHERE worker_run_id = ? AND blocker_key = ?
"""

INSERT_WORKER_BLOCKER_FOLLOW_UP_LINK = """
INSERT INTO worker_blocker_follow_up_task_candidates
    (id, worker_run_id, sprint_task_candidate_id, blocker_key, created_at)
VALUES (?, ?, ?, ?, ?)
"""

SELECT_TOOL_REQUESTS_BY_IDS = """
SELECT id, project_id, task_id
FROM tool_requests
WHERE id IN ({placeholders})
"""

SELECT_WORKER_REVIEWS_FILTERED = """
SELECT worker_reviews.id AS worker_review_id,
       worker_reviews.worker_run_id,
       worker_reviews.policy_outcome,
       worker_reviews.created_at AS worker_review_created_at,
       reviews.*
FROM worker_reviews
JOIN reviews ON reviews.id = worker_reviews.review_id
{where}
ORDER BY worker_reviews.created_at
"""
