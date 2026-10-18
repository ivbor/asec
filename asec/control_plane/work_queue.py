from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
from typing import Any

from asec.graph.main.status import get_main_tick_status
from asec.control.workflow_gates import list_workflow_gates
from asec.runtime.constants import TASK_STATUSES, WORKER_RUN_STATUSES, WORKER_TEAM_STATUSES


def get_work_queue(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
    task_status: str | None = None,
    worker_run_status: str | None = None,
    worker_team_status: str | None = None,
    async_job_status: str | None = None,
) -> dict[str, Any]:
    """Return a compact operator/UI queue view without requiring SQL access."""
    return {
        "status": get_main_tick_status(conn, project_id=project_id).to_dict(),
        "tasks": _list_tasks(conn, project_id=project_id, status=task_status, limit=limit, offset=offset),
        "worker_runs": _list_worker_runs(conn, project_id=project_id, status=worker_run_status, limit=limit, offset=offset),
        "worker_team_reviews": _list_worker_team_reviews(conn, project_id=project_id, status=worker_team_status, limit=limit, offset=offset),
        "async_dispatch_jobs": _list_async_dispatch_jobs(conn, project_id=project_id, status=async_job_status, limit=limit, offset=offset),
        "workflow_gates": list_workflow_gates(conn, project_id=project_id, status="open", limit=limit, offset=offset),
        "pagination": {"limit": limit, "offset": offset},
    }


def _project_clause(project_id: str | None, *, table_alias: str | None = None) -> tuple[str, list[str]]:
    if project_id is None:
        return "", []
    prefix = f"{table_alias}." if table_alias else ""
    return f" AND {prefix}project_id = ?", [project_id]


