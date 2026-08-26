from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.worker_dispatcher import (
    COUNT_ASYNC_DISPATCH_JOBS_FILTERED,
    INSERT_ASYNC_DISPATCH_JOB,
    INSERT_SPRINT_WORKER_RUN,
    SELECT_ASYNC_DISPATCH_JOB_BY_ID,
    SELECT_ASYNC_DISPATCH_JOBS_FILTERED,
    SELECT_CANDIDATE_TASKS,
    SELECT_LOCK_WORKER_PATH_KEYS,
    SELECT_RUNNING_WORKER_SUBLOOPS,
    SELECT_RUNNING_TASK_IDS,
    SELECT_SPRINT_PLAN_PROJECT_BY_ID,
    SELECT_SPRINT_WORKER_RUN_BY_ID,
    SELECT_SPRINT_WORKER_RUNS_FILTERED,
    SELECT_TASKS_BY_IDS,
    SELECT_TASK_OWNED_PATHS_BY_ID,
    SELECT_TASK_PROJECT_BY_ID,
    SELECT_TASK_STATUS_BY_ID,
    SELECT_TERMINAL_WORKER_SUBLOOPS,
    SELECT_WORKER_RUN_RESULT_REF_BY_ID,
    UPDATE_ASYNC_DISPATCH_JOB_ABANDONED,
    UPDATE_SPRINT_WORKER_RUN_COMPLETION,
    UPDATE_ASYNC_DISPATCH_JOB_COMPLETED,
    UPDATE_ASYNC_DISPATCH_JOB_FAILED,
    UPDATE_ASYNC_DISPATCH_JOB_STARTED,
    UPDATE_TASK_STATUS,
    UPDATE_WORKER_TEAM_TASK_SUBLOOP,
)


def get_sprint_worker_run(conn: DatabaseConnection, sprint_worker_run_id: str) -> Any | None:
    return conn.execute(SELECT_SPRINT_WORKER_RUN_BY_ID, (sprint_worker_run_id,)).fetchone()


def list_sprint_worker_runs(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(SELECT_SPRINT_WORKER_RUNS_FILTERED.format(where=where), params).fetchall())


def get_async_dispatch_job(conn: DatabaseConnection, job_id: str) -> Any | None:
    return conn.execute(SELECT_ASYNC_DISPATCH_JOB_BY_ID, (job_id,)).fetchone()


def list_async_dispatch_jobs(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(SELECT_ASYNC_DISPATCH_JOBS_FILTERED.format(where=where), params).fetchall())


