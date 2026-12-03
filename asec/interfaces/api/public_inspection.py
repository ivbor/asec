from __future__ import annotations

from pathlib import Path

from asec.benchmarking import get_project_benchmark_snapshot
from asec.control.storage.repositories.projects import get_project
from asec.control_plane.evidence import get_artifact_inspection, get_evidence_views, get_trace_inspection
from asec.control_plane.evidence import get_case_activity
from asec.control_plane.inspection import get_task_inspection
from asec.decision_graph import get_case_projection
from asec.runtime.app import AppContext

from . import parsing
from .types import ApiResponse


def evidence(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(
            200,
            get_evidence_views(
                conn,
                app.config,
                project_id=parsing.query_one(query, "project_id"),
                limit=parsing.limit(query),
                offset=parsing.offset(query),
            ),
        )


def benchmarks(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, get_project_benchmark_snapshot(conn, app.config, project_id=parsing.query_one(query, "project_id")))


def task_inspection(app: AppContext, task_id: str, query: dict[str, list[str]]) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, get_task_inspection(conn, task_id=task_id, project_id=parsing.query_one(query, "project_id")))


def case(app: AppContext, task_id: str) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, get_case_projection(conn, app.config, task_id=task_id))


def case_activity(app: AppContext, task_id: str) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, get_case_activity(conn, app.config, task_id=task_id))


def gui(app: AppContext) -> ApiResponse:
    content = (Path(__file__).parents[1] / "gui" / "dashboard.html").read_bytes()
    return ApiResponse(200, {}, content_type="text/html; charset=utf-8", raw_body=content)


def cases(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    project_id = parsing.query_one(query, "project_id")
    limit = parsing.limit(query)
    offset = parsing.offset(query)
    with app.connect() as conn:
        if project_id is not None and get_project(conn, project_id) is None:
            raise ValueError(f"project not found: {project_id}")
        where = "WHERE project_id = ?" if project_id is not None else ""
        params: list[object] = [project_id] if project_id is not None else []
        rows = conn.execute(
            f"SELECT id, title, status, created_at, updated_at FROM tasks {where} ORDER BY created_at ASC, id ASC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
        cases = []
        for row in rows:
            projection = get_case_projection(conn, app.config, task_id=row["id"])
            cases.append(
                {
                    "task_id": row["id"],
                    "title": row["title"],
                    "task_status": row["status"],
                    "available_choices": projection["available_choices"],
                    "verification": projection["verification"],
                    "requires_operator_input": projection["requires_operator_input"],
                    "updated_at": row["updated_at"],
                }
            )
        return ApiResponse(
            200,
            {
                "cases": cases,
                "pagination": {"limit": limit, "offset": offset},
            },
        )


def artifact_inspection(app: AppContext, artifact_id: str, query: dict[str, list[str]]) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(
            200,
            get_artifact_inspection(
                conn,
                app.config,
                artifact_id=artifact_id,
                project_id=parsing.query_one(query, "project_id"),
                include_preview=parsing.query_one(query, "include_preview") == "true",
            ),
        )


def trace_inspection(app: AppContext, event_id: str, query: dict[str, list[str]]) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, get_trace_inspection(conn, event_id=event_id, project_id=parsing.query_one(query, "project_id")))
