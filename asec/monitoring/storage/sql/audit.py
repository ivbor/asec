INSERT_AUDIT_EVENT = """
INSERT INTO audit_events
    (id, actor, event_type, target_type, target_id, metadata, artifact_id, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""

LIST_AUDIT_EVENTS = "SELECT * FROM audit_events ORDER BY created_at DESC LIMIT ?"
