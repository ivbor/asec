from __future__ import annotations

import json
import sqlite3

from .artifacts import now
from .audit import record_event
from .config import Config


TASK_TRANSITIONS = {
    "planned": {"blocked", "ready", "cancelled", "superseded"},
    "blocked": {"planned", "ready", "cancelled", "superseded"},
    "ready": {"running", "blocked", "cancelled"},
    "running": {"needs_review", "failed", "blocked"},
    "needs_review": {"changes_requested", "merged", "failed"},
    "changes_requested": {"running", "failed", "cancelled"},
    "failed": {"planned", "superseded", "cancelled"},
    "merged": set(),
    "superseded": set(),
    "cancelled": set(),
}


def task_has_missing_capabilities(conn: sqlite3.Connection, task_id: str) -> bool:
    task = conn.execute("SELECT required_capabilities, project_id FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    required = json.loads(task["required_capabilities"])
    if not required:
        return False
    rows = conn.execute(
        "SELECT name, status FROM capabilities WHERE project_id = ? AND name IN (%s)"
        % ",".join("?" for _ in required),
        (task["project_id"], *required),
    ).fetchall()
    available = {row["name"] for row in rows if row["status"] == "available"}
    return any(name not in available for name in required)


def task_has_approval(conn: sqlite3.Connection, task_id: str) -> bool:
    row = conn.execute(
        "SELECT id FROM reviews WHERE task_id = ? AND verdict = 'approve' LIMIT 1",
        (task_id,),
    ).fetchone()
    return row is not None


def transition_task(
    conn: sqlite3.Connection,
    config: Config,
    *,
    task_id: str,
    new_status: str,
    actor: str = "operator",
) -> None:
    task = conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    old_status = task["status"]
    allowed = TASK_TRANSITIONS.get(old_status, set())
    if new_status not in allowed:
        raise ValueError(f"invalid task transition: {old_status} -> {new_status}")
    if new_status == "ready" and task_has_missing_capabilities(conn, task_id):
        raise ValueError("task cannot move to ready with missing capabilities")
    if new_status == "merged" and not task_has_approval(conn, task_id):
        raise ValueError("task cannot move to merged without approval review")
    conn.execute(
        "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
        (new_status, now(), task_id),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="task.transitioned",
        target_type="task",
        target_id=task_id,
        metadata={"from": old_status, "to": new_status},
    )
