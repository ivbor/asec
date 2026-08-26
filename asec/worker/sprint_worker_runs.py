"""Sprint-level worker-run records for dispatcher executions."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3

from asec.monitoring.artifacts import now
from asec.monitoring.audit import record_event
from asec.runtime.config import Config
from asec.runtime.constants import SPRINT_WORKER_RUN_STATUSES
from asec.worker.dispatch_results import DispatchSkippedTask, DispatchTaskResult, sprint_worker_run_dict
from asec.worker.storage.repositories import worker_dispatcher as dispatcher_repo


def create_sprint_worker_run(
    conn: DatabaseConnection,
    config: Config,
    *,
    sprint_worker_run_id: str,
    grouping: dict[str, str | None],
    max_workers: int,
    started_by: str,
    metadata: dict[str, object],
    actor: str,
) -> None:
    timestamp = now()
    dispatcher_repo.insert_sprint_worker_run(
        conn,
        sprint_worker_run_id=sprint_worker_run_id,
        project_id=grouping["project_id"],
        sprint_plan_id=grouping["sprint_plan_id"],
        max_workers=max_workers,
        started_by=started_by,
        started_at=timestamp,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="sprint_worker_run.started",
        target_type="sprint_worker_run",
        target_id=sprint_worker_run_id,
        metadata={
            "project_id": grouping["project_id"],
            "sprint_plan_id": grouping["sprint_plan_id"],
            "max_workers": max_workers,
            "started_by": started_by,
        },
    )


def complete_sprint_worker_run(
    conn: DatabaseConnection,
    config: Config,
    *,
    sprint_worker_run_id: str,
    selected_task_ids: list[str],
    skipped_tasks: list[DispatchSkippedTask],
    task_results: list[DispatchTaskResult],
    actor: str,
) -> None:
    status = "failed" if task_results and all(result.error is not None for result in task_results) else "completed"
    timestamp = now()
    dispatcher_repo.complete_sprint_worker_run(
        conn,
        sprint_worker_run_id=sprint_worker_run_id,
        status=status,
        selected_task_ids_json=json.dumps(selected_task_ids),
        skipped_tasks_json=json.dumps([task.__dict__ for task in skipped_tasks], sort_keys=True),
        task_results_json=json.dumps([result.__dict__ for result in task_results], sort_keys=True),
        completed_at=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="sprint_worker_run.completed",
        target_type="sprint_worker_run",
        target_id=sprint_worker_run_id,
        metadata={
            "status": status,
            "selected_task_ids": selected_task_ids,
            "skipped_tasks": [task.__dict__ for task in skipped_tasks],
            "task_results": [result.__dict__ for result in task_results],
        },
    )


def get_sprint_worker_run(conn: DatabaseConnection, sprint_worker_run_id: str) -> dict[str, object]:
    row = dispatcher_repo.get_sprint_worker_run(conn, sprint_worker_run_id)
    if row is None:
        raise ValueError(f"sprint worker run not found: {sprint_worker_run_id}")
    return sprint_worker_run_dict(row)


def list_sprint_worker_runs(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    sprint_plan_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, object]]:
    if status is not None and status not in SPRINT_WORKER_RUN_STATUSES:
        raise ValueError(f"invalid sprint worker run status: {status}")
    clauses: list[str] = []
    params: list[str] = []
    for column, value in [
        ("project_id", project_id),
        ("sprint_plan_id", sprint_plan_id),
        ("status", status),
    ]:
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    rows = dispatcher_repo.list_sprint_worker_runs(conn, clauses=clauses, params=params)
    return [sprint_worker_run_dict(row) for row in rows]
