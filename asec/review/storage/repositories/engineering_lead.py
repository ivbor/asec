from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.engineering_lead import (
    INSERT_WORKER_BLOCKER_FOLLOW_UP,
    SELECT_OTHER_WORKER_RUN_IDS_FOR_PROJECT,
    SELECT_SPRINT_TASK_CANDIDATES_FOR_PROJECT,
    SELECT_WORKER_BLOCKER_FOLLOW_UP_BY_CANDIDATE,
    SELECT_WORKER_BLOCKER_FOLLOW_UP_BY_KEY,
    SELECT_WORKER_BLOCKER_FOLLOW_UP_CANDIDATE_FOR_RUN,
)


def list_other_worker_run_ids(conn: DatabaseConnection, *, project_id: str, worker_run_id: str) -> list[Any]:
    return list(conn.execute(SELECT_OTHER_WORKER_RUN_IDS_FOR_PROJECT, (project_id, worker_run_id)).fetchall())


def list_sprint_task_candidates_for_project(conn: DatabaseConnection, project_id: str) -> list[Any]:
    return list(conn.execute(SELECT_SPRINT_TASK_CANDIDATES_FOR_PROJECT, (project_id,)).fetchall())


def get_worker_blocker_follow_up_by_candidate(
    conn: DatabaseConnection, *, worker_run_id: str, sprint_task_candidate_id: str
) -> Any | None:
    return conn.execute(
        SELECT_WORKER_BLOCKER_FOLLOW_UP_BY_CANDIDATE,
        (worker_run_id, sprint_task_candidate_id),
    ).fetchone()


def get_worker_blocker_follow_up_by_key(conn: DatabaseConnection, *, worker_run_id: str, blocker_key: str) -> Any | None:
    return conn.execute(SELECT_WORKER_BLOCKER_FOLLOW_UP_BY_KEY, (worker_run_id, blocker_key)).fetchone()


def insert_worker_blocker_follow_up(
    conn: DatabaseConnection,
    *,
    link_id: str,
    worker_run_id: str,
    sprint_task_candidate_id: str,
    blocker_key: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_WORKER_BLOCKER_FOLLOW_UP,
        (link_id, worker_run_id, sprint_task_candidate_id, blocker_key, created_at),
    )


def get_worker_blocker_follow_up_candidate_for_run(conn: DatabaseConnection, worker_run_id: str) -> Any | None:
    return conn.execute(SELECT_WORKER_BLOCKER_FOLLOW_UP_CANDIDATE_FOR_RUN, (worker_run_id,)).fetchone()
