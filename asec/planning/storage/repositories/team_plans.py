from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from ..sql.team_plans import (
    INSERT_TEAM_PLAN,
    INSERT_TEAM_PLAN_PACKAGE,
    SELECT_ACTIVE_TEAM_PLAN_BY_TASK,
    SELECT_READY_TEAM_PACKAGES,
    SELECT_TASK_BY_ID,
    SELECT_TEAM_PLAN_BY_ID,
    SELECT_TEAM_PLAN_FOR_UPDATE,
    SELECT_TEAM_PLAN_METADATA,
    SELECT_TEAM_PLAN_PACKAGE_BY_ID,
    SELECT_TEAM_PLAN_PACKAGES_BY_PLAN,
    SELECT_TEAM_PLAN_PACKAGE_STATUSES,
    UPDATE_TEAM_PLAN_METADATA,
    UPDATE_TEAM_PLAN_PACKAGE_STARTED,
    UPDATE_TEAM_PLAN_PACKAGE_STATUS,
    UPDATE_TEAM_PLAN_STATUS,
)


def get_task(conn: DatabaseConnection, task_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_TASK_BY_ID, (task_id,)).fetchone()


def list_team_plan_packages(conn: DatabaseConnection, engineering_team_plan_id: str) -> list[sqlite3.Row]:
    return list(conn.execute(SELECT_READY_TEAM_PACKAGES, (engineering_team_plan_id,)).fetchall())


def get_team_plan_package(conn: DatabaseConnection, package_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_TEAM_PLAN_PACKAGE_BY_ID, (package_id,)).fetchone()


def mark_team_plan_package_started(
    conn: DatabaseConnection,
    *,
    package_id: str,
    worker_team_id: str,
) -> None:
    conn.execute(UPDATE_TEAM_PLAN_PACKAGE_STARTED, ("running", worker_team_id, package_id))


def update_team_plan_package_status(conn: DatabaseConnection, *, package_id: str, status: str) -> None:
    conn.execute(UPDATE_TEAM_PLAN_PACKAGE_STATUS, (status, package_id))


def lock_team_plan(conn: DatabaseConnection, plan_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_TEAM_PLAN_FOR_UPDATE, (plan_id,)).fetchone()


def get_team_plan(conn: DatabaseConnection, plan_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_TEAM_PLAN_BY_ID, (plan_id,)).fetchone()


def get_active_team_plan(conn: DatabaseConnection, task_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_ACTIVE_TEAM_PLAN_BY_TASK, (task_id,)).fetchone()


def insert_team_plan(
    conn: DatabaseConnection,
    *,
    plan_id: str,
    task_id: str,
    project_id: str,
    status: str,
    rationale: str,
    max_parallel_teams: int,
    created_by: str,
    model_invocation_id: str,
    created_at: str,
    metadata_json: str,
) -> None:
    conn.execute(
        INSERT_TEAM_PLAN,
        (
            plan_id,
            task_id,
            project_id,
            status,
            rationale,
            max_parallel_teams,
            created_by,
            model_invocation_id,
            created_at,
            metadata_json,
        ),
    )


def insert_team_plan_package(
    conn: DatabaseConnection,
    *,
    package_id: str,
    engineering_team_plan_id: str,
    task_id: str,
    project_id: str,
    sequence: int,
    title: str,
    goal: str,
    owned_paths_json: str,
    acceptance_criteria_json: str,
    test_expectations_json: str,
    dependencies_json: str,
    team_lead_role: str,
    status: str,
    worker_team_id: str | None,
    created_at: str,
    metadata_json: str,
) -> None:
    conn.execute(
        INSERT_TEAM_PLAN_PACKAGE,
        (
            package_id,
            engineering_team_plan_id,
            task_id,
            project_id,
            sequence,
            title,
            goal,
            owned_paths_json,
            acceptance_criteria_json,
            test_expectations_json,
            dependencies_json,
            team_lead_role,
            status,
            worker_team_id,
            created_at,
            metadata_json,
        ),
    )


def list_team_plan_package_statuses(conn: DatabaseConnection, plan_id: str) -> list[sqlite3.Row]:
    return list(conn.execute(SELECT_TEAM_PLAN_PACKAGE_STATUSES, (plan_id,)).fetchall())


def update_team_plan_status(conn: DatabaseConnection, *, plan_id: str, status: str) -> None:
    conn.execute(UPDATE_TEAM_PLAN_STATUS, (status, plan_id))


def get_team_plan_metadata(conn: DatabaseConnection, plan_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_TEAM_PLAN_METADATA, (plan_id,)).fetchone()


def update_team_plan_metadata(conn: DatabaseConnection, *, plan_id: str, metadata_json: str) -> None:
    conn.execute(UPDATE_TEAM_PLAN_METADATA, (metadata_json, plan_id))
