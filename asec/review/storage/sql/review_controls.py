INSERT_REVIEW = """
INSERT INTO reviews
    (id, task_id, reviewer_role, verdict, findings, required_changes, tests_reviewed,
     architecture_alignment, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_MERGE_READINESS_CHECK_BY_ID = """
SELECT *
FROM merge_readiness_checks
WHERE id = ?
"""

INSERT_POST_MERGE_VALIDATION = """
INSERT INTO post_merge_validations
    (id, project_id, task_id, worker_run_id, merge_readiness_check_id,
     commit_ref, commands_run, status, failures, artifact_refs,
     follow_up_recommendation, metadata, report_ref, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_POST_MERGE_VALIDATION_BY_ID = """
SELECT *
FROM post_merge_validations
WHERE id = ?
"""

SELECT_POST_MERGE_VALIDATIONS_BASE = """
SELECT *
FROM post_merge_validations
"""

SELECT_PROJECT_QUALITY_BENCHMARK_BY_NAME = """
SELECT id
FROM project_quality_benchmarks
WHERE project_id = ? AND name = ?
"""

INSERT_PROJECT_QUALITY_BENCHMARK = """
INSERT INTO project_quality_benchmarks
    (id, project_id, name, benchmark_type, command, minimum_percent,
     measured_package, prompts_excluded, lifecycle, created_by, metadata, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_PROJECT_QUALITY_BENCHMARK_ROW_BY_NAME = """
SELECT *
FROM project_quality_benchmarks
WHERE project_id = ? AND name = ?
"""
