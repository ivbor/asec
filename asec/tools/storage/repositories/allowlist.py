from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.allowlist import (
    INSERT_TEST_COMMAND_ALLOWLIST_REQUEST,
    SELECT_APPROVED_TEST_COMMAND_ALLOWLIST,
    SELECT_OPEN_TEST_COMMAND_ALLOWLIST_REQUEST,
    SELECT_TEST_COMMAND_ALLOWLIST_REQUEST_BY_ID,
    SELECT_TEST_COMMAND_ALLOWLIST_REQUESTS_BASE,
    UPDATE_TEST_COMMAND_ALLOWLIST_REQUEST_REVIEW,
)


def insert_test_command_allowlist_request(
    conn: DatabaseConnection,
    *,
    request_id: str,
    project_id: str | None,
    task_id: str | None,
    tool_request_id: str | None,
    command_json: str,
    command_key: str,
    status: str,
    reason: str | None,
    requested_by: str,
    requested_at: str,
    metadata_json: str,
) -> None:
    conn.execute(
        INSERT_TEST_COMMAND_ALLOWLIST_REQUEST,
        (
            request_id,
            project_id,
            task_id,
            tool_request_id,
            command_json,
            command_key,
            status,
            reason,
            requested_by,
            requested_at,
            None,
            None,
            None,
            metadata_json,
        ),
    )


def get_approved_test_command_allowlist_entry(
    conn: DatabaseConnection,
    *,
    command_key: str,
    project_id: str | None,
    task_id: str | None,
) -> Any | None:
    if project_id is None:
        return None
    return conn.execute(SELECT_APPROVED_TEST_COMMAND_ALLOWLIST, (command_key, project_id)).fetchone()


def get_open_test_command_allowlist_request(
    conn: DatabaseConnection,
    *,
    command_key: str,
    project_id: str | None,
    task_id: str | None,
) -> Any | None:
    project_clause, project_params = _nullable_match_clause("project_id", project_id)
    query = SELECT_OPEN_TEST_COMMAND_ALLOWLIST_REQUEST.format(
        project_clause=project_clause,
    )
    return conn.execute(query, (command_key, *project_params)).fetchone()


def get_test_command_allowlist_request(conn: DatabaseConnection, request_id: str) -> Any | None:
    return conn.execute(SELECT_TEST_COMMAND_ALLOWLIST_REQUEST_BY_ID, (request_id,)).fetchone()


def list_test_command_allowlist_requests(
    conn: DatabaseConnection,
    *,
    clauses: list[str],
    params: list[str],
) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(f"{SELECT_TEST_COMMAND_ALLOWLIST_REQUESTS_BASE} {where} ORDER BY requested_at", params).fetchall())


def review_test_command_allowlist_request(
    conn: DatabaseConnection,
    *,
    request_id: str,
    status: str,
    reviewed_by: str,
    reviewed_at: str,
    approval_id: str | None,
) -> None:
    conn.execute(
        UPDATE_TEST_COMMAND_ALLOWLIST_REQUEST_REVIEW,
        (status, reviewed_by, reviewed_at, approval_id, request_id),
    )


def _nullable_match_clause(column: str, value: str | None) -> tuple[str, tuple[str, ...]]:
    if value is None:
        return f"AND {column} IS NULL", ()
    return f"AND {column} = ?", (value,)
