from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from typing import Any

from ..sql.control_states import (
    SELECT_APPROVED_REVIEW_FOR_TASK,
    SELECT_AVAILABLE_CAPABILITIES_FOR_TASK,
    SELECT_CAPABILITY_WAIVERS_FOR_TASK,
    SELECT_LATEST_SPRINT_APPROVAL,
    SELECT_PASSED_TEST_COMMAND_ARGUMENTS,
    SELECT_PROMOTED_SPRINT_TASK_CANDIDATE,
    SELECT_SPRINT_PLAN_FOR_DISPATCH,
    SELECT_TASK_CAPABILITY_CONTEXT,
    SELECT_TASK_EXECUTION_CONTEXT,
    SELECT_TASK_STATUS,
    SELECT_TASK_TEST_EXPECTATIONS,
    UPDATE_TASK_STATUS,
)


def get_task_capability_context(conn: DatabaseConnection, task_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_TASK_CAPABILITY_CONTEXT, (task_id,)).fetchone()


def list_capability_statuses(
    conn: DatabaseConnection,
    *,
    project_id: str,
    required_capabilities: list[str],
) -> list[sqlite3.Row]:
    if not required_capabilities:
        return []
    placeholders = ",".join("?" for _ in required_capabilities)
    query = SELECT_AVAILABLE_CAPABILITIES_FOR_TASK.format(placeholders=placeholders)
    return list(conn.execute(query, (project_id, *required_capabilities)).fetchall())


def list_capability_waivers(conn: DatabaseConnection, task_id: str) -> list[sqlite3.Row]:
    return list(conn.execute(SELECT_CAPABILITY_WAIVERS_FOR_TASK, (task_id,)).fetchall())


def has_approved_review(conn: DatabaseConnection, task_id: str) -> bool:
    return conn.execute(SELECT_APPROVED_REVIEW_FOR_TASK, (task_id,)).fetchone() is not None


def get_task_test_expectations(conn: DatabaseConnection, task_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_TASK_TEST_EXPECTATIONS, (task_id,)).fetchone()


def list_passed_test_command_arguments(conn: DatabaseConnection, task_id: str) -> list[sqlite3.Row]:
    return list(conn.execute(SELECT_PASSED_TEST_COMMAND_ARGUMENTS, (task_id,)).fetchall())


def get_task_execution_context(conn: DatabaseConnection, task_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_TASK_EXECUTION_CONTEXT, (task_id,)).fetchone()


def get_sprint_plan_for_dispatch(conn: DatabaseConnection, sprint_plan_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_SPRINT_PLAN_FOR_DISPATCH, (sprint_plan_id,)).fetchone()


def get_latest_sprint_approval_id(conn: DatabaseConnection, sprint_plan_id: str) -> str | None:
    row = conn.execute(SELECT_LATEST_SPRINT_APPROVAL, (sprint_plan_id,)).fetchone()
    if row is None:
        return None
    return row["id"]


def get_promoted_sprint_task_candidate_id(
    conn: DatabaseConnection,
    *,
    sprint_plan_id: str,
    task_id: str,
) -> str | None:
    row = conn.execute(SELECT_PROMOTED_SPRINT_TASK_CANDIDATE, (sprint_plan_id, task_id)).fetchone()
    if row is None:
        return None
    return row["id"]


def get_task_status(conn: DatabaseConnection, task_id: str) -> str | None:
    row = conn.execute(SELECT_TASK_STATUS, (task_id,)).fetchone()
    if row is None:
        return None
    return row["status"]


def update_task_status(
    conn: DatabaseConnection,
    *,
    task_id: str,
    status: str,
    updated_at: str,
) -> None:
    conn.execute(UPDATE_TASK_STATUS, (status, updated_at, task_id))
