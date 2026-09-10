"""Terminal result handling for worker-team internal task dispatch.

This module records one worker-team task's subloop result, updates the parent
team when all internal tasks are terminal, aggregates blockers/failures, and
returns the parent task to ready when more internal work remains.
"""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3

from ..monitoring.artifacts import now, read_artifact
from ..monitoring.audit import record_event
from ..monitoring.storage.repositories.artifacts import get_artifact
from ..runtime.config import Config
from .dispatch_team_recovery import reconcile_terminal_running_team_tasks, team_task_status_from_subloop_status
from .storage.repositories import worker_dispatcher as dispatcher_repo
from .subloop_results import WorkerSubloopRunResult
from .worker_teams import (
    aggregate_worker_team_result,
    complete_worker_team,
    complete_worker_team_task,
    consolidate_worker_team_blockers,
    list_worker_team_tasks,
)


def handle_worker_team_without_ready_tasks(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
) -> bool:
    reconcile_terminal_running_team_tasks(conn, config, worker_team_id=worker_team_id)
    team_tasks = list_worker_team_tasks(conn, worker_team_id)
    statuses = {_effective_terminal_status(task) for task in team_tasks}
    if not team_tasks:
        complete_worker_team(conn, config, worker_team_id=worker_team_id, status="failed", actor="team_lead")
        return True
    if "running" in statuses:
        raise ValueError("worker team has a running internal task but no ready pending task")
    if "blocked" in statuses:
        consolidate_worker_team_blockers(conn, config, worker_team_id=worker_team_id, status="blocked", actor="team_lead")
        aggregate_worker_team_result(conn, config, worker_team_id=worker_team_id, status="blocked", actor="team_lead")
        complete_worker_team(conn, config, worker_team_id=worker_team_id, status="blocked", actor="team_lead")
        return True
    if "failed" in statuses:
        consolidate_worker_team_blockers(conn, config, worker_team_id=worker_team_id, status="failed", actor="team_lead")
        aggregate_worker_team_result(conn, config, worker_team_id=worker_team_id, status="failed", actor="team_lead")
        complete_worker_team(conn, config, worker_team_id=worker_team_id, status="failed", actor="team_lead")
        return True
    if statuses == {"succeeded"}:
        aggregate_worker_team_result(conn, config, worker_team_id=worker_team_id, status="succeeded", actor="team_lead")
        complete_worker_team(conn, config, worker_team_id=worker_team_id, status="succeeded", actor="team_lead")
        return True
    return False


def record_worker_team_slice_result(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    worker_team_id: str,
    worker_team_task_id: str,
    result: WorkerSubloopRunResult,
    actor: str,
) -> None:
    latest_execution = result.attempt_results[-1].worker_execution if result.attempt_results else None
    result_ref = latest_execution.result_ref if latest_execution is not None else None
    terminal = team_task_status_from_subloop_status(result.status)
    blocker = _team_task_blocker(conn, config, latest_execution)
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=worker_team_task_id,
        status=terminal,
        worker_subloop_id=result.worker_subloop_id,
        result_ref=result_ref,
        blocker=blocker,
        actor="team_lead",
    )
    team_tasks = list_worker_team_tasks(conn, worker_team_id)
    current_team_task = next((task for task in team_tasks if task["id"] == worker_team_task_id), None)
    if terminal == "succeeded" and _is_parent_validation_task(current_team_task):
        for pending_task in [task for task in team_tasks if task["status"] == "pending"]:
            complete_worker_team_task(
                conn,
                config,
                worker_team_task_id=pending_task["id"],
                status="skipped",
                blocker="superseded by passing parent validation",
                actor="team_lead",
            )
        team_tasks = list_worker_team_tasks(conn, worker_team_id)
    pending = [task for task in team_tasks if task["status"] == "pending"]
    running = [task for task in team_tasks if task["status"] == "running"]
    if terminal == "succeeded" and pending:
        return_parent_task_to_ready(conn, config, task_id=task_id, actor=actor)
        return
    if running:
        return
    statuses = {_effective_terminal_status(task) for task in team_tasks}
    if statuses == {"succeeded"}:
        team_status = "succeeded"
    elif "blocked" in statuses:
        team_status = "blocked"
    elif "failed" in statuses:
        team_status = "failed"
    else:
        return
    if team_status in {"blocked", "failed"}:
        consolidate_worker_team_blockers(
            conn,
            config,
            worker_team_id=worker_team_id,
            status=team_status,
            actor="team_lead",
        )
    aggregate_worker_team_result(conn, config, worker_team_id=worker_team_id, status=team_status, actor="team_lead")
    complete_worker_team(conn, config, worker_team_id=worker_team_id, status=team_status, actor="team_lead")


def _team_task_blocker(
    conn: DatabaseConnection,
    config: Config,
    execution: object | None,
) -> str | None:
    """Persist structured blocker types alongside legacy failure text."""
    if execution is None:
        return None
    failures = list(getattr(execution, "failures", []) or [])
    result_ref = getattr(execution, "result_ref", None)
    blocker_type = None
    if result_ref:
        artifact = get_artifact(conn, str(result_ref))
        if artifact is not None:
            try:
                payload = json.loads(read_artifact(config, artifact["content_ref"]))
            except (OSError, TypeError, ValueError, KeyError):
                payload = {}
            blocker_report = payload.get("blocker_report") if isinstance(payload, dict) else None
            if isinstance(blocker_report, dict) and blocker_report.get("blocker_type"):
                blocker_type = str(blocker_report["blocker_type"])
    parts = []
    if blocker_type:
        parts.append(f"blocker_type:{blocker_type}")
    parts.extend(str(failure) for failure in failures if str(failure).strip())
    return "; ".join(parts) or None


def _is_parent_validation_task(task: dict[str, object] | None) -> bool:
    if not isinstance(task, dict):
        return False
    metadata = task.get("metadata")
    return isinstance(metadata, dict) and metadata.get("validation_scope") == "parent"


def _effective_terminal_status(task: dict[str, object]) -> str:
    if task["status"] == "skipped" and str(task.get("blocker") or "").startswith(
        ("superseded by team-lead replan", "superseded by passing parent validation")
    ):
        return "succeeded"
    return str(task["status"])


def return_parent_task_to_ready(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    actor: str,
) -> None:
    task = dispatcher_repo.get_task_status(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    if task["status"] != "ready":
        dispatcher_repo.set_task_ready(conn, task_id=task_id, updated_at=now())
        record_event(
            conn,
            config,
            actor=actor,
            event_type="task.transitioned",
            target_type="task",
            target_id=task_id,
            metadata={"from": task["status"], "to": "ready", "reason": "worker_team_internal_task_completed"},
        )
