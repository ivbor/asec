INSERT_WORKFLOW_GATE = """
INSERT INTO workflow_gates
    (id, project_id, task_id, gate_type, source, source_id, target_type, target_id,
     status, owner, reason, allowed_actions, recommended_action, metadata,
     created_at, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_OPEN_WORKFLOW_GATE = """
SELECT * FROM workflow_gates
WHERE project_id = ?
  AND gate_type = ?
  AND target_type = ?
  AND target_id = ?
  AND source = ?
  AND status = 'open'
"""

LIST_WORKFLOW_GATES = """
SELECT * FROM workflow_gates
WHERE (? IS NULL OR project_id = ?)
  AND (? IS NULL OR status = ?)
ORDER BY updated_at DESC, created_at DESC
LIMIT ? OFFSET ?
"""

RESOLVE_WORKFLOW_GATES_FOR_TARGET = """
UPDATE workflow_gates
SET status = 'resolved',
    resolved_at = ?,
    resolved_by = ?,
    resolution = ?,
    updated_at = ?
WHERE target_type = ?
  AND target_id = ?
  AND status = 'open'
"""

UPDATE_WORKFLOW_GATE_TOUCH = """
UPDATE workflow_gates
SET reason = ?,
    allowed_actions = ?,
    recommended_action = ?,
    metadata = ?,
    updated_at = ?
WHERE id = ?
"""
