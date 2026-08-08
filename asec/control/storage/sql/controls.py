INSERT_APPROVAL = """
INSERT INTO approvals
    (id, target_type, target_id, project_id, task_id, decision, actor, reason,
     metadata, artifact_id, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_APPROVALS_BASE = "SELECT * FROM approvals"

SELECT_APPROVAL_BY_WORKER_RUN_DECISION = """
SELECT *
FROM approvals
WHERE id = ? AND target_type = ? AND target_id = ?
"""

SELECT_LOCK_BY_KEY = "SELECT 1 FROM locks WHERE key = ?"

INSERT_LOCK = """
INSERT INTO locks (key, owner, acquired_at, expires_at)
VALUES (?, ?, ?, ?)
"""

DELETE_LOCK_BY_KEY_AND_OWNER = "DELETE FROM locks WHERE key = ? AND owner = ?"

DELETE_EXPIRED_LOCKS = "DELETE FROM locks WHERE expires_at IS NOT NULL AND expires_at <= ?"

SELECT_LOCKS = "SELECT * FROM locks ORDER BY key"
