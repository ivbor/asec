from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from typing import Any

from ..sql.workers import (
    COUNT_WORKER_RUNS_BY_STATUS,
    INSERT_WORKER_REVIEW_FOLLOW_UP_LINK,
    INSERT_WORKER_REVIEW_LINK,
    INSERT_WORKER_BLOCKER_FOLLOW_UP_LINK,
    INSERT_WORKER_RUN,
    SELECT_LAST_WORKER_RUN_ATTEMPT_NUMBER,
    SELECT_SPRINT_PLAN_BY_ID,
    SELECT_TASK_BY_ID,
    SELECT_TASK_BY_ID_FOR_UPDATE,
    SELECT_TASK_STATUS_BY_ID,
    SELECT_TOOL_REQUESTS_BY_IDS,
    SELECT_WORKER_BLOCKER_FOLLOW_UP_LINK,
    SELECT_WORKER_REVIEW_FOLLOW_UP_LINK,
    SELECT_WORKER_REVIEW_LINK_BY_RUN_ID,
    SELECT_WORKER_REVIEWS_FILTERED,
    SELECT_WORKER_RUN_BY_ID,
    SELECT_WORKER_RUNS_FILTERED,
    SELECT_WORKER_RUNS_FOR_MAIN_REVIEW,
    UPDATE_WORKER_RESULT_SUBMITTED,
    UPDATE_WORKER_RUN_DECISION,
    UPDATE_WORKER_RUN_STATUS,
)


def get_task(conn: DatabaseConnection, task_id: str, *, for_update: bool = False) -> Any | None:
    query = SELECT_TASK_BY_ID_FOR_UPDATE if for_update else SELECT_TASK_BY_ID
    return conn.execute(query, (task_id,)).fetchone()


def get_task_status(conn: DatabaseConnection, task_id: str) -> Any | None:
    return conn.execute(SELECT_TASK_STATUS_BY_ID, (task_id,)).fetchone()


def get_worker_run(conn: DatabaseConnection, worker_run_id: str) -> Any | None:
    return conn.execute(SELECT_WORKER_RUN_BY_ID, (worker_run_id,)).fetchone()


def list_worker_runs_for_main_review(conn: DatabaseConnection, *, project_id: str | None, status: str) -> list[Any]:
    clauses = ["status = ?"]
    params: list[Any] = [status]
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    return list(conn.execute(SELECT_WORKER_RUNS_FOR_MAIN_REVIEW.format(where=" AND ".join(clauses)), params).fetchall())


def count_worker_runs_by_status(conn: DatabaseConnection, *, project_id: str | None, status: str) -> int:
    clauses = ["status = ?"]
    params: list[Any] = [status]
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    row = conn.execute(COUNT_WORKER_RUNS_BY_STATUS.format(where=" AND ".join(clauses)), params).fetchone()
    return int(row["count"])


def list_worker_runs(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(SELECT_WORKER_RUNS_FILTERED.format(where=where), params).fetchall())


def next_attempt_number(conn: DatabaseConnection, task_id: str) -> int:
    row = conn.execute(SELECT_LAST_WORKER_RUN_ATTEMPT_NUMBER, (task_id,)).fetchone()
    return int(row["last_attempt"]) + 1


def insert_worker_run(
    conn: DatabaseConnection,
    *,
    run_id: str,
    task_id: str,
    project_id: str,
    context_bundle_id: str,
    attempt_number: int,
    plan_ref: str | None,
    started_by: str,
    started_at: str,
    metadata_json: str,
) -> None:
    conn.execute(
        INSERT_WORKER_RUN,
        (
            run_id,
            task_id,
            project_id,
            context_bundle_id,
            "created",
            attempt_number,
            plan_ref,
            None,
            "[]",
            "[]",
            started_by,
            started_at,
            None,
            None,
            metadata_json,
        ),
    )


def submit_worker_result(
    conn: DatabaseConnection,
    *,
    worker_run_id: str,
    result_ref: str,
    tool_request_ids_json: str,
    submitted_at: str,
) -> None:
    conn.execute(
        UPDATE_WORKER_RESULT_SUBMITTED,
        ("submitted_for_review", result_ref, tool_request_ids_json, submitted_at, worker_run_id),
    )


def get_worker_review_link(conn: DatabaseConnection, worker_run_id: str) -> Any | None:
    return conn.execute(SELECT_WORKER_REVIEW_LINK_BY_RUN_ID, (worker_run_id,)).fetchone()


def insert_worker_review_link(
    conn: DatabaseConnection,
    *,
    link_id: str,
    worker_run_id: str,
    review_id: str,
    policy_outcome_json: str,
    created_at: str,
) -> None:
    conn.execute(INSERT_WORKER_REVIEW_LINK, (link_id, worker_run_id, review_id, policy_outcome_json, created_at))


def mark_worker_run_reviewed(conn: DatabaseConnection, worker_run_id: str) -> None:
    conn.execute(UPDATE_WORKER_RUN_STATUS, ("reviewed", worker_run_id))


def list_worker_reviews(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(SELECT_WORKER_REVIEWS_FILTERED.format(where=where), params).fetchall())


def decide_worker_run(conn: DatabaseConnection, *, worker_run_id: str, status: str, completed_at: str) -> None:
    conn.execute(UPDATE_WORKER_RUN_DECISION, (status, completed_at, worker_run_id))


def get_sprint_plan(conn: DatabaseConnection, sprint_plan_id: str) -> Any | None:
    return conn.execute(SELECT_SPRINT_PLAN_BY_ID, (sprint_plan_id,)).fetchone()


def get_worker_review_follow_up_link(conn: DatabaseConnection, *, worker_review_id: str, required_change_index: int) -> Any | None:
    return conn.execute(SELECT_WORKER_REVIEW_FOLLOW_UP_LINK, (worker_review_id, required_change_index)).fetchone()


def insert_worker_review_follow_up_link(
    conn: DatabaseConnection,
    *,
    link_id: str,
    worker_review_id: str,
    sprint_task_candidate_id: str,
    required_change_index: int,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_WORKER_REVIEW_FOLLOW_UP_LINK,
        (link_id, worker_review_id, sprint_task_candidate_id, required_change_index, created_at),
    )


def get_worker_blocker_follow_up_link(conn: DatabaseConnection, *, worker_run_id: str, blocker_key: str) -> Any | None:
    return conn.execute(SELECT_WORKER_BLOCKER_FOLLOW_UP_LINK, (worker_run_id, blocker_key)).fetchone()


def insert_worker_blocker_follow_up_link(
    conn: DatabaseConnection,
    *,
    link_id: str,
    worker_run_id: str,
    sprint_task_candidate_id: str,
    blocker_key: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_WORKER_BLOCKER_FOLLOW_UP_LINK,
        (link_id, worker_run_id, sprint_task_candidate_id, blocker_key, created_at),
    )


def list_tool_requests_by_ids(conn: DatabaseConnection, tool_request_ids: list[str]) -> list[Any]:
    if not tool_request_ids:
        return []
    placeholders = ", ".join("?" for _ in tool_request_ids)
    return list(conn.execute(SELECT_TOOL_REQUESTS_BY_IDS.format(placeholders=placeholders), tool_request_ids).fetchall())


def is_worker_run_attempt_collision(error: sqlite3.IntegrityError) -> bool:
    return "worker_runs.task_id, worker_runs.attempt_number" in str(error)
