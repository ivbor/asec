from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.tasks import (
    COUNT_TASKS_FOR_MAIN_TICK,
    INSERT_TASK,
    SELECT_PROJECT_BY_ID,
    SELECT_TASK_BY_ID,
    SELECT_TASK_BY_PROJECT_TITLE_GOAL,
    SELECT_TASK_SPRINT_ID_BY_ID,
    SELECT_TASKS_FOR_MAIN_TICK,
    UPDATE_TASK_OWNED_PATHS,
)


def project_exists(conn: DatabaseConnection, project_id: str) -> bool:
    return conn.execute(SELECT_PROJECT_BY_ID, (project_id,)).fetchone() is not None


def insert_task(
    conn: DatabaseConnection,
    *,
    task_id: str,
    project_id: str,
    sprint_id: str | None,
    title: str,
    goal: str,
    owner_role: str,
    dependencies_json: str,
    owned_paths_json: str,
    allowed_tools_json: str,
    required_capabilities_json: str,
    acceptance_criteria_json: str,
    test_expectations_json: str,
    max_attempts: int,
    timestamp: str,
) -> None:
    conn.execute(
        INSERT_TASK,
        (
            task_id,
            project_id,
            sprint_id,
            title,
            goal,
            owner_role,
            "planned",
            dependencies_json,
            owned_paths_json,
            allowed_tools_json,
            required_capabilities_json,
            None,
            acceptance_criteria_json,
            test_expectations_json,
            max_attempts,
            0,
            timestamp,
            timestamp,
        ),
    )


def get_task(conn: DatabaseConnection, task_id: str) -> Any | None:
    return conn.execute(SELECT_TASK_BY_ID, (task_id,)).fetchone()


def update_task_owned_paths(conn: DatabaseConnection, *, task_id: str, owned_paths_json: str, updated_at: str) -> None:
    cursor = conn.execute(UPDATE_TASK_OWNED_PATHS, (owned_paths_json, updated_at, task_id))
    if cursor.rowcount != 1:
        raise ValueError(f"task not found: {task_id}")


def find_task_by_project_title_goal(conn: DatabaseConnection, *, project_id: str, title: str, goal: str) -> Any | None:
    return conn.execute(SELECT_TASK_BY_PROJECT_TITLE_GOAL, (project_id, title, goal)).fetchone()


def get_task_sprint_id(conn: DatabaseConnection, task_id: str) -> str | None:
    row = conn.execute(SELECT_TASK_SPRINT_ID_BY_ID, (task_id,)).fetchone()
    if row is None:
        raise ValueError(f"task not found: {task_id}")
    return row["sprint_id"]


def list_tasks_for_main_tick(
    conn: DatabaseConnection,
    *,
    project_id: str | None,
    status: str,
    context_missing: bool | None = None,
) -> list[Any]:
    clauses = ["status = ?"]
    params: list[Any] = [status]
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    if context_missing is True:
        clauses.append("context_bundle_id IS NULL")
    elif context_missing is False:
        clauses.append("context_bundle_id IS NOT NULL")
    return list(conn.execute(SELECT_TASKS_FOR_MAIN_TICK.format(where=" AND ".join(clauses)), params).fetchall())


def count_tasks_for_main_tick(
    conn: DatabaseConnection,
    *,
    project_id: str | None,
    status: str,
    context_missing: bool | None = None,
) -> int:
    clauses = ["status = ?"]
    params: list[Any] = [status]
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    if context_missing is True:
        clauses.append("context_bundle_id IS NULL")
    elif context_missing is False:
        clauses.append("context_bundle_id IS NOT NULL")
    row = conn.execute(COUNT_TASKS_FOR_MAIN_TICK.format(where=" AND ".join(clauses)), params).fetchone()
    return int(row["count"])
