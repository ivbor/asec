"""`code_intelligence_query` tool adapter."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
from typing import Any

from asec.monitoring.artifacts import read_artifact
from asec.runtime.config import Config
from asec.tools.results import ToolExecutionResult
from asec.tools.storage.repositories import tools as tool_repo
from asec.tracing import TraceContext, TraceEventCreate, record_trace_event


def execute(
    conn: DatabaseConnection,
    config: Config,
    request: sqlite3.Row,
    args: dict[str, Any],
) -> ToolExecutionResult:
    task_id = request["task_id"]
    if not task_id:
        raise ValueError("code_intelligence_query requires task_id")
    task = tool_repo.get_task_context_bundle(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    if not task["context_bundle_id"]:
        return ToolExecutionResult(
            1,
            "",
            "task has no assembled code intelligence context bundle",
            "missing context bundle",
            "missing_context_bundle",
            0,
        )
    artifact = tool_repo.get_artifact_content_ref(conn, task["context_bundle_id"])
    if artifact is None:
        return ToolExecutionResult(1, "", "context bundle artifact not found", "missing context bundle", "missing_context_bundle", 0)
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    kind = args["kind"]
    limit = min(args.get("limit", 50), 200)
    query = str(args.get("query", "")).casefold()
    path_filter = str(args.get("path", "")).strip("/")
    data = _context_query_payload(payload, kind=kind, query=query, path_filter=path_filter, limit=limit)
    record_trace_event(
        conn,
        TraceEventCreate(
            event_type="code_intelligence.query.executed",
            actor="tool_executor",
            source="code_intelligence.query_tool",
            summary=f"Code intelligence query returned {kind}",
            context=TraceContext(project_id=request["project_id"], task_id=task_id).with_tool_execution(request["id"]),
            target_type="tool_request",
            target_id=request["id"],
            status="succeeded",
            metadata={
                "kind": kind,
                "query": query,
                "path_filter": path_filter,
                "limit": limit,
                "result_count": _code_intelligence_query_count(data),
                "truncated": bool(data.get("truncated", False)),
            },
        ),
    )
    return ToolExecutionResult(
        0,
        json.dumps(data, indent=2, sort_keys=True),
        "",
        f"returned code intelligence {kind}",
        None,
        0,
    )


def _context_query_payload(
    payload: dict[str, Any],
    *,
    kind: str,
    query: str,
    path_filter: str,
    limit: int,
) -> dict[str, Any]:
    if kind == "summary":
        return {
            "task_id": payload.get("task_id"),
            "code_intelligence": payload.get("code_intelligence", {}),
            "owned_paths": payload.get("owned_paths", []),
            "selected_path_count": len(payload.get("selected_paths", [])),
            "selected_symbol_count": len(payload.get("selected_symbols", [])),
            "dependency_edge_count": len(payload.get("dependency_edges", [])),
            "unsupported_paths": payload.get("unsupported_paths", []),
        }
    values = payload.get(kind, [])
    if not isinstance(values, list):
        values = []
    filtered = [_item for _item in values if _context_item_matches(_item, query=query, path_filter=path_filter)]
    return {"kind": kind, "count": len(filtered), "items": filtered[:limit], "truncated": len(filtered) > limit}


def _code_intelligence_query_count(data: dict[str, Any]) -> int:
    count = data.get("count")
    if isinstance(count, int):
        return count
    for key in ["selected_path_count", "selected_symbol_count", "dependency_edge_count"]:
        value = data.get(key)
        if isinstance(value, int):
            return value
    return 0


def _context_item_matches(item: Any, *, query: str, path_filter: str) -> bool:
    text = json.dumps(item, sort_keys=True).casefold()
    if query and query not in text:
        return False
    if not path_filter:
        return True
    if isinstance(item, str):
        path = item.strip("/")
        return path == path_filter or path.startswith(f"{path_filter}/")
    if isinstance(item, dict):
        paths = [
            str(item.get(key, "")).strip("/")
            for key in ["path", "source_path", "target_path"]
            if item.get(key)
        ]
        return any(path == path_filter or path.startswith(f"{path_filter}/") for path in paths)
    return False
