from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from asec.monitoring.artifacts import now
from asec.monitoring.storage.repositories import monitoring as monitoring_repo
from asec.storage.retries import is_database_locked_error

from .events import TraceEventCreate


def record_trace_event(conn: DatabaseConnection, event: TraceEventCreate) -> str:
    event.validate()
    event_id = str(uuid.uuid4())
    context = event.context
    try:
        monitoring_repo.insert_trace_event(
            conn,
            event_id=event_id,
            event_type=event.event_type,
            graph_run_id=context.graph_run_id,
            subgraph_run_id=context.subgraph_run_id,
            node_run_id=context.node_run_id,
            edge_run_id=context.edge_run_id,
            parent_event_id=context.parent_event_id,
            project_id=context.project_id,
            task_id=context.task_id,
            worker_run_id=context.worker_run_id,
            worker_team_id=context.worker_team_id,
            worker_team_task_id=context.worker_team_task_id,
            model_invocation_id=context.model_invocation_id,
            tool_execution_id=context.tool_execution_id,
            lock_id=context.lock_id,
            actor=event.actor,
            source=event.source,
            target_type=event.target_type,
            target_id=event.target_id,
            status=event.status,
            summary=event.summary,
            metadata_json=json.dumps(event.metadata, sort_keys=True),
            created_at=now(),
        )
    except sqlite3.OperationalError as exc:
        if not is_database_locked_error(exc):
            raise
    return event_id


def get_trace_event(conn: DatabaseConnection, event_id: str) -> dict[str, Any]:
    row = monitoring_repo.get_trace_event(conn, event_id)
    if row is None:
        raise ValueError(f"trace event not found: {event_id}")
    return _trace_event_dict(row)


def list_trace_events(
    conn: DatabaseConnection,
    *,
    graph_run_id: str | None = None,
    subgraph_run_id: str | None = None,
    node_run_id: str | None = None,
    event_type: str | None = None,
    project_id: str | None = None,
    task_id: str | None = None,
    worker_run_id: str | None = None,
    tool_execution_id: str | None = None,
    model_invocation_id: str | None = None,
    lock_id: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[str] = []
    for column, value in [
        ("graph_run_id", graph_run_id),
        ("subgraph_run_id", subgraph_run_id),
        ("node_run_id", node_run_id),
        ("event_type", event_type),
        ("project_id", project_id),
        ("task_id", task_id),
        ("worker_run_id", worker_run_id),
        ("tool_execution_id", tool_execution_id),
        ("model_invocation_id", model_invocation_id),
        ("lock_id", lock_id),
    ]:
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    rows = monitoring_repo.list_trace_events(conn, clauses=clauses, params=params)
    return [_trace_event_dict(row) for row in rows]


def _trace_event_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["metadata"] = json.loads(data["metadata"])
    return data
