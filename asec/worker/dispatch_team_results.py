"""Terminal result handling for worker-team internal task dispatch.

This module records one worker-team task's subloop result, updates the parent
team when all internal tasks are terminal, aggregates blockers/failures, and
returns the parent task to ready when more internal work remains.
"""

from __future__ import annotations

import sqlite3

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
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
    conn: sqlite3.Connection,
    config: Config,
    *,
    worker_team_id: str,
) -> bool:
    reconcile_terminal_running_team_tasks(conn, config, worker_team_id=worker_team_id)
    team_tasks = list_worker_team_tasks(conn, worker_team_id)
    statuses = {task["status"] for task in team_tasks}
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
    conn: sqlite3.Connection,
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
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=worker_team_task_id,
        status=terminal,
        worker_subloop_id=result.worker_subloop_id,
        result_ref=result_ref,
        blocker=", ".join(latest_execution.failures) if latest_execution and latest_execution.failures else None,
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
    statuses = {task["status"] for task in team_tasks}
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


def return_parent_task_to_ready(
    conn: sqlite3.Connection,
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
