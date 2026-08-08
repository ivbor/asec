from __future__ import annotations

from typing import Any

from ..sql.worker_execution import (
    SELECT_ARTIFACT_BY_ID,
    SELECT_TASK_BY_ID,
    SELECT_TOOL_REQUEST_STATUS_BY_ID,
    SELECT_WORKER_RUN_INVOCATION_IDS_BY_ID,
    UPDATE_WORKER_RUN_INVOCATION_IDS,
)


def get_tool_request_status(conn: Any, request_id: str) -> Any | None:
    return conn.execute(SELECT_TOOL_REQUEST_STATUS_BY_ID, (request_id,)).fetchone()


def get_task(conn: Any, task_id: str) -> Any | None:
    return conn.execute(SELECT_TASK_BY_ID, (task_id,)).fetchone()


def get_artifact(conn: Any, artifact_id: str) -> Any | None:
    return conn.execute(SELECT_ARTIFACT_BY_ID, (artifact_id,)).fetchone()


def get_worker_run_invocation_ids(conn: Any, worker_run_id: str) -> Any | None:
    return conn.execute(SELECT_WORKER_RUN_INVOCATION_IDS_BY_ID, (worker_run_id,)).fetchone()


def update_worker_run_invocation_ids(conn: Any, *, worker_run_id: str, model_invocation_ids_json: str) -> None:
    conn.execute(UPDATE_WORKER_RUN_INVOCATION_IDS, (model_invocation_ids_json, worker_run_id))
