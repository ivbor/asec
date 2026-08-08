INSERT_FAILURE = """
INSERT INTO failures
    (id, task_id, category, summary, root_cause, owner, resolution_strategy,
     created_followup_tasks, status, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_FAILURE_BY_ID = "SELECT * FROM failures WHERE id = ?"
