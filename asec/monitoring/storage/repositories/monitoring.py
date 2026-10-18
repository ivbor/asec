from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.monitoring import (
    INSERT_MODEL_INVOCATION_RESULT,
    INSERT_RUNTIME_LOG,
    INSERT_TRACE_EVENT,
    SELECT_MODEL_INVOCATION_RESULT_BY_ID,
    SELECT_MODEL_INVOCATION_RESULTS_FILTERED,
    SELECT_PROJECT_BY_ID,
    SELECT_RUNTIME_LOG_BY_ID,
    SELECT_RUNTIME_LOGS_FILTERED,
    SELECT_TASK_BY_ID,
    SELECT_TRACE_EVENT_BY_ID,
    SELECT_TRACE_EVENTS_FILTERED,
    UPDATE_MODEL_INVOCATION_TOKEN_USAGE,
)


def insert_model_invocation_result(
    conn: DatabaseConnection,
    *,
    invocation_id: str,
    project_id: str | None,
    task_id: str | None,
    role: str,
    prompt_definition_id: str | None,
    model: str | None,
    exit_code: int,
    error_class: str,
    retryable: bool,
    resolution_strategy: str,
    provider_error_code: str | None,
    prompt_ref: str | None,
    output_ref: str | None,
    stderr_ref: str | None,
    token_usage_json: str | None,
    duration_ms: int | None,
    metadata_json: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_MODEL_INVOCATION_RESULT,
        (
            invocation_id,
            project_id,
            task_id,
            role,
            prompt_definition_id,
            model,
            exit_code,
            error_class,
            int(retryable),
            resolution_strategy,
            provider_error_code,
            prompt_ref,
            output_ref,
            stderr_ref,
            token_usage_json,
            duration_ms,
            metadata_json,
            created_at,
        ),
    )


def get_model_invocation_result(conn: DatabaseConnection, invocation_id: str) -> Any | None:
    return conn.execute(SELECT_MODEL_INVOCATION_RESULT_BY_ID, (invocation_id,)).fetchone()


def list_model_invocation_results(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(SELECT_MODEL_INVOCATION_RESULTS_FILTERED.format(where=where), params).fetchall())


def update_model_invocation_token_usage(
    conn: DatabaseConnection,
    *,
    invocation_id: str,
    token_usage_json: str,
    metadata_json: str,
) -> bool:
    cursor = conn.execute(
        UPDATE_MODEL_INVOCATION_TOKEN_USAGE,
        (token_usage_json, metadata_json, invocation_id),
    )
    return cursor.rowcount == 1


def insert_runtime_log(
    conn: DatabaseConnection,
    *,
    log_id: str,
    project_id: str | None,
    task_id: str | None,
    run_id: str | None,
    log_type: str,
    node_name: str | None,
    action_type: str,
    target_type: str | None,
    target_id: str | None,
    status: str,
    summary: str,
    arguments_summary_json: str,
    payload_ref: str | None,
    metadata_json: str,
    started_at: str | None,
    completed_at: str | None,
    duration_ms: int | None,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_RUNTIME_LOG,
        (
            log_id,
            project_id,
            task_id,
            run_id,
            log_type,
            node_name,
            action_type,
            target_type,
            target_id,
            status,
            summary,
            arguments_summary_json,
            payload_ref,
            metadata_json,
            started_at,
            completed_at,
            duration_ms,
            created_at,
        ),
    )


def get_runtime_log(conn: DatabaseConnection, log_id: str) -> Any | None:
    return conn.execute(SELECT_RUNTIME_LOG_BY_ID, (log_id,)).fetchone()


def list_runtime_logs(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(SELECT_RUNTIME_LOGS_FILTERED.format(where=where), params).fetchall())


def project_exists(conn: DatabaseConnection, project_id: str) -> bool:
    return conn.execute(SELECT_PROJECT_BY_ID, (project_id,)).fetchone() is not None


def task_exists(conn: DatabaseConnection, task_id: str) -> bool:
    return conn.execute(SELECT_TASK_BY_ID, (task_id,)).fetchone() is not None


def insert_trace_event(
    conn: DatabaseConnection,
    *,
    event_id: str,
    event_type: str,
    graph_run_id: str | None,
    subgraph_run_id: str | None,
    node_run_id: str | None,
    edge_run_id: str | None,
    parent_event_id: str | None,
    project_id: str | None,
    task_id: str | None,
    worker_run_id: str | None,
    worker_team_id: str | None,
    worker_team_task_id: str | None,
    model_invocation_id: str | None,
    tool_execution_id: str | None,
    lock_id: str | None,
    actor: str,
    source: str,
    target_type: str | None,
    target_id: str | None,
    status: str,
    summary: str,
    metadata_json: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_TRACE_EVENT,
        (
            event_id,
            event_type,
            graph_run_id,
            subgraph_run_id,
            node_run_id,
            edge_run_id,
            parent_event_id,
            project_id,
            task_id,
            worker_run_id,
            worker_team_id,
            worker_team_task_id,
            model_invocation_id,
            tool_execution_id,
            lock_id,
            actor,
            source,
            target_type,
            target_id,
            status,
            summary,
            metadata_json,
            created_at,
        ),
    )


def get_trace_event(conn: DatabaseConnection, event_id: str) -> Any | None:
    return conn.execute(SELECT_TRACE_EVENT_BY_ID, (event_id,)).fetchone()


def list_trace_events(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(SELECT_TRACE_EVENTS_FILTERED.format(where=where), params).fetchall())
