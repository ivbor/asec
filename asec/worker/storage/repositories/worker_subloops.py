from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.worker_subloops import (
    INSERT_WORKER_ATTEMPT,
    INSERT_WORKER_SUBLOOP,
    SELECT_LAST_WORKER_ATTEMPT_NUMBER,
    SELECT_TASK_BY_ID,
    SELECT_TASK_STATUS_BY_ID,
    SELECT_WORKER_ATTEMPT_BY_ID,
    SELECT_WORKER_ATTEMPTS_FOR_SUBLOOP,
    SELECT_WORKER_RUN_BY_ID,
    SELECT_WORKER_SUBLOOP_BY_ID,
    SELECT_WORKER_SUBLOOPS_FILTERED,
    UPDATE_WORKER_ATTEMPT_REVIEW,
    UPDATE_WORKER_SUBLOOP_COMPLETION,
    UPDATE_WORKER_SUBLOOP_MAX_ATTEMPTS,
    UPDATE_WORKER_SUBLOOP_METADATA,
    UPDATE_WORKER_SUBLOOP_REOPEN_FOR_RETRY,
    UPDATE_WORKER_SUBLOOP_STATUS,
)


def get_task(conn: DatabaseConnection, task_id: str) -> Any | None:
    return conn.execute(SELECT_TASK_BY_ID, (task_id,)).fetchone()


def get_task_status(conn: DatabaseConnection, task_id: str) -> Any | None:
    return conn.execute(SELECT_TASK_STATUS_BY_ID, (task_id,)).fetchone()


def insert_worker_subloop(
    conn: DatabaseConnection,
    *,
    subloop_id: str,
    task_id: str,
    project_id: str,
    max_attempts: int,
    started_by: str,
    started_at: str,
    metadata_json: str,
) -> None:
    conn.execute(
        INSERT_WORKER_SUBLOOP,
        (
            subloop_id,
            task_id,
            project_id,
            "created",
            max_attempts,
            started_by,
            started_at,
            None,
            metadata_json,
        ),
    )


def get_worker_subloop(conn: DatabaseConnection, worker_subloop_id: str) -> Any | None:
    return conn.execute(SELECT_WORKER_SUBLOOP_BY_ID, (worker_subloop_id,)).fetchone()


def list_worker_subloops(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(SELECT_WORKER_SUBLOOPS_FILTERED.format(where=where), params).fetchall())


def get_worker_run(conn: DatabaseConnection, worker_run_id: str) -> Any | None:
    return conn.execute(SELECT_WORKER_RUN_BY_ID, (worker_run_id,)).fetchone()


def insert_worker_attempt(
    conn: DatabaseConnection,
    *,
    attempt_id: str,
    worker_subloop_id: str,
    worker_run_id: str,
    attempt_number: int,
    status: str,
    started_at: str,
    metadata_json: str,
) -> None:
    conn.execute(
        INSERT_WORKER_ATTEMPT,
        (
            attempt_id,
            worker_subloop_id,
            worker_run_id,
            attempt_number,
            status,
            None,
            None,
            started_at,
            None,
            metadata_json,
        ),
    )


def mark_worker_subloop_running(conn: DatabaseConnection, worker_subloop_id: str) -> None:
    conn.execute(UPDATE_WORKER_SUBLOOP_STATUS, ("running", worker_subloop_id))


def reopen_worker_subloop_for_retry(conn: DatabaseConnection, worker_subloop_id: str) -> None:
    conn.execute(UPDATE_WORKER_SUBLOOP_REOPEN_FOR_RETRY, (worker_subloop_id,))


def get_worker_attempt(conn: DatabaseConnection, attempt_id: str) -> Any | None:
    return conn.execute(SELECT_WORKER_ATTEMPT_BY_ID, (attempt_id,)).fetchone()


def update_worker_attempt_review(
    conn: DatabaseConnection,
    *,
    attempt_id: str,
    status: str,
    review_id: str | None,
    critique: str | None,
    completed_at: str | None,
) -> None:
    conn.execute(
        UPDATE_WORKER_ATTEMPT_REVIEW,
        (status, review_id, critique, completed_at, attempt_id),
    )


def complete_worker_subloop(conn: DatabaseConnection, *, worker_subloop_id: str, status: str, completed_at: str) -> None:
    conn.execute(UPDATE_WORKER_SUBLOOP_COMPLETION, (status, completed_at, worker_subloop_id))


def update_worker_subloop_metadata(conn: DatabaseConnection, *, worker_subloop_id: str, metadata_json: str) -> None:
    conn.execute(UPDATE_WORKER_SUBLOOP_METADATA, (metadata_json, worker_subloop_id))


def update_worker_subloop_max_attempts(conn: DatabaseConnection, *, worker_subloop_id: str, max_attempts: int) -> None:
    conn.execute(UPDATE_WORKER_SUBLOOP_MAX_ATTEMPTS, (max_attempts, worker_subloop_id))


def list_worker_attempts(conn: DatabaseConnection, worker_subloop_id: str) -> list[Any]:
    return list(conn.execute(SELECT_WORKER_ATTEMPTS_FOR_SUBLOOP, (worker_subloop_id,)).fetchall())


def next_attempt_number(conn: DatabaseConnection, worker_subloop_id: str) -> int:
    row = conn.execute(SELECT_LAST_WORKER_ATTEMPT_NUMBER, (worker_subloop_id,)).fetchone()
    return int(row["last_attempt"]) + 1
