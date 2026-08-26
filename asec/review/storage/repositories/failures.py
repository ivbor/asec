from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.failures import INSERT_FAILURE, SELECT_FAILURE_BY_ID


def insert_failure(
    conn: DatabaseConnection,
    *,
    failure_id: str,
    task_id: str,
    category: str,
    summary: str,
    root_cause: str | None,
    owner: str | None,
    resolution_strategy: str,
    created_followup_tasks_json: str,
    status: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_FAILURE,
        (
            failure_id,
            task_id,
            category,
            summary,
            root_cause,
            owner,
            resolution_strategy,
            created_followup_tasks_json,
            status,
            created_at,
        ),
    )


def get_failure(conn: DatabaseConnection, failure_id: str) -> Any | None:
    return conn.execute(SELECT_FAILURE_BY_ID, (failure_id,)).fetchone()
