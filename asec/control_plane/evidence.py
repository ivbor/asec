"""Project-scoped evidence views for control-plane interfaces."""

from __future__ import annotations

from typing import Any

from asec.monitoring.change_costs import list_accepted_change_costs
from asec.monitoring.artifacts import try_read_artifact
from asec.monitoring.storage.repositories.artifacts import get_artifact, list_artifacts
from asec.storage.types import DatabaseConnection
from asec.tracing import get_trace_event, list_trace_events
from asec.monitoring.runtime_logs import list_runtime_logs


def get_evidence_views(
    conn: DatabaseConnection,
    config: Any,
    *,
    project_id: str | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    traces = list_trace_events(conn, project_id=project_id)
    artifacts = _list_artifacts(conn, project_id=project_id)
    costs = list_accepted_change_costs(conn, config, project_id=project_id)
    runtime_logs = list_runtime_logs(conn, project_id=project_id)
    return {
        "traces": _page(traces, limit=limit, offset=offset),
        "artifacts": _page(artifacts, limit=limit, offset=offset),
        "accepted_change_costs": _page(costs, limit=limit, offset=offset),
        "runtime_logs": _page(runtime_logs, limit=limit, offset=offset),
        "pagination": {"limit": limit, "offset": offset},
    }


def get_artifact_inspection(
    conn: DatabaseConnection,
    config: Any,
    *,
    artifact_id: str,
    project_id: str | None = None,
    include_preview: bool = False,
) -> dict[str, Any]:
    row = get_artifact(conn, artifact_id)
    if row is None or (project_id is not None and row["project_id"] != project_id):
        raise ValueError(f"artifact not found: {artifact_id}")
    result: dict[str, Any] = {
        "id": row["id"],
        "project_id": row["project_id"],
        "task_id": row["task_id"],
        "artifact_type": row["artifact_type"],
        "content_ref": row["content_ref"],
        "content_hash": row["content_hash"],
        "created_by": row["created_by"],
        "created_at": row["created_at"],
    }
    content = try_read_artifact(config, row["content_ref"])
    result["content_available"] = content.available
    if not content.available:
        result["content_unavailable_reason"] = content.reason
    elif include_preview and content.content is not None:
        result["preview"] = content.content[:8000]
        result["preview_truncated"] = len(content.content) > 8000
    return result


def get_trace_inspection(
    conn: DatabaseConnection,
    *,
    event_id: str,
    project_id: str | None = None,
) -> dict[str, Any]:
    event = get_trace_event(conn, event_id)
    if project_id is not None and event["project_id"] != project_id:
        raise ValueError(f"trace event not found: {event_id}")
    return event


def _list_artifacts(conn: DatabaseConnection, *, project_id: str | None) -> list[dict[str, Any]]:
    clauses = ["project_id = ?"] if project_id is not None else []
    params = [project_id] if project_id is not None else []
    rows = list_artifacts(conn, clauses=clauses, params=params)
    return [
        {
            "id": row["id"],
            "project_id": row["project_id"],
            "task_id": row["task_id"],
            "artifact_type": row["artifact_type"],
            "content_ref": row["content_ref"],
            "content_hash": row["content_hash"],
            "created_by": row["created_by"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def _page(items: list[dict[str, Any]], *, limit: int, offset: int) -> list[dict[str, Any]]:
    return items[offset : offset + limit]
