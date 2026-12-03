"""Project-scoped evidence views for control-plane interfaces."""

from __future__ import annotations

from typing import Any

from asec.monitoring.change_costs import list_accepted_change_costs
from asec.monitoring.artifacts import try_read_artifact
from asec.monitoring.storage.repositories.artifacts import get_artifact, list_artifacts
from asec.storage.types import DatabaseConnection
from asec.tracing import get_trace_event, list_trace_events
from asec.monitoring.runtime_logs import list_runtime_logs
from asec.model_clients.invocations import list_model_invocation_results
from asec.worker.workers import list_worker_runs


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


def get_case_activity(conn: DatabaseConnection, config: Any, *, task_id: str) -> dict[str, Any]:
    """One UI-ready activity tree over existing serial-case evidence."""
    from asec.decision_graph import get_case_projection

    case = get_case_projection(conn, config, task_id=task_id)
    runs = [run for run in list_worker_runs(conn, task_id=task_id) if isinstance(run.get("metadata", {}).get("decision_graph"), dict)]
    artifacts = _list_artifacts(conn, project_id=None)
    artifacts = [item for item in artifacts if item["task_id"] == task_id]
    traces = list_trace_events(conn, task_id=task_id)
    logs = list_runtime_logs(conn, task_id=task_id)
    models = list_model_invocation_results(conn, task_id=task_id)
    nodes: list[dict[str, Any]] = []
    root_id = f"case:{task_id}"
    nodes.append(_node(root_id, None, "case", case["goal"], case["verification"], None))
    for entry in case["history"]:
        step_id = f"step:{entry['kind']}:{entry.get('worker_run_id', entry.get('artifact_id', entry['at']))}"
        summary = entry.get("choice") or entry.get("command") or entry["kind"]
        nodes.append(_node(step_id, root_id, "step", str(summary), str(entry.get("status", "observed")), entry.get("at")))
    for run in runs:
        run_id = str(run["id"])
        parent = next((node["id"] for node in nodes if node["id"].endswith(run_id)), root_id)
        nodes.append(_node(f"run:{run_id}", parent, "worker_run", run["metadata"]["decision_graph"].get("choice", "work"), run["status"], run["started_at"]))
        for invocation_id in run["model_invocation_ids"]:
            row = next((item for item in models if item["id"] == invocation_id), None)
            nodes.append(_node(f"model:{invocation_id}", f"run:{run_id}", "model", str(row["model"] if row else "model"), str(row["error_class"] or "completed") if row else "recorded", row["created_at"] if row else None, dict(row) if row else None))
        for request_id in run["tool_request_ids"]:
            row = conn.execute(
                "SELECT request.tool_name, request.status, request.created_at, result.exit_code, result.stdout, result.stderr, result.summary "
                "FROM tool_requests request LEFT JOIN tool_results result ON result.tool_request_id = request.id WHERE request.id = ?",
                (request_id,),
            ).fetchone()
            if row is not None:
                nodes.append(_node(f"tool:{request_id}", f"run:{run_id}", "tool", row["tool_name"], row["status"], row["created_at"], dict(row)))
    for artifact in artifacts:
        nodes.append(_node(f"artifact:{artifact['id']}", root_id, "artifact", artifact["artifact_type"], "recorded", artifact["created_at"]))
    for trace in traces:
        nodes.append(_node(f"trace:{trace['id']}", root_id, "trace", trace["summary"], trace.get("status") or "recorded", trace["created_at"]))
    for log in logs:
        nodes.append(_node(f"log:{log['id']}", root_id, "log", log["summary"], log["status"], log["created_at"], log))
    return {"case": case, "nodes": sorted(nodes, key=lambda item: (item["at"] or "", item["id"]))}


def _node(node_id: str, parent_id: str | None, kind: str, summary: str, status: str, at: str | None, detail: dict[str, Any] | None = None) -> dict[str, Any]:
    node = {"id": node_id, "parent_id": parent_id, "kind": kind, "summary": summary, "status": status, "at": at}
    if detail is not None:
        node["detail"] = detail
    return node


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
