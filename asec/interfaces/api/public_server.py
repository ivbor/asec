from __future__ import annotations

from typing import Any

from asec.control_plane.unblock import (
    abandon_async_dispatch,
    apply_safe_worker_review,
    apply_worker_team_review,
    recover_async_dispatch,
    retry_async_dispatch,
)
from asec.model_clients.codex_cli import CodexCliClient

from asec.runtime.app import AppContext, tick_async
from asec.storage.db import transaction
from asec.worker.async_dispatch_jobs import list_async_dispatch_jobs

from . import parsing
from .errors import InvalidRequest, NotFound
from .requests import ExecutionRequest
from .run_job_executor import complete_started_run_job, execute_persisted_run_job, execute_queued_run_jobs, execute_run_request
from .run_jobs import (
    cancel_run_job,
    create_run_job,
    get_run_job,
    mark_run_job_running,
)
from .types import ApiResponse


def async_jobs(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    status = parsing.status_filter(query, "status", {"queued", "running", "completed", "failed", "abandoned"})
    with app.connect() as conn:
        jobs = list_async_dispatch_jobs(
            conn,
            project_id=parsing.query_one(query, "project_id"),
            status=status,
        )
    return ApiResponse(200, {"async_dispatch_jobs": jobs})


async def tick_route(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    request = ExecutionRequest.from_body(body, mode="tick")
    worker_client_factory = (
        _codex_client_factory(
            request.model_sandbox,
            request.model_timeout_seconds,
            request.model,
        )
        if request.dispatch_workers
        else None
    )
    planning_client_factory = (
        _codex_client_factory(
            request.model_sandbox,
            request.model_timeout_seconds,
            request.model,
        )
        if request.execute_planning_models
        else None
    )
    result = await tick_async(
        app,
        project_id=request.project_id,
        actor=request.actor,
        dispatch_workers=request.dispatch_workers,
        client_factory=worker_client_factory,
        team_lead_client_factory=worker_client_factory,
        architecture_client_factory=planning_client_factory,
        engineering_lead_client_factory=planning_client_factory,
        sprint_planner_client_factory=planning_client_factory,
        max_workers=request.max_workers,
        max_tool_rounds=request.max_tool_rounds,
        enforce_tool_loop=request.enforce_tool_loop,
        isolate_worktrees=request.isolate_worktrees,
        async_worker_dispatch=request.async_worker_dispatch,
        background_async_worker_dispatch=request.background_async_worker_dispatch,
        execute_metadata=_execution_metadata("api_tick", request),
    )
    return ApiResponse(200, {"result": result.to_dict()})


async def run_route(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    request = ExecutionRequest.from_body(body, mode="run")
    return ApiResponse(200, {"results": await execute_run_request(app, request)})


async def create_run_job_route(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    request = ExecutionRequest.from_body(body, mode="run-job")
    with app.connect() as conn, transaction(conn):
        run_id = create_run_job(conn, request=body)
        if request.max_ticks is None:
            job = get_run_job(conn, run_id)
            return ApiResponse(202, {"run": job})
        mark_run_job_running(conn, run_id)
    return ApiResponse(201, {"run": await complete_started_run_job(app, run_id, request)})


async def execute_run_job_route(app: AppContext, run_id: str, body: dict[str, Any]) -> ApiResponse:
    with app.connect() as conn, transaction(conn):
        job = get_run_job(conn, run_id)
        request_body = {**job["request"], **body}
        request = ExecutionRequest.from_body(request_body, mode="run-job")
        if request.max_ticks is None:
            raise InvalidRequest("max_ticks is required to execute a queued run job over HTTP")
    return ApiResponse(200, {"run": await execute_persisted_run_job(app, run_id, request_body)})


async def execute_queued_run_jobs_route(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    max_ticks = parsing.required_body_int(body, "max_ticks")
    if max_ticks < 1:
        raise InvalidRequest("max_ticks must be at least 1")
    limit = parsing.body_int(body, "limit") or 1
    if not 1 <= limit <= 50:
        raise InvalidRequest("limit must be between 1 and 50")
    return ApiResponse(
        200,
        await execute_queued_run_jobs(
            app,
            limit=limit,
            project_id=parsing.body_string(body, "project_id"),
            max_ticks=max_ticks,
        ),
    )


def get_run_job_route(app: AppContext, run_id: str) -> ApiResponse:
    with app.connect() as conn:
        return ApiResponse(200, {"run": get_run_job(conn, run_id)})


def cancel_run_job_route(app: AppContext, run_id: str) -> ApiResponse:
    with app.connect() as conn, transaction(conn):
        return ApiResponse(200, {"run": cancel_run_job(conn, run_id)})


def async_job_unblock(app: AppContext, job_id: str, action: str, body: dict[str, Any]) -> ApiResponse:
    actor = parsing.body_string(body, "actor")
    with app.connect() as conn, transaction(conn):
        if action == "retry":
            return ApiResponse(200, retry_async_dispatch(conn, app.config, job_id=job_id, actor=actor or "operator"))
        if action == "abandon":
            reason = parsing.required_body_string(body, "reason")
            return ApiResponse(
                200,
                abandon_async_dispatch(conn, app.config, job_id=job_id, reason=reason, actor=actor or "operator"),
            )
        if action == "recover":
            reason = parsing.required_body_string(body, "reason")
            return ApiResponse(
                200,
                recover_async_dispatch(conn, app.config, job_id=job_id, reason=reason, actor=actor or "operator"),
            )
    raise NotFound("route not found")


def worker_run_unblock(app: AppContext, worker_run_id: str, action: str, body: dict[str, Any]) -> ApiResponse:
    if action != "safe-decide":
        raise NotFound("route not found")
    actor = parsing.body_string(body, "actor") or "autonomy"
    with app.connect() as conn, transaction(conn):
        return ApiResponse(200, apply_safe_worker_review(conn, app.config, worker_run_id=worker_run_id, actor=actor))


def worker_team_unblock(app: AppContext, worker_team_id: str, action: str, body: dict[str, Any]) -> ApiResponse:
    if action != "apply-review":
        raise NotFound("route not found")
    with app.connect() as conn, transaction(conn):
        return ApiResponse(
            200,
            apply_worker_team_review(
                conn,
                app.config,
                worker_team_id=worker_team_id,
                decision=parsing.body_string(body, "decision"),
                actor=parsing.body_string(body, "actor") or "operator",
            ),
        )


def _codex_client_factory(
    model_sandbox: str,
    timeout_seconds: float,
    model: str | None,
):
    return lambda: CodexCliClient(
        model=model,
        sandbox=model_sandbox,
        timeout_seconds=timeout_seconds,
    )


def _execution_metadata(mode: str, request: ExecutionRequest) -> dict[str, object]:
    metadata: dict[str, object] = {"mode": mode, "model_timeout_seconds": request.model_timeout_seconds}
    if request.model:
        metadata["model"] = request.model
    return metadata
