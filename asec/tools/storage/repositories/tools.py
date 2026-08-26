from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.tools import (
    DELETE_TOOL_RESULT_BY_REQUEST_ID,
    INSERT_TOOL_REQUEST,
    INSERT_TOOL_RESULT,
    SELECT_ARTIFACT_CONTENT_REF_BY_ID,
    SELECT_TASK_BY_ID,
    SELECT_TASK_CONTEXT_BUNDLE_BY_ID,
    SELECT_TASK_PROJECT_BY_ID,
    SELECT_TOOL_REQUEST_SUMMARIES,
    SELECT_TOOL_REQUEST_APPROVALS,
    SELECT_TOOL_REQUEST_AUDIT_EVENTS,
    SELECT_TOOL_REQUEST_BY_ID,
    SELECT_TOOL_RESULT_BY_REQUEST_ID,
    UPDATE_TOOL_REQUEST_APPROVAL,
    UPDATE_TOOL_REQUEST_COMPLETED,
    UPDATE_TOOL_REQUEST_STARTED,
    UPDATE_TOOL_REQUEST_STATUS,
)


def insert_tool_request(
    conn: DatabaseConnection,
    *,
    request_id: str,
    project_id: str | None,
    task_id: str | None,
    requesting_agent: str,
    tool_name: str,
    arguments_json: str,
    working_directory: str,
    permission_class: str,
    lock_keys_json: str,
    approval_status: str,
    status: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_TOOL_REQUEST,
        (
            request_id,
            project_id,
            task_id,
            requesting_agent,
            tool_name,
            arguments_json,
            working_directory,
            permission_class,
            "valid",
            lock_keys_json,
            approval_status,
            status,
            created_at,
        ),
    )


def approve_tool_request(conn: DatabaseConnection, request_id: str) -> None:
    conn.execute(UPDATE_TOOL_REQUEST_APPROVAL, ("approved", "approved", request_id))


def get_tool_request(conn: DatabaseConnection, request_id: str) -> Any | None:
    return conn.execute(SELECT_TOOL_REQUEST_BY_ID, (request_id,)).fetchone()


def get_tool_result(conn: DatabaseConnection, request_id: str) -> Any | None:
    return conn.execute(SELECT_TOOL_RESULT_BY_REQUEST_ID, (request_id,)).fetchone()


def list_tool_request_approvals(conn: DatabaseConnection, request_id: str) -> list[Any]:
    return list(conn.execute(SELECT_TOOL_REQUEST_APPROVALS, (request_id,)).fetchall())


def list_tool_request_audit_events(conn: DatabaseConnection, request_id: str) -> list[Any]:
    return list(conn.execute(SELECT_TOOL_REQUEST_AUDIT_EVENTS, (request_id,)).fetchall())


def list_tool_request_summaries(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(SELECT_TOOL_REQUEST_SUMMARIES.format(where=where), params).fetchall())


def set_tool_request_waiting_for_lock(conn: DatabaseConnection, request_id: str) -> None:
    conn.execute(UPDATE_TOOL_REQUEST_STATUS, ("waiting_for_lock", request_id))


def mark_tool_request_running(conn: DatabaseConnection, *, request_id: str, started_at: str) -> None:
    conn.execute(UPDATE_TOOL_REQUEST_STARTED, ("running", started_at, request_id))


def replace_tool_result(
    conn: DatabaseConnection,
    *,
    request_id: str,
    exit_code: int,
    stdout_ref: str,
    stderr_ref: str,
    result_summary: str,
    artifacts_json: str,
    error_class: str | None,
    duration_ms: int,
    token_usage_json: str | None,
) -> None:
    conn.execute(DELETE_TOOL_RESULT_BY_REQUEST_ID, (request_id,))
    conn.execute(
        INSERT_TOOL_RESULT,
        (
            request_id,
            exit_code,
            stdout_ref,
            stderr_ref,
            result_summary,
            artifacts_json,
            error_class,
            duration_ms,
            token_usage_json,
        ),
    )


def mark_tool_request_completed(conn: DatabaseConnection, *, request_id: str, status: str, completed_at: str) -> None:
    conn.execute(UPDATE_TOOL_REQUEST_COMPLETED, (status, completed_at, request_id))


def get_task_project(conn: DatabaseConnection, task_id: str) -> Any | None:
    return conn.execute(SELECT_TASK_PROJECT_BY_ID, (task_id,)).fetchone()


def get_task_context_bundle(conn: DatabaseConnection, task_id: str) -> Any | None:
    return conn.execute(SELECT_TASK_CONTEXT_BUNDLE_BY_ID, (task_id,)).fetchone()


def get_artifact_content_ref(conn: DatabaseConnection, artifact_id: str) -> Any | None:
    return conn.execute(SELECT_ARTIFACT_CONTENT_REF_BY_ID, (artifact_id,)).fetchone()


def task_exists(conn: DatabaseConnection, task_id: str) -> bool:
    return conn.execute(SELECT_TASK_BY_ID, (task_id,)).fetchone() is not None