def _list_tasks(conn: DatabaseConnection, *, project_id: str | None, status: str | None, limit: int, offset: int) -> list[dict[str, Any]]:
    project_filter, params = _project_clause(project_id)
    status_filter = " AND status = ?" if status is not None else ""
    if status is not None:
        params.append(status)
    rows = conn.execute(
        f"""
        SELECT id, project_id, sprint_id, title, status, owner_role,
               context_bundle_id, updated_at, created_at
        FROM tasks
        WHERE status IN ('planned', 'ready', 'running', 'needs_review', 'changes_requested', 'blocked', 'failed')
        {project_filter}
        {status_filter}
        ORDER BY updated_at DESC, created_at DESC
        LIMIT ? OFFSET ?
        """,
        (*params, limit, offset),
    ).fetchall()
    return [
        {
            "id": row["id"],
            "project_id": row["project_id"],
            "sprint_id": row["sprint_id"],
            "title": row["title"],
            "status": row["status"],
            "owner_role": row["owner_role"],
            "has_context": row["context_bundle_id"] is not None,
            "updated_at": row["updated_at"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def _list_worker_runs(conn: DatabaseConnection, *, project_id: str | None, status: str | None, limit: int, offset: int) -> list[dict[str, Any]]:
    project_filter, params = _project_clause(project_id, table_alias="wr")
    status_filter = " AND wr.status = ?" if status is not None else ""
    if status is not None:
        params.append(status)
    rows = conn.execute(
        f"""
        SELECT wr.id, wr.task_id, wr.project_id, t.title AS task_title, wr.status,
               wr.result_ref, wr.started_at, wr.submitted_at, wr.completed_at,
               r.verdict AS review_verdict,
               link.policy_outcome AS review_policy_outcome
        FROM worker_runs wr
        JOIN tasks t ON t.id = wr.task_id
        LEFT JOIN worker_reviews link ON link.worker_run_id = wr.id
        LEFT JOIN reviews r ON r.id = link.review_id
        WHERE wr.status IN ('submitted_for_review', 'reviewed', 'changes_requested', 'rejected')
        {project_filter}
        {status_filter}
        ORDER BY COALESCE(wr.submitted_at, wr.started_at) DESC
        LIMIT ? OFFSET ?
        """,
        (*params, limit, offset),
    ).fetchall()
    return [
        {
            "id": row["id"],
            "task_id": row["task_id"],
            "project_id": row["project_id"],
            "task_title": row["task_title"],
            "status": row["status"],
            "result_ref": row["result_ref"],
            "review_verdict": row["review_verdict"],
            "review_policy_outcome": _json_object(row["review_policy_outcome"]),
            "started_at": row["started_at"],
            "submitted_at": row["submitted_at"],
            "completed_at": row["completed_at"],
        }
        for row in rows
    ]


def _list_worker_team_reviews(
    conn: DatabaseConnection,
    *,
    project_id: str | None,
    status: str | None,
    limit: int,
    offset: int,
) -> list[dict[str, Any]]:
    project_filter, params = _project_clause(project_id, table_alias="wt")
    status_filter = " AND wt.status = ?" if status is not None else ""
    if status is not None:
        params.append(status)
    rows = conn.execute(
        f"""
        SELECT wt.id, wt.task_id, wt.project_id, t.title AS task_title, wt.status,
               wt.completed_at, wt.metadata
        FROM worker_teams wt
        JOIN tasks t ON t.id = wt.task_id
        WHERE wt.status IN ('succeeded', 'blocked', 'failed', 'running')
        {project_filter}
        {status_filter}
        ORDER BY COALESCE(wt.completed_at, wt.started_at) DESC
        LIMIT ?
        """,
        (*params, limit),
    ).fetchall()
    items: list[dict[str, Any]] = []
    for row in rows:
        metadata = json.loads(row["metadata"])
        parent_review = metadata.get("parent_review")
        last_decision = metadata.get("last_parent_review_decision")
        if not parent_review and not last_decision and row["status"] != "running":
            continue
        items.append(
            {
                "id": row["id"],
                "task_id": row["task_id"],
                "project_id": row["project_id"],
                "task_title": row["task_title"],
                "status": row["status"],
                "completed_at": row["completed_at"],
                "recommended_action": parent_review.get("recommended_action") if isinstance(parent_review, dict) else None,
                "policy_outcome": _parent_review_policy(parent_review, last_decision),
                "last_decision": last_decision.get("decision") if isinstance(last_decision, dict) else None,
            }
        )
    return items[offset : offset + limit]


def _list_async_dispatch_jobs(
    conn: DatabaseConnection,
    *,
    project_id: str | None,
    status: str | None,
    limit: int,
    offset: int,
) -> list[dict[str, Any]]:
    project_filter, params = _project_clause(project_id)
    status_filter = " AND status = ?" if status is not None else ""
    if status is not None:
        params.append(status)
    rows = conn.execute(
        f"""
        SELECT id, project_id, status, sprint_worker_run_id, dispatch_options, error, created_at, started_at, completed_at, metadata
        FROM async_dispatch_jobs
        WHERE status IN ('queued', 'running', 'failed')
        {project_filter}
        {status_filter}
        ORDER BY created_at DESC
        LIMIT ? OFFSET ?
        """,
        (*params, limit, offset),
    ).fetchall()
    return [
        {
            "id": row["id"],
            "project_id": row["project_id"],
            "status": row["status"],
            "sprint_worker_run_id": row["sprint_worker_run_id"],
            "dispatch_options": json.loads(row["dispatch_options"]),
            "error": row["error"],
            "created_at": row["created_at"],
            "started_at": row["started_at"],
            "completed_at": row["completed_at"],
            "metadata": json.loads(row["metadata"]),
        }
        for row in rows
    ]


def _json_object(raw: str | None) -> dict[str, Any]:
    if raw is None:
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _parent_review_policy(parent_review: Any, last_decision: Any) -> dict[str, Any] | None:
    if isinstance(parent_review, dict) and isinstance(parent_review.get("policy_outcome"), dict):
        return parent_review["policy_outcome"]
    if isinstance(last_decision, dict) and isinstance(last_decision.get("policy_outcome"), dict):
        return last_decision["policy_outcome"]
    return None