def count_async_dispatch_jobs(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> int:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    row = conn.execute(COUNT_ASYNC_DISPATCH_JOBS_FILTERED.format(where=where), params).fetchone()
    return int(row["count"] if row is not None else 0)


def insert_async_dispatch_job(
    conn: DatabaseConnection,
    *,
    job_id: str,
    project_id: str | None,
    sprint_plan_id: str | None,
    dispatch_options_json: str,
    requested_by: str,
    created_at: str,
    metadata_json: str,
) -> None:
    conn.execute(
        INSERT_ASYNC_DISPATCH_JOB,
        (
            job_id,
            project_id,
            sprint_plan_id,
            "queued",
            dispatch_options_json,
            None,
            None,
            requested_by,
            created_at,
            None,
            None,
            metadata_json,
        ),
    )


def mark_async_dispatch_job_started(conn: DatabaseConnection, *, job_id: str, started_at: str, metadata_json: str) -> None:
    conn.execute(UPDATE_ASYNC_DISPATCH_JOB_STARTED, (started_at, metadata_json, job_id))


def mark_async_dispatch_job_completed(
    conn: DatabaseConnection,
    *,
    job_id: str,
    sprint_worker_run_id: str,
    completed_at: str,
    metadata_json: str,
) -> None:
    conn.execute(UPDATE_ASYNC_DISPATCH_JOB_COMPLETED, (sprint_worker_run_id, completed_at, metadata_json, job_id))


def mark_async_dispatch_job_failed(conn: DatabaseConnection, *, job_id: str, error: str, completed_at: str, metadata_json: str) -> None:
    conn.execute(UPDATE_ASYNC_DISPATCH_JOB_FAILED, (error, completed_at, metadata_json, job_id))


def mark_async_dispatch_job_abandoned(
    conn: DatabaseConnection,
    *,
    job_id: str,
    error: str,
    completed_at: str,
    metadata_json: str,
) -> None:
    conn.execute(UPDATE_ASYNC_DISPATCH_JOB_ABANDONED, (error, completed_at, metadata_json, job_id))


def list_running_task_ids(conn: DatabaseConnection, *, project_id: str | None) -> list[Any]:
    clauses = ["status = 'running'"]
    params: list[str] = []
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    return list(conn.execute(SELECT_RUNNING_TASK_IDS.format(where=" AND ".join(clauses)), params).fetchall())


def list_candidate_tasks(
    conn: DatabaseConnection,
    *,
    task_ids: list[str] | None,
    project_id: str | None,
    sprint_plan_id: str | None,
) -> list[Any]:
    if task_ids:
        placeholders = ",".join("?" for _ in task_ids)
        return list(conn.execute(SELECT_TASKS_BY_IDS.format(placeholders=placeholders), task_ids).fetchall())
    # Running tasks are candidates only when dispatch_selection confirms that
    # they have a resumable worker team; ready tasks remain the normal path.
    clauses = ["status IN ('ready', 'running')"]
    params: list[str] = []
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    if sprint_plan_id is not None:
        clauses.append("sprint_id = ?")
        params.append(sprint_plan_id)
    return list(conn.execute(SELECT_CANDIDATE_TASKS.format(where=" AND ".join(clauses)), params).fetchall())


def get_sprint_plan_project(conn: DatabaseConnection, sprint_plan_id: str) -> Any | None:
    return conn.execute(SELECT_SPRINT_PLAN_PROJECT_BY_ID, (sprint_plan_id,)).fetchone()


def insert_sprint_worker_run(
    conn: DatabaseConnection,
    *,
    sprint_worker_run_id: str,
    project_id: str | None,
    sprint_plan_id: str | None,
    max_workers: int,
    started_by: str,
    started_at: str,
    metadata_json: str,
) -> None:
    conn.execute(
        INSERT_SPRINT_WORKER_RUN,
        (
            sprint_worker_run_id,
            project_id,
            sprint_plan_id,
            "running",
            "[]",
            "[]",
            "[]",
            max_workers,
            started_by,
            started_at,
            None,
            metadata_json,
        ),
    )


def complete_sprint_worker_run(
    conn: DatabaseConnection,
    *,
    sprint_worker_run_id: str,
    status: str,
    selected_task_ids_json: str,
    skipped_tasks_json: str,
    task_results_json: str,
    completed_at: str,
) -> None:
    conn.execute(
        UPDATE_SPRINT_WORKER_RUN_COMPLETION,
        (status, selected_task_ids_json, skipped_tasks_json, task_results_json, completed_at, sprint_worker_run_id),
    )


def get_worker_run_result_ref(conn: DatabaseConnection, worker_run_id: str) -> Any | None:
    return conn.execute(SELECT_WORKER_RUN_RESULT_REF_BY_ID, (worker_run_id,)).fetchone()


def list_terminal_worker_subloops(conn: DatabaseConnection) -> list[Any]:
    return list(conn.execute(SELECT_TERMINAL_WORKER_SUBLOOPS).fetchall())


def list_running_worker_subloops(conn: DatabaseConnection) -> list[Any]:
    return list(conn.execute(SELECT_RUNNING_WORKER_SUBLOOPS).fetchall())


def attach_worker_subloop_to_team_task(conn: DatabaseConnection, *, worker_team_task_id: str, worker_subloop_id: str) -> None:
    conn.execute(UPDATE_WORKER_TEAM_TASK_SUBLOOP, (worker_subloop_id, worker_team_task_id))


def get_task_project(conn: DatabaseConnection, task_id: str) -> Any | None:
    return conn.execute(SELECT_TASK_PROJECT_BY_ID, (task_id,)).fetchone()


def get_task_status(conn: DatabaseConnection, task_id: str) -> Any | None:
    return conn.execute(SELECT_TASK_STATUS_BY_ID, (task_id,)).fetchone()


def get_task_owned_paths(conn: DatabaseConnection, task_id: str) -> Any | None:
    return conn.execute(SELECT_TASK_OWNED_PATHS_BY_ID, (task_id,)).fetchone()


def set_task_ready(conn: DatabaseConnection, *, task_id: str, updated_at: str) -> None:
    set_task_status(conn, task_id=task_id, status="ready", updated_at=updated_at)


def set_task_status(conn: DatabaseConnection, *, task_id: str, status: str, updated_at: str) -> None:
    conn.execute(UPDATE_TASK_STATUS, (status, updated_at, task_id))


def get_dependency_task_status(conn: DatabaseConnection, dependency_id: str) -> Any | None:
    return conn.execute(SELECT_TASK_STATUS_BY_ID, (dependency_id,)).fetchone()


def list_worker_path_lock_keys(conn: DatabaseConnection) -> list[Any]:
    return list(conn.execute(SELECT_LOCK_WORKER_PATH_KEYS).fetchall())
