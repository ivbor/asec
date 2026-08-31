from __future__ import annotations

import json
import uuid
from typing import Any

from asec.monitoring.artifacts import now
from asec.storage.types import DatabaseConnection

from .errors import Conflict, InvalidRequest, NotFound


RUN_JOB_STATUSES = {"queued", "running", "completed", "failed", "cancelled"}


def create_run_job(conn: DatabaseConnection, *, request: dict[str, Any]) -> str:
    job_id = str(uuid.uuid4())
    timestamp = now()
    conn.execute(
        """
        INSERT INTO api_run_jobs
        (id, project_id, status, request, results, error, created_at, updated_at, completed_at, cancelled_at)
        VALUES (?, ?, 'queued', ?, '[]', NULL, ?, ?, NULL, NULL)
        """,
        (job_id, request.get("project_id"), json.dumps(request, sort_keys=True), timestamp, timestamp),
    )
    return job_id


def mark_run_job_running(conn: DatabaseConnection, run_id: str, *, request: dict[str, Any] | None = None) -> None:
    row = _require_run_job(conn, run_id)
    if row["status"] != "queued":
        raise Conflict(f"run job cannot be started from status: {row['status']}")
    assignments = "status = 'running', updated_at = ?"
    args: list[Any] = [now()]
    if request is not None:
        assignments += ", request = ?, project_id = ?"
        args.extend([json.dumps(request, sort_keys=True), request.get("project_id")])
    args.append(run_id)
    conn.execute(
        f"UPDATE api_run_jobs SET {assignments} WHERE id = ?",
        tuple(args),
    )


def mark_run_job_completed(conn: DatabaseConnection, run_id: str, *, results: list[dict[str, Any]]) -> None:
    timestamp = now()
    _require_run_job(conn, run_id)
    conn.execute(
        "UPDATE api_run_jobs SET status = 'completed', results = ?, error = NULL, updated_at = ?, completed_at = ? WHERE id = ?",
        (json.dumps(results, sort_keys=True), timestamp, timestamp, run_id),
    )


def mark_run_job_failed(conn: DatabaseConnection, run_id: str, *, error: str) -> None:
    timestamp = now()
    _require_run_job(conn, run_id)
    conn.execute(
        "UPDATE api_run_jobs SET status = 'failed', error = ?, updated_at = ?, completed_at = ? WHERE id = ?",
        (error, timestamp, timestamp, run_id),
    )


def cancel_run_job(conn: DatabaseConnection, run_id: str) -> dict[str, Any]:
    row = _require_run_job(conn, run_id)
    if row["status"] in {"completed", "failed", "cancelled"}:
        raise Conflict(f"run job cannot be cancelled from status: {row['status']}")
    timestamp = now()
    conn.execute(
        "UPDATE api_run_jobs SET status = 'cancelled', updated_at = ?, cancelled_at = ? WHERE id = ?",
        (timestamp, timestamp, run_id),
    )
    return get_run_job(conn, run_id)


def get_run_job(conn: DatabaseConnection, run_id: str) -> dict[str, Any]:
    return _run_job_payload(_require_run_job(conn, run_id))


def list_run_jobs(
    conn: DatabaseConnection,
    *,
    status: str | None = None,
    project_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[dict[str, Any]]:
    if status is not None and status not in RUN_JOB_STATUSES:
        raise InvalidRequest("status is invalid")
    if limit < 1 or limit > 200:
        raise InvalidRequest("limit must be between 1 and 200")
    if offset < 0:
        raise InvalidRequest("offset must be non-negative")
    filters: list[str] = []
    args: list[Any] = []
    if status is not None:
        filters.append("status = ?")
        args.append(status)
    if project_id is not None:
        filters.append("project_id = ?")
        args.append(project_id)
    where = " WHERE " + " AND ".join(filters) if filters else ""
    args.extend([limit, offset])
    rows = conn.execute(
        f"SELECT * FROM api_run_jobs{where} ORDER BY created_at ASC, id ASC LIMIT ? OFFSET ?",
        tuple(args),
    ).fetchall()
    return [_run_job_payload(row) for row in rows]


def _require_run_job(conn: DatabaseConnection, run_id: str):
    row = conn.execute("SELECT * FROM api_run_jobs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise NotFound(f"run job not found: {run_id}")
    return row


def _run_job_payload(row: Any) -> dict[str, Any]:
    payload = {key: row[key] for key in row.keys()}
    payload["request"] = json.loads(payload["request"] or "{}")
    payload["results"] = json.loads(payload["results"] or "[]")
    return payload
