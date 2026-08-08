"""Worker-subloop attempt persistence and review-state updates."""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from ..runtime.constants import WORKER_ATTEMPT_STATUSES
from .storage.repositories import worker_subloops as subloop_repo
from .subloop_views import attempt_dict


def record_worker_attempt(
    conn: sqlite3.Connection,
    config: Config,
    *,
    worker_subloop_id: str,
    worker_run_id: str,
    status: str = "started",
    metadata: dict[str, Any] | None = None,
    actor: str = "orchestrator",
) -> str:
    if status not in WORKER_ATTEMPT_STATUSES:
        raise ValueError(f"invalid worker attempt status: {status}")
    subloop = subloop_repo.get_worker_subloop(conn, worker_subloop_id)
    if subloop is None:
        raise ValueError(f"worker subloop not found: {worker_subloop_id}")
    worker_run = subloop_repo.get_worker_run(conn, worker_run_id)
    if worker_run is None:
        raise ValueError(f"worker run not found: {worker_run_id}")
    if worker_run["task_id"] != subloop["task_id"]:
        raise ValueError("worker attempt run does not belong to subloop task")
    attempt_number = subloop_repo.next_attempt_number(conn, worker_subloop_id)
    if attempt_number > subloop["max_attempts"]:
        raise ValueError("worker subloop attempt limit reached")
    attempt_id = str(uuid.uuid4())
    timestamp = now()
    subloop_repo.insert_worker_attempt(
        conn,
        attempt_id=attempt_id,
        worker_subloop_id=worker_subloop_id,
        worker_run_id=worker_run_id,
        attempt_number=attempt_number,
        status=status,
        started_at=timestamp,
        metadata_json=json.dumps(metadata or {}, sort_keys=True),
    )
    if subloop["status"] == "created":
        subloop_repo.mark_worker_subloop_running(conn, worker_subloop_id)
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_attempt.recorded",
        target_type="worker_attempt",
        target_id=attempt_id,
        metadata={
            "worker_subloop_id": worker_subloop_id,
            "worker_run_id": worker_run_id,
            "task_id": subloop["task_id"],
            "project_id": subloop["project_id"],
            "attempt_number": attempt_number,
            "status": status,
        },
    )
    return attempt_id


def update_worker_attempt_review(
    conn: sqlite3.Connection,
    config: Config,
    *,
    attempt_id: str,
    status: str,
    review_id: str | None = None,
    critique: str | None = None,
    actor: str = "engineering_lead",
) -> None:
    if status not in WORKER_ATTEMPT_STATUSES:
        raise ValueError(f"invalid worker attempt status: {status}")
    attempt = subloop_repo.get_worker_attempt(conn, attempt_id)
    if attempt is None:
        raise ValueError(f"worker attempt not found: {attempt_id}")
    timestamp = now() if status in {"succeeded", "failed", "blocked"} else None
    subloop_repo.update_worker_attempt_review(
        conn,
        attempt_id=attempt_id,
        status=status,
        review_id=review_id,
        critique=critique,
        completed_at=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_attempt.reviewed",
        target_type="worker_attempt",
        target_id=attempt_id,
        metadata={
            "worker_subloop_id": attempt["worker_subloop_id"],
            "worker_run_id": attempt["worker_run_id"],
            "attempt_number": attempt["attempt_number"],
            "status": status,
            "review_id": review_id,
        },
    )


def list_worker_attempts(conn: sqlite3.Connection, worker_subloop_id: str) -> list[dict[str, Any]]:
    rows = subloop_repo.list_worker_attempts(conn, worker_subloop_id)
    return [attempt_dict(row) for row in rows]
