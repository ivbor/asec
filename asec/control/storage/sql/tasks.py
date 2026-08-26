INSERT_TASK = """
INSERT INTO tasks
    (id, project_id, sprint_id, title, goal, owner_role, status, dependencies, owned_paths,
     allowed_tools, required_capabilities, context_bundle_id, acceptance_criteria,
     test_expectations, max_attempts, attempt_count, created_at, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_PROJECT_BY_ID = "SELECT id FROM projects WHERE id = ?"

SELECT_TASK_BY_ID = "SELECT * FROM tasks WHERE id = ?"

SELECT_TASK_BY_PROJECT_TITLE_GOAL = """
SELECT * FROM tasks
WHERE project_id = ? AND title = ? AND goal = ?
ORDER BY created_at
LIMIT 1
"""

SELECT_TASK_SPRINT_ID_BY_ID = "SELECT sprint_id FROM tasks WHERE id = ?"

SELECT_TASKS_FOR_MAIN_TICK = "SELECT * FROM tasks WHERE {where} ORDER BY created_at"

COUNT_TASKS_FOR_MAIN_TICK = "SELECT COUNT(*) AS count FROM tasks WHERE {where}"

UPDATE_TASK_OWNED_PATHS = "UPDATE tasks SET owned_paths = ?, updated_at = ? WHERE id = ?"
