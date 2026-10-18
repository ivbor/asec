from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .schemas import (
    ApiParameter,
    RUN_DRAIN_PROPERTIES,
    RUN_PROPERTIES,
    STRING_LIST,
    a2a_agent_card_schema,
    a2a_json_rpc_response_schema,
    a2a_push_notification_list_schema,
    a2a_task_events_schema,
    a2a_task_list_schema,
    a2a_task_schema,
    architecture_revision_response_schema,
    array_of,
    artifact_inspection_response_schema,
    benchmark_response_schema,
    debug_cli_response_schema,
    error_response_schema,
    evidence_response_schema,
    graph_response_schema,
    health_response_schema,
    object_schema,
    path_parameters,
    parity_response_schema,
    queue_response_schema,
    query_parameters_for,
    request_schema_for,
    response_schema_for,
    run_drain_response_schema,
    run_job_request_schema,
    run_response_schema,
    task_inspection_response_schema,
    trace_inspection_response_schema,
    worker_team_inspection_response_schema,
)


@dataclass(frozen=True)
class ApiEndpoint:
    method: str
    path: str
    visibility: str
    summary: str
    cli_command: tuple[str, ...] | None = None
    success_statuses: tuple[int, ...] = (200,)
    query_parameters: tuple["ApiParameter", ...] = field(default_factory=tuple)
    request_schema: dict[str, Any] | None = None
    response_schema: dict[str, Any] | None = None
    tags: tuple[str, ...] = field(default_factory=tuple)
    local_control: bool = False


PUBLIC_CLI_API_PARITY: dict[tuple[str, ...], str] = {
    ("init",): "POST /control-plane/init",
    ("project", "create"): "POST /control-plane/projects",
    ("project", "list"): "GET /control-plane/projects",
    ("task", "create"): "POST /control-plane/tasks",
    ("task", "show"): "GET /control-plane/tasks/<task_id>",
    ("task", "transition"): "POST /control-plane/tasks/<task_id>/transition",
    ("task", "replace-scope"): "POST /control-plane/tasks/<task_id>/replace-scope",
    ("requirements", "show"): "GET /control-plane/projects/<project_id>/requirements",
    ("requirements", "update"): "POST /control-plane/projects/<project_id>/requirements",
    ("requirements", "check"): "GET /control-plane/projects/<project_id>/requirements/check",
    ("requirements", "summarize"): "POST /control-plane/projects/<project_id>/requirements/summarize",
    ("requirements", "approve"): "POST /control-plane/projects/<project_id>/requirements/approve",
    ("requirements", "reject"): "POST /control-plane/projects/<project_id>/requirements/reject",
    ("requirements", "history"): "GET /control-plane/projects/<project_id>/requirements/history",
    ("server", "tick"): "POST /control-plane/tick",
    ("server", "run"): "POST /control-plane/run",
    ("server", "status"): "GET /control-plane/status",
    ("server", "async-jobs"): "GET /control-plane/async-jobs",
    ("server", "async-job", "retry"): "POST /control-plane/unblock/async-jobs/<job_id>/retry",
    ("server", "async-job", "abandon"): "POST /control-plane/unblock/async-jobs/<job_id>/abandon",
    ("server", "async-job", "recover"): "POST /control-plane/unblock/async-jobs/<job_id>/recover",
    ("architecture", "package", "create"): "POST /control-plane/architecture/packages",
    ("architecture", "package", "approve"): "POST /control-plane/architecture/packages/<package_id>/approve",
    ("architecture", "package", "request-revision"): "POST /control-plane/architecture/packages/<package_id>/request-revision",
    ("architecture", "package", "approve-for-sprint"): "POST /control-plane/architecture/packages/<package_id>/approve-for-sprint",
    ("architecture", "package", "list"): "GET /control-plane/architecture/packages",
    ("architecture", "package", "latest"): "GET /control-plane/architecture/packages/latest",
    ("architecture", "package", "show"): "GET /control-plane/architecture/packages/<package_id>",
    ("architecture", "adr", "create"): "POST /control-plane/architecture/decisions",
    ("architecture", "adr", "status"): "POST /control-plane/architecture/decisions/<decision_id>/status",
    ("architecture", "adr", "list"): "GET /control-plane/architecture/decisions",
    ("architecture", "adr", "show"): "GET /control-plane/architecture/decisions/<decision_id>",
    ("architecture", "review", "create"): "POST /control-plane/architecture/packages/<package_id>/reviews",
    ("architecture", "review", "list"): "GET /control-plane/architecture/packages/<package_id>/reviews",
    ("architecture", "boundary", "create"): "POST /control-plane/architecture/packages/<package_id>/boundaries",
    ("architecture", "boundary", "list"): "GET /control-plane/architecture/packages/<package_id>/boundaries",
    ("tool-gap", "propose"): "POST /control-plane/tool-gaps",
    ("tool-gap", "list"): "GET /control-plane/tool-gaps",
    ("tool-gap", "show"): "GET /control-plane/tool-gaps/<proposal_artifact_id>",
    ("tool-gap", "approve"): "POST /control-plane/tool-gaps/<proposal_artifact_id>/approve",
    ("tool-gap", "reject"): "POST /control-plane/tool-gaps/<proposal_artifact_id>/reject",
    ("tool-gap", "mark-implemented"): "POST /control-plane/tool-gaps/<proposal_artifact_id>/mark-implemented",
    ("tool-gap", "enable"): "POST /control-plane/tool-gaps/<proposal_artifact_id>/enable",
    ("tool-gap", "disable"): "POST /control-plane/tool-gaps/<proposal_artifact_id>/disable",
    ("tool-gap", "registry", "list"): "GET /control-plane/custom-tool-capabilities",
    ("tool-gap", "registry", "show"): "GET /control-plane/custom-tool-capabilities/<registry_id>",
    ("tool-gap", "registry", "update"): "POST /control-plane/custom-tool-capabilities/<registry_id>",
}

