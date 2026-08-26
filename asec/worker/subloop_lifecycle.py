"""Worker-subloop lifecycle records and terminal completion."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from ..runtime.constants import WORKER_SUBLOOP_STATUSES
from .path_expansions import expire_approved_path_expansions_for_task
from .storage.repositories import worker_subloops as subloop_repo
from .subloop_views import subloop_dict


def create_worker_subloop(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    max_attempts: int | None = None,
    started_by: str = "orchestrator",
    metadata: dict[str, Any] | None = None,
    actor: str = "orchestrator",
) -> str:
    task = subloop_repo.get_task(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    effective_max_attempts = max_attempts if max_attempts is not None else task["max_attempts"]
    if effective_max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")
    subloop_id = str(uuid.uuid4())
    timestamp = now()
    subloop_repo.insert_worker_subloop(
        conn,
        subloop_id=subloop_id,
        task_id=task_id,
        project_id=task["project_id"],
        max_attempts=effective_max_attempts,
        started_by=started_by,
        started_at=timestamp,
        metadata_json=json.dumps(metadata or {}, sort_keys=True),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_subloop.created",
        target_type="worker_subloop",
        target_id=subloop_id,
        metadata={
            "task_id": task_id,
            "project_id": task["project_id"],
            "max_attempts": effective_max_attempts,
            "started_by": started_by,
        },
    )
    return subloop_id


def get_worker_subloop(conn: DatabaseConnection, subloop_id: str) -> dict[str, Any]:
    row = subloop_repo.get_worker_subloop(conn, subloop_id)
    if row is None:
        raise ValueError(f"worker subloop not found: {subloop_id}")
    return subloop_dict(row)


def list_worker_subloops(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    task_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[str] = []
    for column, value in (("project_id", project_id), ("task_id", task_id), ("status", status)):
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    if status is not None and status not in WORKER_SUBLOOP_STATUSES:
        raise ValueError(f"invalid worker subloop status: {status}")
    rows = subloop_repo.list_worker_subloops(conn, clauses=clauses, params=params)
    return [subloop_dict(row) for row in rows]


def extend_worker_subloop_attempt_limit(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_subloop_id: str,
    max_attempts: int,
    actor: str = "operator",
) -> dict[str, Any]:
    subloop = subloop_repo.get_worker_subloop(conn, worker_subloop_id)
    if subloop is None:
        raise ValueError(f"worker subloop not found: {worker_subloop_id}")
    if subloop["status"] not in {"created", "running"}:
        raise ValueError(f"worker subloop attempt limit can only be extended while active, got {subloop['status']}")
    current_max_attempts = int(subloop["max_attempts"])
    if max_attempts <= current_max_attempts:
        raise ValueError(f"max_attempts must be greater than current value {current_max_attempts}")
    subloop_repo.update_worker_subloop_max_attempts(
        conn,
        worker_subloop_id=worker_subloop_id,
        max_attempts=max_attempts,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_subloop.max_attempts_extended",
        target_type="worker_subloop",
        target_id=worker_subloop_id,
        metadata={
            "task_id": subloop["task_id"],
            "project_id": subloop["project_id"],
            "previous_max_attempts": current_max_attempts,
            "max_attempts": max_attempts,
        },
    )
    updated = subloop_repo.get_worker_subloop(conn, worker_subloop_id)
    if updated is None:
        raise ValueError(f"worker subloop not found after update: {worker_subloop_id}")
    return subloop_dict(updated)


def complete_worker_subloop(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_subloop_id: str,
    status: str,
    actor: str = "orchestrator",
) -> None:
    if status not in WORKER_SUBLOOP_STATUSES - {"created", "running"}:
        raise ValueError(f"invalid terminal worker subloop status: {status}")
    subloop = subloop_repo.get_worker_subloop(conn, worker_subloop_id)
    if subloop is None:
        raise ValueError(f"worker subloop not found: {worker_subloop_id}")
    timestamp = now()
    subloop_repo.complete_worker_subloop(conn, worker_subloop_id=worker_subloop_id, status=status, completed_at=timestamp)
    expired_path_expansion_ids: list[str] = []
    if status == "succeeded":
        expired_path_expansion_ids = expire_approved_path_expansions_for_task(
            conn,
            config,
            task_id=subloop["task_id"],
            actor=actor,
        )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_subloop.completed",
        target_type="worker_subloop",
        target_id=worker_subloop_id,
        metadata={
            "task_id": subloop["task_id"],
            "project_id": subloop["project_id"],
            "status": status,
            "expired_path_expansion_ids": expired_path_expansion_ids,
        },
    )


def reopen_worker_subloop_for_retry(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_subloop_id: str,
    actor: str = "team_lead",
) -> None:
    subloop = subloop_repo.get_worker_subloop(conn, worker_subloop_id)
    if subloop is None:
        raise ValueError(f"worker subloop not found: {worker_subloop_id}")
    if subloop["status"] not in {"blocked", "failed"}:
        raise ValueError(f"worker subloop retry reopen requires terminal status, got {subloop['status']}")
    subloop_repo.reopen_worker_subloop_for_retry(conn, worker_subloop_id)
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_subloop.reopened_for_retry",
        target_type="worker_subloop",
        target_id=worker_subloop_id,
        metadata={"task_id": subloop["task_id"], "project_id": subloop["project_id"]},
    )


def prepare_task_for_subloop_retry(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    actor: str,
) -> None:
    task = subloop_repo.get_task_status(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    if task["status"] not in {"ready", "running", "needs_review", "changes_requested"}:
        raise ValueError(
            "worker subloop retry requires task status ready, running, needs_review, or changes_requested; "
            f"got {task['status']}"
        )
