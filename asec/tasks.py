from __future__ import annotations

import json
import sqlite3
import uuid

from .artifacts import now
from .audit import record_event
from .config import Config
from .models import TaskCreate


def create_task(conn: sqlite3.Connection, config: Config, task: TaskCreate, *, actor: str = "operator") -> str:
    task.validate()
    if conn.execute("SELECT id FROM projects WHERE id = ?", (task.project_id,)).fetchone() is None:
        raise ValueError(f"project not found: {task.project_id}")
    task_id = str(uuid.uuid4())
    timestamp = now()
    conn.execute(
        """
        INSERT INTO tasks
            (id, project_id, sprint_id, title, goal, owner_role, status, dependencies, owned_paths,
             allowed_tools, required_capabilities, context_bundle_id, acceptance_criteria,
             test_expectations, max_attempts, attempt_count, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            task_id,
            task.project_id,
            task.sprint_id,
            task.title,
            task.goal,
            task.owner_role,
            "planned",
            json.dumps(task.dependencies),
            json.dumps(task.owned_paths),
            json.dumps(task.allowed_tools),
            json.dumps(task.required_capabilities),
            None,
            json.dumps(task.acceptance_criteria),
            json.dumps(task.test_expectations),
            task.max_attempts,
            0,
            timestamp,
            timestamp,
        ),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="task.created",
        target_type="task",
        target_id=task_id,
        metadata={"title": task.title, "project_id": task.project_id},
    )
    return task_id


def get_task(conn: sqlite3.Connection, task_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        raise ValueError(f"task not found: {task_id}")
    return row

