from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.worker_teams import (
    INSERT_WORKER_TEAM,
    INSERT_WORKER_TEAM_TASK,
    SELECT_TASK_BY_ID,
    SELECT_WORKER_SUBLOOP_METADATA_BY_ID,
    SELECT_WORKER_TEAM_BY_ID,
    SELECT_WORKER_TEAM_METADATA_BY_ID,
    SELECT_WORKER_TEAM_MAX_SEQUENCE,
    SELECT_WORKER_TEAM_TASK_BY_ID,
    SELECT_WORKER_TEAM_TASK_COUNT,
    SELECT_WORKER_TEAM_TASK_OWNER_BY_ID,
    SELECT_WORKER_TEAM_TASKS_FILTERED,
    SELECT_WORKER_TEAM_TASKS_FOR_TEAM,
    SELECT_WORKER_TEAMS_FILTERED,
    UPDATE_WORKER_SUBLOOP_METADATA,
    UPDATE_WORKER_TEAM_COMPLETION,
    UPDATE_WORKER_TEAM_METADATA,
    UPDATE_WORKER_TEAM_REOPEN,
    UPDATE_WORKER_TEAM_STATUS,
    UPDATE_WORKER_TEAM_TASK_COMPLETION,
    UPDATE_WORKER_TEAM_TASK_METADATA,
    UPDATE_WORKER_TEAM_TASK_RETRY_PENDING,
    UPDATE_WORKER_TEAM_TASK_SKIPPED_FOR_REPLAN,
    UPDATE_WORKER_TEAM_TASK_STATUS_STARTED,
)


def get_task(conn: DatabaseConnection, task_id: str) -> Any | None:
    return conn.execute(SELECT_TASK_BY_ID, (task_id,)).fetchone()


def insert_worker_team(
    conn: DatabaseConnection,
    *,
    team_id: str,
    task_id: str,
    project_id: str,
    team_lead_role: str,
    max_internal_tasks: int,
    started_by: str,
    started_at: str,
    metadata_json: str,
) -> None:
    conn.execute(
        INSERT_WORKER_TEAM,
        (
            team_id,
            task_id,
            project_id,
            "created",
            team_lead_role,
            max_internal_tasks,
            started_by,
            started_at,
            None,
            metadata_json,
        ),
    )


def get_worker_team(conn: DatabaseConnection, worker_team_id: str) -> Any | None:
    return conn.execute(SELECT_WORKER_TEAM_BY_ID, (worker_team_id,)).fetchone()


def list_worker_teams(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(SELECT_WORKER_TEAMS_FILTERED.format(where=where), params).fetchall())


def count_worker_team_tasks(conn: DatabaseConnection, worker_team_id: str) -> int:
    row = conn.execute(SELECT_WORKER_TEAM_TASK_COUNT, (worker_team_id,)).fetchone()
    return int(row["count"])


def insert_worker_team_task(
    conn: DatabaseConnection,
    *,
    team_task_id: str,
    worker_team_id: str,
    task_id: str,
    project_id: str,
    sequence: int,
    title: str,
    goal: str,
    owned_paths_json: str,
    acceptance_criteria_json: str,
    test_expectations_json: str,
    dependencies_json: str,
    assigned_role: str,
    metadata_json: str,
) -> None:
    conn.execute(
        INSERT_WORKER_TEAM_TASK,
        (
            team_task_id,
            worker_team_id,
            task_id,
            project_id,
            sequence,
            title,
            goal,
            "pending",
            owned_paths_json,
            acceptance_criteria_json,
            test_expectations_json,
            dependencies_json,
            assigned_role,
            None,
            None,
            None,
            None,
            None,
            metadata_json,
        ),
    )


def set_worker_team_status(conn: DatabaseConnection, *, worker_team_id: str, status: str) -> None:
    conn.execute(UPDATE_WORKER_TEAM_STATUS, (status, worker_team_id))


def reopen_worker_team(conn: DatabaseConnection, *, worker_team_id: str, status: str) -> None:
    conn.execute(UPDATE_WORKER_TEAM_REOPEN, (status, worker_team_id))


