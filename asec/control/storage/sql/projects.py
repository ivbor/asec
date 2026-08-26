INSERT_PROJECT = """
INSERT INTO projects
    (id, name, description, repo_path, project_kind, status, owner, current_phase, active_sprint_id, created_at, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

LIST_PROJECTS = "SELECT * FROM projects ORDER BY created_at DESC"

SELECT_PROJECT_BY_ID = "SELECT * FROM projects WHERE id = ?"
