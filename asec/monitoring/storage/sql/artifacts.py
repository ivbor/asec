INSERT_ARTIFACT = """
INSERT INTO artifacts
    (id, project_id, task_id, artifact_type, content_ref, content_hash, created_by, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_ARTIFACT_BY_ID = "SELECT * FROM artifacts WHERE id = ?"

SELECT_ARTIFACTS_FILTERED = "SELECT * FROM artifacts {where} ORDER BY created_at"

SELECT_TASKS_WITH_CONTEXT_BUNDLES = """
SELECT id, project_id, context_bundle_id
FROM tasks
WHERE context_bundle_id IS NOT NULL {project_filter}
ORDER BY updated_at
"""