PUBLIC_CLI_API_EXCEPTIONS: dict[tuple[str, ...], str] = {
    ("a2a", "deliver-push"): "Operational A2A push delivery worker; A2A task/push resources are exposed through the A2A HTTP/JSON-RPC surface.",
    ("api", "serve"): "The HTTP API server process is the API surface itself.",
    ("execute",): "CLI convenience command that composes project/task creation with graph execution.",
    ("mcp", "serve"): "The MCP server process is an alternate interface over ASEC capabilities.",
}

DEBUG_CLI_API_PARITY = {
    "endpoint": "POST /debug/cli",
    "argv": "asec debug ... without the debug prefix",
}


def _success_statuses_for(command: tuple[str, ...]) -> tuple[int, ...]:
    if command in {
        ("project", "create"),
        ("task", "create"),
        ("architecture", "package", "create"),
        ("architecture", "adr", "create"),
        ("architecture", "review", "create"),
        ("architecture", "boundary", "create"),
        ("tool-gap", "propose"),
    }:
        return (201,)
    return (200,)


def _inspection_query_parameters(kind: str) -> tuple[ApiParameter, ...]:
    project = (ApiParameter("project_id", "query", False, {"type": "string"}),)
    paged = (
        *project,
        ApiParameter("limit", "query", False, {"type": "integer", "minimum": 1, "maximum": 200}),
        ApiParameter("offset", "query", False, {"type": "integer", "minimum": 0}),
    )
    if kind == "queue":
        return (
            *paged,
            ApiParameter("task_status", "query", False, {"type": "string"}),
            ApiParameter("worker_run_status", "query", False, {"type": "string"}),
            ApiParameter("worker_team_status", "query", False, {"type": "string"}),
            ApiParameter("async_job_status", "query", False, {"type": "string", "enum": ["queued", "running", "completed", "failed", "abandoned"]}),
        )
    if kind == "evidence":
        return paged
    if kind == "graph":
        return (
            *project,
            ApiParameter("graph", "query", False, {"type": "string", "enum": ["main", "pm_interview", "architecture_council", "sprint_planning", "worker_team_task"]}),
            ApiParameter("worker_team_id", "query", False, {"type": "string"}),
        )
    if kind == "artifact":
        return (
            *project,
            ApiParameter("include_preview", "query", False, {"type": "boolean"}),
        )
    return project


