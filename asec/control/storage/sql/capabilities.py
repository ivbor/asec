SELECT_GLOBAL_CAPABILITY_BY_NAME = """
SELECT id
FROM capabilities
WHERE project_id IS NULL AND name = ?
"""

SELECT_PROJECT_CAPABILITY_BY_NAME = """
SELECT id
FROM capabilities
WHERE project_id = ? AND name = ?
"""

UPDATE_CAPABILITY = """
UPDATE capabilities SET
    kind = ?,
    status = ?,
    scope = ?,
    risk_level = ?,
    approval_required = ?,
    configured_by = ?,
    last_checked_at = ?
WHERE id = ?
"""

INSERT_CAPABILITY = """
INSERT INTO capabilities
    (id, project_id, name, kind, status, scope, risk_level, approval_required, configured_by, last_checked_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_ALL_CAPABILITIES = """
SELECT *
FROM capabilities
ORDER BY name
"""

SELECT_PROJECT_CAPABILITIES = """
SELECT *
FROM capabilities
WHERE project_id = ?
ORDER BY name
"""
