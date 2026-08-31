from __future__ import annotations

from asec.benchmarking import get_project_benchmark_snapshot
from asec.control_plane.evidence import get_artifact_inspection, get_evidence_views, get_trace_inspection
from asec.control_plane.inspection import get_task_inspection, get_worker_team_inspection
from asec.control_plane.work_queue import get_work_queue
from asec.graph.main.status import get_main_tick_status
from asec.graph.view import GRAPH_BUILDERS, get_graph_view
from asec.runtime.app import AppContext
from asec.runtime.constants import TASK_STATUSES, WORKER_RUN_STATUSES, WORKER_TEAM_STATUSES

from . import parsing
from .errors import InvalidRequest
from .types import ApiResponse


def queue(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    project_id = parsing.query_one(query, "project_id")
    page_limit = parsing.limit(query)
    page_offset = parsing.offset(query)
    task_status = parsing.status_filter(query, "task_status", TASK_STATUSES)
    worker_run_status = parsing.status_filter(query, "worker_run_status", WORKER_RUN_STATUSES)
    worker_team_status = parsing.status_filter(query, "worker_team_status", WORKER_TEAM_STATUSES)
    async_job_status = parsing.status_filter(query, "async_job_status", {"queued", "running", "completed", "failed", "abandoned"})
    with app.connect() as conn:
        snapshot = get_work_queue(
            conn,
            project_id=project_id,
            limit=page_limit,
            offset=page_offset,
            task_status=task_status,
            worker_run_status=worker_run_status,
            worker_team_status=worker_team_status,
            async_job_status=async_job_status,
        )
    return ApiResponse(200, snapshot)


def status(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    project_id = parsing.query_one(query, "project_id")
    with app.connect() as conn:
        tick_status = get_main_tick_status(conn, app.config, project_id=project_id).to_dict()
    return ApiResponse(200, {"status": tick_status})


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


def graph(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    graph_name = parsing.query_one(query, "graph") or "main"
    if graph_name not in GRAPH_BUILDERS:
        raise InvalidRequest(f"unknown graph: {graph_name}")
    with app.connect() as conn:
        return ApiResponse(
            200,
            get_graph_view(
                conn,
                graph_name=graph_name,
                project_id=parsing.query_one(query, "project_id"),
                worker_team_id=parsing.query_one(query, "worker_team_id"),
            ),
        )


def benchmarks(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, get_project_benchmark_snapshot(conn, app.config, project_id=parsing.query_one(query, "project_id")))


def task_inspection(app: AppContext, task_id: str, query: dict[str, list[str]]) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, get_task_inspection(conn, task_id=task_id, project_id=parsing.query_one(query, "project_id")))


def worker_team_inspection(app: AppContext, worker_team_id: str, query: dict[str, list[str]]) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(
            200,
            get_worker_team_inspection(conn, worker_team_id=worker_team_id, project_id=parsing.query_one(query, "project_id")),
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
