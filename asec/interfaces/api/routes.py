from __future__ import annotations

import inspect
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from asec.runtime.app import AppContext

from . import parsing
from . import debug as debug_handlers
from . import public_a2a, public_architecture, public_inspection, public_server, public_tool_gap, public_workflow
from .auth import enforce_api_authorization
from .errors import ApiError, Forbidden
from .metadata import (
    DEBUG_CLI_API_PARITY,
    PUBLIC_CLI_API_EXCEPTIONS,
    PUBLIC_CLI_API_PARITY,
    local_control_route_patterns,
    openapi_document,
    parity_document,
)
from .router import RouteDefinition, RouteHandler, dispatch_route
from .types import ApiRequest, ApiResponse


def _health(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
    return ApiResponse(200, {"status": "ok"})


def _openapi(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
    return ApiResponse(200, openapi_document())


def _parity(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
    return ApiResponse(200, parity_document())


def _app(handler: Callable[[AppContext], ApiResponse]) -> RouteHandler:
    async def call(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
        return await _maybe_await(handler(app))

    return call


def _query(handler: Callable[[AppContext, dict[str, list[str]]], ApiResponse]) -> RouteHandler:
    async def call(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
        return await _maybe_await(handler(app, query))

    return call


def _body(handler: Callable[[AppContext, dict[str, Any]], ApiResponse]) -> RouteHandler:
    async def call(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
        return await _maybe_await(handler(app, body))

    return call


def _param(param_name: str, handler: Callable[[AppContext, str], ApiResponse]) -> RouteHandler:
    async def call(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
        return await _maybe_await(handler(app, params[param_name]))

    return call


def _param_query(param_name: str, handler: Callable[[AppContext, str, dict[str, list[str]]], ApiResponse]) -> RouteHandler:
    async def call(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
        return await _maybe_await(handler(app, params[param_name], query))

    return call


def _param_body(param_name: str, handler: Callable[[AppContext, str, dict[str, Any]], ApiResponse]) -> RouteHandler:
    async def call(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
        return await _maybe_await(handler(app, params[param_name], body))

    return call


def _task_action(action: str) -> RouteHandler:
    def call(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
        return public_workflow.task_action(app, params["task_id"], action, body)

    return call


def _requirements_decision(decision: str) -> RouteHandler:
    def call(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
        return public_workflow.decide_requirements(app, params["project_id"], decision, body)

    return call


def _architecture_package_action(action: str) -> RouteHandler:
    def call(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
        return public_architecture.architecture_package_action(app, params["package_id"], action, body)

    return call


def _architecture_package_record(record_type: str) -> RouteHandler:
    def call(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
        return public_architecture.architecture_package_records(app, params["package_id"], record_type)

    return call


def _create_architecture_package_record(record_type: str) -> RouteHandler:
    def call(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
        return public_architecture.create_architecture_package_record(app, params["package_id"], record_type, body)

    return call


def _async_job_unblock(action: str) -> RouteHandler:
    def call(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
        return public_server.async_job_unblock(app, params["job_id"], action, body)

    return call


def _worker_run_unblock(action: str) -> RouteHandler:
    def call(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
        return public_server.worker_run_unblock(app, params["worker_run_id"], action, body)

    return call


def _worker_team_unblock(action: str) -> RouteHandler:
    def call(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
        return public_server.worker_team_unblock(app, params["worker_team_id"], action, body)

    return call


def _tool_gap_action(action: str) -> RouteHandler:
    def call(app: AppContext, query: dict[str, list[str]], body: dict[str, Any], params: dict[str, str]) -> ApiResponse:
        proposal_id = params["proposal_artifact_id"]
        if action == "approve":
            return public_tool_gap.approve_tool_gap(app, proposal_id, body)
        if action == "reject":
            return public_tool_gap.reject_tool_gap(app, proposal_id, body)
        if action == "mark-implemented":
            return public_tool_gap.mark_tool_gap_implemented(app, proposal_id, body)
        if action == "enable":
            return public_tool_gap.enable_tool_gap(app, proposal_id, body)
        if action == "disable":
            return public_tool_gap.disable_tool_gap(app, proposal_id, body)
        raise ValueError(f"unknown tool-gap action: {action}")

    return call


ROUTES: tuple[RouteDefinition, ...] = (
    RouteDefinition("GET", "/health", _health),
    RouteDefinition("GET", "/.well-known/agent.json", _app(public_a2a.agent_card)),
    RouteDefinition("GET", "/a2a/v1/card", _app(public_a2a.agent_card)),
    RouteDefinition("GET", "/openapi.json", _openapi),
    RouteDefinition("GET", "/api/parity", _parity),
    RouteDefinition("GET", "/control-plane/status", _query(public_inspection.status)),
    RouteDefinition("GET", "/control-plane/queue", _query(public_inspection.queue)),
    RouteDefinition("GET", "/control-plane/evidence", _query(public_inspection.evidence)),
    RouteDefinition("GET", "/control-plane/graph", _query(public_inspection.graph)),
    RouteDefinition("GET", "/control-plane/benchmarks", _query(public_inspection.benchmarks)),
    RouteDefinition("GET", "/control-plane/projects", _app(public_workflow.projects)),
    RouteDefinition("GET", "/a2a/v1/tasks", _query(public_a2a.list_tasks)),
    RouteDefinition("GET", "/a2a/v1/tasks/<task_id>", _param("task_id", public_a2a.get_task)),
    RouteDefinition("GET", "/a2a/v1/tasks/<task_id>/events", _param("task_id", public_a2a.task_events)),
    RouteDefinition("GET", "/a2a/v1/tasks/<task_id>/stream", _param("task_id", public_a2a.task_event_stream)),
    RouteDefinition("GET", "/a2a/v1/push-notifications", _query(public_a2a.list_push_notifications)),
    RouteDefinition("GET", "/control-plane/async-jobs", _query(public_server.async_jobs)),
    RouteDefinition("GET", "/control-plane/custom-tool-capabilities", _query(public_tool_gap.list_custom_tool_capabilities)),
    RouteDefinition("GET", "/control-plane/custom-tool-capabilities/<registry_id>", _param("registry_id", public_tool_gap.show_custom_tool_capability)),
    RouteDefinition("GET", "/control-plane/tool-gaps", _query(public_tool_gap.list_tool_gaps)),
    RouteDefinition("GET", "/control-plane/tool-gaps/<proposal_artifact_id>", _param("proposal_artifact_id", public_tool_gap.show_tool_gap)),
    RouteDefinition("GET", "/control-plane/architecture/packages", _query(public_architecture.architecture_packages)),
    RouteDefinition("GET", "/control-plane/architecture/packages/latest", _query(public_architecture.latest_architecture_package)),
    RouteDefinition("GET", "/control-plane/architecture/packages/<package_id>", _param("package_id", public_architecture.architecture_package)),
    RouteDefinition("GET", "/control-plane/architecture/decisions", _query(public_architecture.architecture_decisions)),
    RouteDefinition("GET", "/control-plane/architecture/decisions/<decision_id>", _param("decision_id", public_architecture.architecture_decision)),
    RouteDefinition("GET", "/control-plane/architecture/packages/<package_id>/reviews", _architecture_package_record("reviews")),
    RouteDefinition("GET", "/control-plane/architecture/packages/<package_id>/boundaries", _architecture_package_record("boundaries")),
    RouteDefinition("GET", "/control-plane/architecture/revisions", _query(public_architecture.architecture_revisions)),
    RouteDefinition("GET", "/control-plane/architecture/revisions/<revision_id>", _param("revision_id", public_architecture.architecture_revision)),
    RouteDefinition("GET", "/control-plane/projects/<project_id>/requirements", _param("project_id", public_workflow.requirements)),
    RouteDefinition("GET", "/control-plane/projects/<project_id>/requirements/check", _param("project_id", public_workflow.requirements_check)),
    RouteDefinition("GET", "/control-plane/projects/<project_id>/requirements/history", _param("project_id", public_workflow.requirements_history)),
    RouteDefinition("GET", "/control-plane/artifacts/<artifact_id>", _param_query("artifact_id", public_inspection.artifact_inspection)),
    RouteDefinition("GET", "/control-plane/traces/<event_id>", _param_query("event_id", public_inspection.trace_inspection)),
    RouteDefinition("GET", "/control-plane/tasks/<task_id>", _param_query("task_id", public_inspection.task_inspection)),
    RouteDefinition("GET", "/control-plane/worker-teams/<team_id>/inspect", _param_query("team_id", public_inspection.worker_team_inspection)),
    RouteDefinition("POST", "/control-plane/tick", _body(public_server.tick_route)),
    RouteDefinition("POST", "/control-plane/run", _body(public_server.run_route)),
    RouteDefinition("POST", "/control-plane/runs", _body(public_server.create_run_job_route)),
    RouteDefinition("POST", "/control-plane/runs/execute-queued", _body(public_server.execute_queued_run_jobs_route)),
    RouteDefinition("GET", "/control-plane/runs/<run_id>", _param("run_id", public_server.get_run_job_route)),
    RouteDefinition("POST", "/control-plane/runs/<run_id>/execute", _param_body("run_id", public_server.execute_run_job_route)),
    RouteDefinition("POST", "/control-plane/runs/<run_id>/cancel", _param("run_id", public_server.cancel_run_job_route)),
    RouteDefinition("POST", "/a2a/v1/rpc", _body(public_a2a.rpc)),
    RouteDefinition("POST", "/a2a/v1/message:send", _body(public_a2a.send_message)),
    RouteDefinition("POST", "/a2a/v1/tasks/<task_id>/complete", _param_body("task_id", public_a2a.complete_task)),
    RouteDefinition("POST", "/control-plane/init", _app(public_workflow.init_storage)),
    RouteDefinition("POST", "/control-plane/projects", _body(public_workflow.create_project_route)),
    RouteDefinition("POST", "/control-plane/tasks", _body(public_workflow.create_task_route)),
    RouteDefinition("POST", "/control-plane/tool-gaps", _body(public_tool_gap.propose_tool_gap)),
    RouteDefinition("POST", "/control-plane/tool-gaps/<proposal_artifact_id>/approve", _tool_gap_action("approve")),
    RouteDefinition("POST", "/control-plane/tool-gaps/<proposal_artifact_id>/reject", _tool_gap_action("reject")),
    RouteDefinition("POST", "/control-plane/tool-gaps/<proposal_artifact_id>/mark-implemented", _tool_gap_action("mark-implemented")),
    RouteDefinition("POST", "/control-plane/tool-gaps/<proposal_artifact_id>/enable", _tool_gap_action("enable")),
    RouteDefinition("POST", "/control-plane/tool-gaps/<proposal_artifact_id>/disable", _tool_gap_action("disable")),
    RouteDefinition("POST", "/control-plane/custom-tool-capabilities/<registry_id>", _param_body("registry_id", public_tool_gap.update_custom_tool_capability)),
    RouteDefinition("POST", "/control-plane/tasks/<task_id>/transition", _task_action("transition")),
    RouteDefinition("POST", "/control-plane/tasks/<task_id>/replace-scope", _task_action("replace-scope")),
    RouteDefinition("POST", "/control-plane/architecture/packages", _body(public_architecture.create_architecture_package_route)),
    RouteDefinition("POST", "/control-plane/architecture/packages/<package_id>/approve", _architecture_package_action("approve")),
    RouteDefinition("POST", "/control-plane/architecture/packages/<package_id>/request-revision", _architecture_package_action("request-revision")),
    RouteDefinition("POST", "/control-plane/projects/<project_id>/requirements", _param_body("project_id", public_workflow.update_requirements_route)),
    RouteDefinition("POST", "/control-plane/projects/<project_id>/requirements/approve", _requirements_decision("approve")),
    RouteDefinition("POST", "/control-plane/projects/<project_id>/requirements/reject", _requirements_decision("reject")),
    RouteDefinition("POST", "/control-plane/projects/<project_id>/requirements/summarize", _param_body("project_id", public_workflow.summarize_requirements_route)),
    RouteDefinition("POST", "/control-plane/architecture/decisions", _body(public_architecture.create_architecture_decision_route)),
    RouteDefinition("POST", "/control-plane/architecture/decisions/<decision_id>/status", _param_body("decision_id", public_architecture.update_architecture_decision_status_route)),
    RouteDefinition("POST", "/control-plane/architecture/packages/<package_id>/reviews", _create_architecture_package_record("reviews")),
    RouteDefinition("POST", "/control-plane/architecture/packages/<package_id>/boundaries", _create_architecture_package_record("boundaries")),
    RouteDefinition("POST", "/control-plane/architecture/revisions", _body(public_architecture.create_architecture_revision_route)),
    RouteDefinition("POST", "/control-plane/architecture/packages/<package_id>/approve-for-sprint", _param_body("package_id", public_architecture.approve_architecture_for_sprint)),
    RouteDefinition("POST", "/control-plane/unblock/async-jobs/<job_id>/retry", _async_job_unblock("retry")),
    RouteDefinition("POST", "/control-plane/unblock/async-jobs/<job_id>/abandon", _async_job_unblock("abandon")),
    RouteDefinition("POST", "/control-plane/unblock/async-jobs/<job_id>/recover", _async_job_unblock("recover")),
    RouteDefinition("POST", "/control-plane/unblock/worker-runs/<worker_run_id>/safe-decide", _worker_run_unblock("safe-decide")),
    RouteDefinition("POST", "/control-plane/unblock/worker-teams/<worker_team_id>/apply-review", _worker_team_unblock("apply-review")),
    RouteDefinition("POST", "/debug/cli", _body(debug_handlers.debug_cli)),
)

async def handle_api_request_async(app: AppContext, request: ApiRequest) -> ApiResponse:
    parsed = urlparse(request.target)
    path_parts = [part for part in parsed.path.split("/") if part]
    query = parse_qs(parsed.query)
    method = request.method.upper()
    try:
        local_control_route = _is_local_control_route(method, path_parts)
        enforce_api_authorization(
            app,
            method=method,
            path_parts=path_parts,
            headers=request.headers,
            local_control_route=local_control_route,
        )
        return await _dispatch(app, method, path_parts, query, parsing.json_body(request.body))
    except ApiError as exc:
        return _error(exc.status, str(exc), code=exc.code)
    except ValueError as exc:
        if _is_not_found_value_error(exc):
            return _error(404, str(exc), code="not_found")
        return _error(400, str(exc))
    except Exception:
        # Keep service failures from tearing down the HTTP adapter or exposing
        # implementation details to a local UI/client.
        return _error(500, "internal server error", code="internal_error")


async def _dispatch(
    app: AppContext,
    method: str,
    path_parts: list[str],
    query: dict[str, list[str]],
    body: dict[str, Any],
) -> ApiResponse:
    if _is_local_control_route(method, path_parts) and not app.local_control_enabled:
        raise Forbidden("local control route is disabled for this API server")
    response = await dispatch_route(ROUTES, app, method, path_parts, query, body)
    if response is not None:
        return response
    return _error(404, "route not found")


def _error(status: int, message: str, *, code: str | None = None) -> ApiResponse:
    code = code or ("not_found" if status == 404 else "forbidden" if status == 403 else "invalid_request")
    return ApiResponse(status, {"error": {"code": code, "message": message}})


async def _maybe_await(value: Any) -> ApiResponse:
    if inspect.isawaitable(value):
        value = await value
    return value


def _is_local_control_route(method: str, path_parts: list[str]) -> bool:
    for route_method, route_path in local_control_route_patterns():
        if RouteDefinition(route_method, route_path, _health).match(method, path_parts) is not None:
            return True
    return False


def _is_not_found_value_error(exc: ValueError) -> bool:
    message = str(exc).lower()
    return " not found:" in message or " not found for " in message
