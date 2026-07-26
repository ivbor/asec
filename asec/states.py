from __future__ import annotations

import json
import sqlite3
from typing import Any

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
    return bool(task_missing_capabilities(conn, task_id))


def task_missing_capabilities(conn: sqlite3.Connection, task_id: str) -> list[str]:
    task = conn.execute("SELECT required_capabilities, project_id FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    required = json.loads(task["required_capabilities"])
    if not required:
        return []
    rows = conn.execute(
        "SELECT name, status FROM capabilities WHERE (project_id = ? OR project_id IS NULL) AND name IN (%s)"
        % ",".join("?" for _ in required),
        (task["project_id"], *required),
    ).fetchall()
    available = {row["name"] for row in rows if row["status"] == "available"}
    return sorted(name for name in required if name not in available)


def task_missing_capabilities_without_waiver(conn: sqlite3.Connection, task_id: str) -> list[str]:
    return [
        capability
        for capability in task_missing_capabilities(conn, task_id)
        if not _has_execution_capability_waiver(conn, task_id, capability)
    ]


def _has_execution_capability_waiver(conn: sqlite3.Connection, task_id: str, capability: str) -> bool:
    rows = conn.execute(
        """
        SELECT reason, metadata
        FROM approvals
        WHERE target_type = 'capability_waiver'
          AND target_id = ?
          AND decision = 'approved'
        ORDER BY created_at DESC
        """,
        (task_id,),
    ).fetchall()
    for row in rows:
        if not row["reason"] or not row["reason"].strip():
            continue
        metadata = json.loads(row["metadata"])
        if metadata.get("capability") != capability:
            continue
        if metadata.get("action") in {"implement_missing_capability", "analyze_alternatives"}:
            return True
    return False


def task_has_approval(conn: sqlite3.Connection, task_id: str) -> bool:
    row = conn.execute(
        "SELECT id FROM reviews WHERE task_id = ? AND verdict = 'approve' LIMIT 1",
        (task_id,),
    ).fetchone()
    return row is not None


def task_has_required_test_evidence(conn: sqlite3.Connection, task_id: str) -> bool:
    task = conn.execute("SELECT test_expectations FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    expectations = json.loads(task["test_expectations"])
    if not expectations:
        return True
    rows = conn.execute(
        """
        SELECT tr.arguments
        FROM tool_requests tr
        JOIN tool_results result ON result.tool_request_id = tr.id
        WHERE tr.task_id = ?
          AND tr.tool_name = 'test_command'
          AND tr.status = 'succeeded'
          AND result.exit_code = 0
        """,
        (task_id,),
    ).fetchall()
    passed_commands = []
    for row in rows:
        arguments = json.loads(row["arguments"])
        command = arguments.get("command", [])
        if isinstance(command, list):
            passed_commands.append(" ".join(str(part) for part in command))
    return all(any(expectation in command for command in passed_commands) for expectation in expectations)


def validate_worker_dispatch_readiness(conn: sqlite3.Connection, task_id: str) -> dict[str, Any]:
    return _validate_task_execution_context(
        conn,
        task_id,
        allowed_statuses={"ready"},
        status_error="worker dispatch requires task status ready",
    )


def validate_task_tool_execution_readiness(
    conn: sqlite3.Connection,
    task_id: str,
    *,
    allowed_statuses: set[str] | None = None,
) -> dict[str, Any]:
    allowed = allowed_statuses or {"ready", "running"}
    return _validate_task_execution_context(
        conn,
        task_id,
        allowed_statuses=allowed,
        status_error="task-scoped tool execution requires task status " + " or ".join(sorted(allowed)),
    )


def _validate_task_execution_context(
    conn: sqlite3.Connection,
    task_id: str,
    *,
    allowed_statuses: set[str],
    status_error: str,
) -> dict[str, Any]:
    task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    if task["status"] not in allowed_statuses:
        raise ValueError(status_error)
    missing_without_waiver = task_missing_capabilities_without_waiver(conn, task_id)
    if missing_without_waiver:
        raise ValueError(
            "task execution requires available capabilities or explicit waiver: "
            + ", ".join(missing_without_waiver)
        )
    if not task["context_bundle_id"]:
        raise ValueError("task execution requires assembled code intelligence context bundle")
    if task["sprint_id"] is None:
        return {
            "task_id": task_id,
            "project_id": task["project_id"],
            "sprint_plan_id": None,
            "ready": True,
            "warnings": ["task is not linked to a sprint plan"],
        }
    sprint_plan = conn.execute("SELECT * FROM sprint_plans WHERE id = ?", (task["sprint_id"],)).fetchone()
    if sprint_plan is None:
        raise ValueError(f"sprint plan not found: {task['sprint_id']}")
    if sprint_plan["status"] != "approved":
        raise ValueError("worker dispatch requires approved sprint plan")
    approval = conn.execute(
        """
        SELECT id FROM approvals
        WHERE target_type = 'sprint_plan'
          AND target_id = ?
          AND decision = 'approved'
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (task["sprint_id"],),
    ).fetchone()
    if approval is None:
        raise ValueError("worker dispatch requires sprint approval ledger evidence")
    candidate = conn.execute(
        """
        SELECT id FROM sprint_task_candidates
        WHERE sprint_plan_id = ?
          AND promoted_task_id = ?
          AND status = 'promoted'
        LIMIT 1
        """,
        (task["sprint_id"], task_id),
    ).fetchone()
    if candidate is None:
        raise ValueError("worker dispatch requires promoted sprint task candidate")
    return {
        "task_id": task_id,
        "project_id": task["project_id"],
        "sprint_plan_id": task["sprint_id"],
        "sprint_approval_id": approval["id"],
        "sprint_task_candidate_id": candidate["id"],
        "ready": True,
        "warnings": [],
    }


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
    if new_status == "ready":
        missing_without_waiver = task_missing_capabilities_without_waiver(conn, task_id)
        if missing_without_waiver:
            raise ValueError(
                "task cannot move to ready with missing capabilities without explicit waiver: "
                + ", ".join(missing_without_waiver)
            )
    if new_status == "running":
        validate_worker_dispatch_readiness(conn, task_id)
    if new_status == "merged" and not task_has_approval(conn, task_id):
        raise ValueError("task cannot move to merged without approval review")
    if new_status == "merged" and not task_has_required_test_evidence(conn, task_id):
        raise ValueError("task cannot move to merged without passing test evidence")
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