def get_worker_team_metadata(conn: DatabaseConnection, worker_team_id: str) -> Any | None:
    return conn.execute(SELECT_WORKER_TEAM_METADATA_BY_ID, (worker_team_id,)).fetchone()


def update_worker_team_metadata(conn: DatabaseConnection, *, worker_team_id: str, metadata_json: str) -> None:
    conn.execute(UPDATE_WORKER_TEAM_METADATA, (metadata_json, worker_team_id))


def list_worker_team_tasks(conn: DatabaseConnection, *, worker_team_id: str, clauses: list[str], params: list[str]) -> list[Any]:
    return list(conn.execute(SELECT_WORKER_TEAM_TASKS_FILTERED.format(where=" AND ".join(clauses)), params).fetchall())


def get_worker_team_task(conn: DatabaseConnection, worker_team_task_id: str) -> Any | None:
    return conn.execute(SELECT_WORKER_TEAM_TASK_BY_ID, (worker_team_task_id,)).fetchone()


def list_all_worker_team_tasks(conn: DatabaseConnection, worker_team_id: str) -> list[Any]:
    return list(conn.execute(SELECT_WORKER_TEAM_TASKS_FOR_TEAM, (worker_team_id,)).fetchall())


def max_worker_team_task_sequence(conn: DatabaseConnection, worker_team_id: str) -> int:
    row = conn.execute(SELECT_WORKER_TEAM_MAX_SEQUENCE, (worker_team_id,)).fetchone()
    return int(row["max_sequence"])


def get_worker_team_task_owner(conn: DatabaseConnection, worker_team_task_id: str) -> Any | None:
    return conn.execute(SELECT_WORKER_TEAM_TASK_OWNER_BY_ID, (worker_team_task_id,)).fetchone()


def complete_worker_team_task(
    conn: DatabaseConnection,
    *,
    worker_team_task_id: str,
    status: str,
    worker_subloop_id: str | None,
    result_ref: str | None,
    blocker: str | None,
    completed_at: str,
) -> None:
    conn.execute(
        UPDATE_WORKER_TEAM_TASK_COMPLETION,
        (status, worker_subloop_id, result_ref, blocker, completed_at, worker_team_task_id),
    )


def reset_worker_team_task_for_retry(conn: DatabaseConnection, *, worker_team_task_id: str) -> None:
    conn.execute(UPDATE_WORKER_TEAM_TASK_RETRY_PENDING, (worker_team_task_id,))


def update_worker_team_task_metadata(conn: DatabaseConnection, *, worker_team_task_id: str, metadata_json: str) -> None:
    conn.execute(UPDATE_WORKER_TEAM_TASK_METADATA, (metadata_json, worker_team_task_id))


def skip_worker_team_task_for_replan(conn: DatabaseConnection, *, worker_team_task_id: str, blocker: str, completed_at: str) -> None:
    conn.execute(UPDATE_WORKER_TEAM_TASK_SKIPPED_FOR_REPLAN, (blocker, completed_at, worker_team_task_id))


def complete_worker_team(conn: DatabaseConnection, *, worker_team_id: str, status: str, completed_at: str) -> None:
    conn.execute(UPDATE_WORKER_TEAM_COMPLETION, (status, completed_at, worker_team_id))


def get_worker_subloop_metadata(conn: DatabaseConnection, worker_subloop_id: str) -> Any | None:
    return conn.execute(SELECT_WORKER_SUBLOOP_METADATA_BY_ID, (worker_subloop_id,)).fetchone()


def update_worker_subloop_metadata(conn: DatabaseConnection, *, worker_subloop_id: str, metadata_json: str) -> None:
    conn.execute(UPDATE_WORKER_SUBLOOP_METADATA, (metadata_json, worker_subloop_id))


def set_worker_team_task_started_status(
    conn: DatabaseConnection,
    *,
    worker_team_task_id: str,
    status: str,
    started_at: str,
) -> None:
    conn.execute(UPDATE_WORKER_TEAM_TASK_STATUS_STARTED, (status, started_at, worker_team_task_id))