ENDPOINTS: tuple[ApiEndpoint, ...] = tuple(
    ApiEndpoint(
        method=route.split(" ", 1)[0],
        path=route.split(" ", 1)[1],
        visibility="public",
        summary="CLI parity endpoint for " + " ".join(command),
        cli_command=command,
        success_statuses=_success_statuses_for(command),
        query_parameters=query_parameters_for(command),
        request_schema=request_schema_for(command),
        response_schema=response_schema_for(command),
        tags=(command[0],),
    )
    for command, route in PUBLIC_CLI_API_PARITY.items()
) + (
    ApiEndpoint("GET", "/health", "public", "Health check", response_schema=health_response_schema(), tags=("health",)),
    ApiEndpoint(
        "GET",
        "/.well-known/agent.json",
        "public",
        "A2A agent card",
        response_schema=a2a_agent_card_schema(),
        tags=("a2a",),
    ),
    ApiEndpoint(
        "GET",
        "/a2a/v1/card",
        "public",
        "A2A agent card",
        response_schema=a2a_agent_card_schema(),
        tags=("a2a",),
    ),
    ApiEndpoint(
        "GET",
        "/a2a/v1/tasks",
        "public",
        "A2A task list",
        query_parameters=(
            ApiParameter("status", "query", False, {"type": "string"}),
            ApiParameter("contextId", "query", False, {"type": "string"}),
        ),
        response_schema=a2a_task_list_schema(),
        tags=("a2a",),
    ),
    ApiEndpoint(
        "GET",
        "/a2a/v1/tasks/<task_id>",
        "public",
        "A2A task state",
        response_schema=a2a_task_schema(),
        tags=("a2a",),
    ),
    ApiEndpoint(
        "GET",
        "/a2a/v1/tasks/<task_id>/events",
        "public",
        "A2A task event snapshot",
        response_schema=a2a_task_events_schema(),
        tags=("a2a",),
    ),
    ApiEndpoint(
        "GET",
        "/a2a/v1/tasks/<task_id>/stream",
        "public",
        "A2A task event stream",
        response_schema={"type": "string", "description": "Server-Sent Events stream"},
        tags=("a2a",),
    ),
    ApiEndpoint(
        "GET",
        "/a2a/v1/push-notifications",
        "public",
        "A2A push notification outbox",
        query_parameters=(
            ApiParameter("taskId", "query", False, {"type": "string"}),
            ApiParameter("status", "query", False, {"type": "string"}),
        ),
        response_schema=a2a_push_notification_list_schema(),
        tags=("a2a",),
    ),
    ApiEndpoint(
        "POST",
        "/a2a/v1/rpc",
        "public",
        "A2A JSON-RPC endpoint",
        request_schema=object_schema(),
        response_schema=a2a_json_rpc_response_schema(),
        tags=("a2a",),
    ),
    ApiEndpoint(
        "POST",
        "/a2a/v1/message:send",
        "public",
        "A2A direct message send",
        request_schema=object_schema(
            ["message"],
            {
                "message": object_schema(),
                "metadata": object_schema(),
                "contextId": {"type": "string"},
                "pushNotification": object_schema(),
                "pushNotificationConfig": object_schema(),
            },
        ),
        response_schema=a2a_task_schema(),
        tags=("a2a",),
    ),
    ApiEndpoint(
        "POST",
        "/a2a/v1/tasks/<task_id>/complete",
        "public",
        "A2A local async completion hook",
        request_schema=object_schema(properties={"message": {"type": "string"}}),
        response_schema=a2a_task_schema(),
        tags=("a2a",),
        local_control=True,
    ),
    ApiEndpoint(
        "GET",
        "/api/parity",
        "public",
        "Machine-readable API and CLI parity manifest",
        response_schema=parity_response_schema(),
        tags=("metadata",),
    ),
    ApiEndpoint(
        "GET",
        "/control-plane/queue",
        "public",
        "Control-plane queue snapshot",
        query_parameters=_inspection_query_parameters("queue"),
        response_schema=queue_response_schema(),
        tags=("inspection",),
    ),
    ApiEndpoint(
        "GET",
        "/control-plane/evidence",
        "public",
        "Evidence snapshot",
        query_parameters=_inspection_query_parameters("evidence"),
        response_schema=evidence_response_schema(),
        tags=("inspection",),
    ),
    ApiEndpoint(
        "GET",
        "/control-plane/graph",
        "public",
        "Executable graph topology",
        query_parameters=_inspection_query_parameters("graph"),
        response_schema=graph_response_schema(),
        tags=("inspection",),
    ),
    ApiEndpoint(
        "GET",
        "/control-plane/benchmarks",
        "public",
        "Observed benchmark snapshot",
        query_parameters=_inspection_query_parameters("project"),
        response_schema=benchmark_response_schema(),
        tags=("inspection",),
    ),
    ApiEndpoint(
        "GET",
        "/control-plane/worker-teams/<team_id>/inspect",
        "public",
        "Worker-team inspection",
        query_parameters=_inspection_query_parameters("project"),
        response_schema=worker_team_inspection_response_schema(),
        tags=("inspection",),
    ),
    ApiEndpoint(
        "GET",
        "/control-plane/artifacts/<artifact_id>",
        "public",
        "Artifact inspection",
        query_parameters=_inspection_query_parameters("artifact"),
        response_schema=artifact_inspection_response_schema(),
        tags=("inspection",),
    ),
    ApiEndpoint(
        "GET",
        "/control-plane/traces/<event_id>",
        "public",
        "Trace inspection",
        query_parameters=_inspection_query_parameters("project"),
        response_schema=trace_inspection_response_schema(),
        tags=("inspection",),
    ),
    ApiEndpoint(
        "GET",
        "/control-plane/architecture/revisions",
        "public",
        "Architecture package revisions",
        response_schema=object_schema(["revisions"], {"revisions": array_of(architecture_revision_response_schema())}),
        tags=("architecture",),
    ),
    ApiEndpoint(
        "GET",
        "/control-plane/architecture/revisions/<revision_id>",
        "public",
        "Architecture package revision",
        response_schema=architecture_revision_response_schema(),
        tags=("architecture",),
    ),
    ApiEndpoint(
        "POST",
        "/control-plane/runs",
        "public",
        "Create a persisted run job; bounded jobs execute inline, unbounded jobs remain queued",
        success_statuses=(201, 202),
        request_schema=run_job_request_schema(),
        response_schema=run_response_schema(),
        tags=("server",),
    ),
    ApiEndpoint(
        "POST",
        "/control-plane/runs/execute-queued",
        "public",
        "Execute queued persisted run jobs with bounded HTTP execution controls",
        request_schema=object_schema(["max_ticks"], RUN_DRAIN_PROPERTIES),
        response_schema=run_drain_response_schema(),
        tags=("server",),
    ),
    ApiEndpoint(
        "GET",
        "/control-plane/runs/<run_id>",
        "public",
        "Read a persisted run job",
        response_schema=run_response_schema(),
        tags=("server",),
    ),
    ApiEndpoint(
        "POST",
        "/control-plane/runs/<run_id>/execute",
        "public",
        "Execute a queued persisted run job with bounded HTTP execution controls",
        request_schema=object_schema(["max_ticks"], RUN_PROPERTIES),
        response_schema=run_response_schema(),
        tags=("server",),
    ),
    ApiEndpoint(
        "POST",
        "/control-plane/runs/<run_id>/cancel",
        "public",
        "Cancel a pending/running run job",
        request_schema=object_schema(),
        response_schema=run_response_schema(),
        tags=("server",),
    ),
    ApiEndpoint(
        "POST",
        "/control-plane/architecture/revisions",
        "public",
        "Create an architecture package revision",
        success_statuses=(201,),
        response_schema=object_schema(["revision_id"], {"revision_id": {"type": "string"}}),
        tags=("architecture",),
    ),
    ApiEndpoint(
        "POST",
        "/control-plane/unblock/worker-runs/<worker_run_id>/safe-decide",
        "public",
        "Apply safe worker-run review decision",
        response_schema=object_schema(["worker_run"], {"worker_run": object_schema()}),
        tags=("server",),
    ),
    ApiEndpoint(
        "POST",
        "/control-plane/unblock/worker-teams/<worker_team_id>/apply-review",
        "public",
        "Apply worker-team review decision",
        response_schema=object_schema(["worker_team"], {"worker_team": object_schema()}),
        tags=("server",),
    ),
    ApiEndpoint("GET", "/openapi.json", "public", "OpenAPI document", response_schema=object_schema(), tags=("metadata",)),
    ApiEndpoint(
        "POST",
        "/debug/cli",
        "debug",
        "Debug CLI compatibility adapter",
        request_schema=object_schema(["argv"], {"argv": STRING_LIST}),
        response_schema=debug_cli_response_schema(),
        tags=("debug",),
        local_control=True,
    ),
)


