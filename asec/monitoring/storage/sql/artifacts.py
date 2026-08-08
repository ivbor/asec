INSERT_ARTIFACT = """
INSERT INTO artifacts
    (id, project_id, task_id, artifact_type, content_ref, content_hash, created_by, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_ARTIFACT_BY_ID = "SELECT * FROM artifacts WHERE id = ?"
