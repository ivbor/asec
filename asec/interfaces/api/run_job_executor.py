from __future__ import annotations

from typing import Any

from asec.model_clients.codex_cli import CodexCliClient
from asec.runtime.app import AppContext, run_async as run_app_async
from asec.storage.db import transaction

from .requests import ExecutionRequest
from .run_jobs import get_run_job, list_run_jobs, mark_run_job_completed, mark_run_job_failed, mark_run_job_running


async def execute_run_request(app: AppContext, request: ExecutionRequest) -> list[dict[str, Any]]:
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
    results = await run_app_async(
        app,
        project_id=request.project_id,
        actor=request.actor,
        interval_seconds=request.interval_seconds,
        max_ticks=request.max_ticks,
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
    )
    return [result.to_dict() for result in results]


async def execute_persisted_run_job(app: AppContext, run_id: str, request_body: dict[str, Any]) -> dict[str, Any]:
    request = ExecutionRequest.from_body(request_body, mode="run-job")
    with app.connect() as conn, transaction(conn):
        mark_run_job_running(conn, run_id, request=request_body)
    return await complete_started_run_job(app, run_id, request)


async def execute_queued_run_jobs(
    app: AppContext,
    *,
    limit: int = 1,
    project_id: str | None = None,
    max_ticks: int | None = None,
) -> dict[str, Any]:
    with app.connect() as conn:
        queued = list_run_jobs(conn, status="queued", project_id=project_id, limit=limit)
    executed: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    for job in queued:
        request_body = dict(job["request"])
        if max_ticks is not None:
            request_body["max_ticks"] = max_ticks
        try:
            executed.append(await execute_persisted_run_job(app, job["id"], request_body))
        except Exception as exc:
            failed.append({"run_id": job["id"], "error": str(exc)})
    return {"executed": executed, "failed": failed}


async def complete_started_run_job(app: AppContext, run_id: str, request: ExecutionRequest) -> dict[str, Any]:
    try:
        results = await execute_run_request(app, request)
    except Exception as exc:
        with app.connect() as conn, transaction(conn):
            mark_run_job_failed(conn, run_id, error=str(exc))
        raise
    with app.connect() as conn, transaction(conn):
        mark_run_job_completed(conn, run_id, results=results)
        return get_run_job(conn, run_id)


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