def local_control_route_patterns() -> tuple[tuple[str, str], ...]:
    return tuple((endpoint.method, endpoint.path) for endpoint in ENDPOINTS if endpoint.local_control)


def parity_document() -> dict[str, Any]:
    return {
        "public_cli": [
            {"command": list(command), "route": route}
            for command, route in sorted(PUBLIC_CLI_API_PARITY.items())
        ],
        "public_exceptions": [
            {"command": list(command), "reason": reason}
            for command, reason in sorted(PUBLIC_CLI_API_EXCEPTIONS.items())
        ],
        "debug_cli": DEBUG_CLI_API_PARITY,
    }


def openapi_document() -> dict[str, Any]:
    paths: dict[str, Any] = {}
    for endpoint in ENDPOINTS:
        path = _openapi_path(endpoint.path)
        responses = {
            str(status): {
                "description": "Successful response",
                "content": {"application/json": {"schema": endpoint.response_schema or object_schema()}},
            }
            for status in endpoint.success_statuses
        }
        responses.update({
            "400": _error_response("Invalid request"),
            "404": _error_response("Not found"),
            "409": _error_response("Conflict"),
            "500": _error_response("Internal error"),
        })
        operation: dict[str, Any] = {
            "summary": endpoint.summary,
            "tags": list(endpoint.tags or (endpoint.visibility,)),
            "responses": responses,
        }
        parameters = [parameter.to_openapi() for parameter in path_parameters(endpoint.path)]
        parameters.extend(parameter.to_openapi() for parameter in endpoint.query_parameters)
        if parameters:
            operation["parameters"] = parameters
        if endpoint.cli_command is not None:
            operation["x-cli-command"] = list(endpoint.cli_command)
        if endpoint.request_schema is not None and endpoint.method in {"POST", "PUT", "PATCH"}:
            operation["requestBody"] = {
                "required": bool(endpoint.request_schema.get("required")),
                "content": {"application/json": {"schema": endpoint.request_schema}},
            }
        paths.setdefault(path, {})[endpoint.method.lower()] = operation
    return {
        "openapi": "3.1.0",
        "info": {"title": "ASEC API", "version": "0.1.0"},
        "paths": paths,
    }


def _openapi_path(path: str) -> str:
    return path.replace("<", "{").replace(">", "}")


def _error_response(description: str) -> dict[str, Any]:
    return {
        "description": description,
        "content": {"application/json": {"schema": error_response_schema()}},
    }
