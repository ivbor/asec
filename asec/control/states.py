from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from .storage.repositories import control_states as state_repo


TASK_TRANSITIONS = {
    "planned": {"blocked", "ready", "cancelled", "superseded"},
    "blocked": {"planned", "ready", "cancelled", "superseded"},
    "ready": {"running", "blocked", "cancelled"},
    "running": {"needs_review", "failed", "blocked"},
    "needs_review": {"changes_requested", "merged", "failed"},
    "changes_requested": {"ready", "running", "failed", "cancelled"},
    "failed": {"planned", "superseded", "cancelled"},
    "merged": set(),
    "superseded": set(),
    "cancelled": set(),
}


def task_has_missing_capabilities(conn: DatabaseConnection, task_id: str) -> bool:
    return bool(task_missing_capabilities(conn, task_id))


def task_missing_capabilities(conn: DatabaseConnection, task_id: str) -> list[str]:
    task = state_repo.get_task_capability_context(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    required = json.loads(task["required_capabilities"])
    if not required:
        return []
    rows = state_repo.list_capability_statuses(conn, project_id=task["project_id"], required_capabilities=required)
    available = {row["name"] for row in rows if row["status"] == "available"}
    return sorted(name for name in required if name not in available)


def task_missing_capabilities_without_waiver(conn: DatabaseConnection, task_id: str) -> list[str]:
    return [
        capability
        for capability in task_missing_capabilities(conn, task_id)
        if not _has_execution_capability_waiver(conn, task_id, capability)
    ]


def _has_execution_capability_waiver(conn: DatabaseConnection, task_id: str, capability: str) -> bool:
    rows = state_repo.list_capability_waivers(conn, task_id)
    for row in rows:
        if not row["reason"] or not row["reason"].strip():
            continue
        metadata = json.loads(row["metadata"])
        if metadata.get("capability") != capability:
            continue
        if metadata.get("action") in {"implement_missing_capability", "analyze_alternatives"}:
            return True
    return False


def task_has_approval(conn: DatabaseConnection, task_id: str) -> bool:
    return state_repo.has_approved_review(conn, task_id)


def task_has_required_test_evidence(conn: DatabaseConnection, task_id: str) -> bool:
    task = state_repo.get_task_test_expectations(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    expectations = json.loads(task["test_expectations"])
    if not expectations:
        return True
    rows = state_repo.list_passed_test_command_arguments(conn, task_id)
    passed_commands = []
    for row in rows:
        arguments = json.loads(row["arguments"])
        command = arguments.get("command", [])
        if isinstance(command, list):
            passed_commands.append(" ".join(str(part) for part in command))
    return all(any(expectation in command for command in passed_commands) for expectation in expectations)


def validate_worker_dispatch_readiness(conn: DatabaseConnection, task_id: str) -> dict[str, Any]:
    return _validate_task_execution_context(
        conn,
        task_id,
        allowed_statuses={"ready"},
        status_error="worker dispatch requires task status ready",
    )


def validate_task_tool_execution_readiness(
    conn: DatabaseConnection,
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
    conn: DatabaseConnection,
    task_id: str,
    *,
    allowed_statuses: set[str],
    status_error: str,
) -> dict[str, Any]:
    task = state_repo.get_task_execution_context(conn, task_id)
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
    sprint_plan = state_repo.get_sprint_plan_for_dispatch(conn, task["sprint_id"])
    if sprint_plan is None:
        raise ValueError(f"sprint plan not found: {task['sprint_id']}")
    if sprint_plan["status"] != "approved":
        raise ValueError("worker dispatch requires approved sprint plan")
    approval_id = state_repo.get_latest_sprint_approval_id(conn, task["sprint_id"])
    if approval_id is None:
        raise ValueError("worker dispatch requires sprint approval ledger evidence")
    candidate_id = state_repo.get_promoted_sprint_task_candidate_id(
        conn,
        sprint_plan_id=task["sprint_id"],
        task_id=task_id,
    )
    if candidate_id is None:
        raise ValueError("worker dispatch requires promoted sprint task candidate")
    return {
        "task_id": task_id,
        "project_id": task["project_id"],
        "sprint_plan_id": task["sprint_id"],
        "sprint_approval_id": approval_id,
        "sprint_task_candidate_id": candidate_id,
        "ready": True,
        "warnings": [],
    }


def transition_task(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    new_status: str,
    actor: str = "operator",
) -> None:
    old_status = state_repo.get_task_status(conn, task_id)
    if old_status is None:
        raise ValueError(f"task not found: {task_id}")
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
    state_repo.update_task_status(conn, task_id=task_id, status=new_status, updated_at=now())
    record_event(
        conn,
        config,
        actor=actor,
        event_type="task.transitioned",
        target_type="task",
        target_id=task_id,
        metadata={"from": old_status, "to": new_status},
    )
