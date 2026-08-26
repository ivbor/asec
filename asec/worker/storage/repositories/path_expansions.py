from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.path_expansions import (
    INSERT_PATH_EXPANSION_REQUEST,
    SELECT_ACTIVE_TASK_OWNED_PATHS_EXCEPT_ID,
    SELECT_APPROVED_PATH_EXPANSION_PATHS_FOR_TASK,
    SELECT_APPROVED_PATH_EXPANSIONS_FOR_TASK,
    SELECT_LOCKS_FOR_CONFLICT_CHECK,
    SELECT_PATH_EXPANSION_PROMPT_ROWS_FOR_TASK,
    SELECT_PATH_EXPANSION_REQUEST_BY_ID,
    SELECT_PATH_EXPANSION_REQUESTS_FILTERED,
    SELECT_PENDING_PATH_EXPANSION_IDS_FOR_WORKER_RUN,
    SELECT_PENDING_PATH_EXPANSIONS_EXCEPT_ID,
    SELECT_TASK_OWNED_PATHS_BY_ID,
    SELECT_TASK_PROJECT_BY_ID,
    SELECT_WORKER_RUN_TASK_BY_ID,
    UPDATE_PATH_EXPANSION_EXPIRATION,
    UPDATE_PATH_EXPANSION_REVIEW,
    UPDATE_PATH_EXPANSION_REVOCATION,
)


def get_task_project(conn: DatabaseConnection, task_id: str) -> Any | None:
    return conn.execute(SELECT_TASK_PROJECT_BY_ID, (task_id,)).fetchone()


def get_task_owned_paths(conn: DatabaseConnection, task_id: str) -> Any | None:
    return conn.execute(SELECT_TASK_OWNED_PATHS_BY_ID, (task_id,)).fetchone()


def get_worker_run_task(conn: DatabaseConnection, worker_run_id: str) -> Any | None:
    return conn.execute(SELECT_WORKER_RUN_TASK_BY_ID, (worker_run_id,)).fetchone()


def insert_path_expansion_request(
    conn: DatabaseConnection,
    *,
    request_id: str,
    project_id: str,
    task_id: str,
    worker_run_id: str,
    requested_paths_json: str,
    reason: str,
    deliverable_ids_json: str,
    evidence_json: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_PATH_EXPANSION_REQUEST,
        (
            request_id,
            project_id,
            task_id,
            worker_run_id,
            requested_paths_json,
            reason,
            deliverable_ids_json,
            evidence_json,
            "requested",
            None,
            None,
            created_at,
            None,
            None,
            None,
        ),
    )


def get_path_expansion_request(conn: DatabaseConnection, request_id: str) -> Any | None:
    return conn.execute(SELECT_PATH_EXPANSION_REQUEST_BY_ID, (request_id,)).fetchone()


def update_path_expansion_review(
    conn: DatabaseConnection,
    *,
    request_id: str,
    status: str,
    reviewed_by: str,
    review_reason: str,
    reviewed_at: str,
) -> None:
    conn.execute(UPDATE_PATH_EXPANSION_REVIEW, (status, reviewed_by, review_reason, reviewed_at, request_id))


def revoke_path_expansion_request(
    conn: DatabaseConnection,
    *,
    request_id: str,
    reviewed_by: str,
    reason: str,
    revoked_at: str,
) -> None:
    conn.execute(UPDATE_PATH_EXPANSION_REVOCATION, (reviewed_by, reason, revoked_at, reason, request_id))


def list_approved_path_expansion_paths_for_task(conn: DatabaseConnection, task_id: str) -> list[Any]:
    return list(conn.execute(SELECT_APPROVED_PATH_EXPANSION_PATHS_FOR_TASK, (task_id,)).fetchall())


def list_path_expansion_requests(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(SELECT_PATH_EXPANSION_REQUESTS_FILTERED.format(where=where), params).fetchall())


def list_approved_path_expansions_for_task(conn: DatabaseConnection, task_id: str) -> list[Any]:
    return list(conn.execute(SELECT_APPROVED_PATH_EXPANSIONS_FOR_TASK, (task_id,)).fetchall())


def expire_path_expansion_request(
    conn: DatabaseConnection,
    *,
    request_id: str,
    expired_at: str,
    reason: str,
) -> None:
    conn.execute(UPDATE_PATH_EXPANSION_EXPIRATION, (expired_at, reason, request_id))


def list_path_expansion_prompt_rows_for_task(conn: DatabaseConnection, task_id: str) -> list[Any]:
    return list(conn.execute(SELECT_PATH_EXPANSION_PROMPT_ROWS_FOR_TASK, (task_id,)).fetchall())


def list_locks_for_conflict_check(conn: DatabaseConnection) -> list[Any]:
    return list(conn.execute(SELECT_LOCKS_FOR_CONFLICT_CHECK).fetchall())


def list_pending_path_expansion_conflicts(conn: DatabaseConnection, request_id: str) -> list[Any]:
    return list(conn.execute(SELECT_PENDING_PATH_EXPANSIONS_EXCEPT_ID, (request_id,)).fetchall())


def list_active_task_owned_path_conflicts(conn: DatabaseConnection, task_id: str) -> list[Any]:
    return list(conn.execute(SELECT_ACTIVE_TASK_OWNED_PATHS_EXCEPT_ID, (task_id,)).fetchall())


def list_pending_path_expansion_ids_for_worker_run(conn: DatabaseConnection, worker_run_id: str) -> list[Any]:
    return list(conn.execute(SELECT_PENDING_PATH_EXPANSION_IDS_FOR_WORKER_RUN, (worker_run_id,)).fetchall())
