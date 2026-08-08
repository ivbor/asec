INSERT_MERGE_READINESS_CHECK = """
INSERT INTO merge_readiness_checks
    (id, project_id, task_id, worker_run_id, worker_result_artifact_id,
     engineering_review_id, operator_decision_id, status, blocking_reasons,
     checks, required_test_evidence, ownership_review, tool_failure_review,
     conflict_review, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_MERGE_READINESS_CHECK_BY_ID = "SELECT * FROM merge_readiness_checks WHERE id = ?"

SELECT_MERGE_READINESS_CHECKS_BASE = "SELECT * FROM merge_readiness_checks"

SELECT_WORKER_REVIEW_FOR_RUN = """
SELECT reviews.*, worker_reviews.id AS worker_review_id
FROM worker_reviews
JOIN reviews ON reviews.id = worker_reviews.review_id
WHERE worker_reviews.worker_run_id = ? AND worker_reviews.review_id = ?
"""
