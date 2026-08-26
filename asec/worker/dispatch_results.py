"""Dispatch result shapes and conversions.

Dispatch execution returns worker-subloop and worker-execution results from
nested graph branches. This module keeps those return values normalized for the
dispatcher, persisted sprint-worker-run rows, and CLI/API callers.
"""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
from dataclasses import dataclass, field

from .execution_results import WorkerExecutionResult
from .subloop_results import WorkerSubloopRunResult
from .worker_subloops import list_worker_attempts


@dataclass(frozen=True)
class DispatchSkippedTask:
    task_id: str
    reason: str


@dataclass(frozen=True)
class DispatchTaskResult:
    task_id: str
    worker_run_id: str | None
    result_ref: str | None
    worker_team_id: str | None = None
    worker_team_task_id: str | None = None
    worker_subloop_id: str | None = None
    worker_subloop_status: str | None = None
    review_ids: list[str] = field(default_factory=list)
    model_invocation_ids: list[str] = field(default_factory=list)
    changed_files: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass(frozen=True)
class WorkerDispatchResult:
    sprint_worker_run_id: str | None
    selected_task_ids: list[str]
    skipped_tasks: list[DispatchSkippedTask]
    task_results: list[DispatchTaskResult]
    max_workers: int

    def to_dict(self) -> dict[str, object]:
        return {
            "sprint_worker_run_id": self.sprint_worker_run_id,
            "selected_task_ids": self.selected_task_ids,
            "skipped_tasks": [task.__dict__ for task in self.skipped_tasks],
            "task_results": [result.__dict__ for result in self.task_results],
            "max_workers": self.max_workers,
        }


def dispatch_result_from_worker_result(task_id: str, result: WorkerExecutionResult) -> DispatchTaskResult:
    return DispatchTaskResult(
        task_id=task_id,
        worker_run_id=result.worker_run_id,
        result_ref=result.result_ref,
        worker_team_id=None,
        worker_team_task_id=None,
        worker_subloop_id=None,
        worker_subloop_status=None,
        review_ids=[],
        model_invocation_ids=result.model_invocation_ids,
        changed_files=result.changed_files,
        failures=result.failures,
    )


def dispatch_result_from_subloop_result(
    conn: DatabaseConnection,
    task_id: str,
    result: WorkerSubloopRunResult,
    *,
    worker_team_id: str | None = None,
    worker_team_task_id: str | None = None,
) -> DispatchTaskResult:
    latest_execution = result.attempt_results[-1].worker_execution if result.attempt_results else None
    if latest_execution is None:
        attempts = list_worker_attempts(conn, result.worker_subloop_id)
        worker_run_id = attempts[-1]["worker_run_id"] if attempts else None
        return DispatchTaskResult(
            task_id=task_id,
            worker_run_id=worker_run_id,
            result_ref=None,
            worker_team_id=worker_team_id,
            worker_team_task_id=worker_team_task_id,
            worker_subloop_id=result.worker_subloop_id,
            worker_subloop_status=result.status,
            review_ids=result.review_ids,
        )
    return DispatchTaskResult(
        task_id=task_id,
        worker_run_id=latest_execution.worker_run_id,
        result_ref=latest_execution.result_ref,
        worker_team_id=worker_team_id,
        worker_team_task_id=worker_team_task_id,
        worker_subloop_id=result.worker_subloop_id,
        worker_subloop_status=result.status,
        review_ids=result.review_ids,
        model_invocation_ids=latest_execution.model_invocation_ids,
        changed_files=latest_execution.changed_files,
        failures=latest_execution.failures,
    )


def sprint_worker_run_dict(row: sqlite3.Row) -> dict[str, object]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "sprint_plan_id": row["sprint_plan_id"],
        "status": row["status"],
        "selected_task_ids": json.loads(row["selected_task_ids"]),
        "skipped_tasks": json.loads(row["skipped_tasks"]),
        "task_results": json.loads(row["task_results"]),
        "max_workers": row["max_workers"],
        "started_by": row["started_by"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "metadata": json.loads(row["metadata"]),
    }
