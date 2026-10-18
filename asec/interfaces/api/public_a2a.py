from __future__ import annotations

import os
from typing import Any

from asec.application import AsecApplication, runtime_ports_from_context
from asec.application.a2a import A2aClientError, A2aTaskNotFound, validate_push_notification_config
from asec.interfaces.a2a import create_a2a_server
from asec.runtime.app import AppContext
from asec.storage.db import connection_scope

from .types import ApiResponse

A2A_LOCAL_CONTROL_METHODS = {
    "asec/tasks/claim",
    "asec/tasks/complete",
    "asec/pushNotifications/prepareDelivery",
    "asec/pushNotifications/recordDeliveryAttempt",
}


def agent_card(app: AppContext) -> ApiResponse:
    with connection_scope(app.config) as conn:
        server = create_a2a_server(
            AsecApplication(runtime_ports_from_context(app, conn, actor="a2a")),
            allowed_push_hosts=_allowed_push_hosts(app),
        )
        return ApiResponse(200, server.agent_card())


async def rpc(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    method = body.get("method")
    if method in A2A_LOCAL_CONTROL_METHODS and not app.local_control_enabled:
        return ApiResponse(403, {"error": {"code": "forbidden", "message": "local control route is disabled for this API server"}})
    with connection_scope(app.config) as conn:
        server = create_a2a_server(
            AsecApplication(runtime_ports_from_context(app, conn, actor="a2a")),
            allowed_push_hosts=_allowed_push_hosts(app),
        )
        response = await server.handle_json_rpc(body)
    return ApiResponse(200 if "error" not in response else 400, response)


def send_message(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    try:
        validate_push_notification_config(body, allowed_hosts=_allowed_push_hosts(app))
    except ValueError as exc:
        return ApiResponse(400, {"error": {"code": "invalid_a2a_request", "message": str(exc)}})
    with connection_scope(app.config) as conn:
        server = create_a2a_server(
            AsecApplication(runtime_ports_from_context(app, conn, actor="a2a")),
            allowed_push_hosts=_allowed_push_hosts(app),
        )
        try:
            task = server.send_message(body)
        except ValueError as exc:
            return ApiResponse(400, {"error": {"code": "invalid_a2a_request", "message": str(exc)}})
    return ApiResponse(200, task)


def get_task(app: AppContext, task_id: str) -> ApiResponse:
    with connection_scope(app.config) as conn:
        server = create_a2a_server(
            AsecApplication(runtime_ports_from_context(app, conn, actor="a2a")),
            allowed_push_hosts=_allowed_push_hosts(app),
        )
        try:
            task = server.get_task(task_id)
        except A2aTaskNotFound as exc:
            return ApiResponse(404, {"error": {"code": "a2a_task_not_found", "message": str(exc)}})
        except A2aClientError as exc:
            return ApiResponse(400, {"error": {"code": "invalid_a2a_request", "message": str(exc)}})
    return ApiResponse(200, task)


def task_events(app: AppContext, task_id: str) -> ApiResponse:
    with connection_scope(app.config) as conn:
        server = create_a2a_server(
            AsecApplication(runtime_ports_from_context(app, conn, actor="a2a")),
            allowed_push_hosts=_allowed_push_hosts(app),
        )
        try:
            events = server.task_events(task_id)
        except A2aTaskNotFound as exc:
            return ApiResponse(404, {"error": {"code": "a2a_task_not_found", "message": str(exc)}})
        except A2aClientError as exc:
            return ApiResponse(400, {"error": {"code": "invalid_a2a_request", "message": str(exc)}})
    return ApiResponse(200, events)


def task_event_stream(app: AppContext, task_id: str) -> ApiResponse:
    with connection_scope(app.config) as conn:
        server = create_a2a_server(
            AsecApplication(runtime_ports_from_context(app, conn, actor="a2a")),
            allowed_push_hosts=_allowed_push_hosts(app),
        )
        try:
            stream = server.task_event_stream(task_id)
        except ValueError as exc:
            return ApiResponse(404, {"error": {"code": "a2a_task_not_found", "message": str(exc)}})
    return ApiResponse(200, {}, content_type="text/event-stream; charset=utf-8", raw_body=stream.encode("utf-8"))


def complete_task(app: AppContext, task_id: str, body: dict[str, Any]) -> ApiResponse:
    message = body.get("message")
    lease_token = body.get("leaseToken") or body.get("lease_token")
    with connection_scope(app.config) as conn:
        server = create_a2a_server(
            AsecApplication(runtime_ports_from_context(app, conn, actor="a2a")),
            allowed_push_hosts=_allowed_push_hosts(app),
        )
        try:
            task = server.complete_task(
                task_id,
                lease_token=lease_token if isinstance(lease_token, str) else None,
                message_text=message if isinstance(message, str) else None,
            )
        except ValueError as exc:
            return ApiResponse(404, {"error": {"code": "a2a_task_not_found", "message": str(exc)}})
    return ApiResponse(200, task)


def list_tasks(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    params = {
        "status": _query_one(query, "status"),
        "contextId": _query_one(query, "contextId"),
    }
    with connection_scope(app.config) as conn:
        server = create_a2a_server(
            AsecApplication(runtime_ports_from_context(app, conn, actor="a2a")),
            allowed_push_hosts=_allowed_push_hosts(app),
        )
        tasks = server.list_tasks({key: value for key, value in params.items() if value is not None})
    return ApiResponse(200, tasks)


def list_push_notifications(app: AppContext, query: dict[str, list[str]]) -> ApiResponse:
    params = {
        "taskId": _query_one(query, "taskId") or _query_one(query, "task_id"),
        "status": _query_one(query, "status"),
    }
    with connection_scope(app.config) as conn:
        server = create_a2a_server(
            AsecApplication(runtime_ports_from_context(app, conn, actor="a2a")),
            allowed_push_hosts=_allowed_push_hosts(app),
        )
        push_notifications = server.list_push_notifications({key: value for key, value in params.items() if value is not None})
    return ApiResponse(200, push_notifications)


def _query_one(query: dict[str, list[str]], name: str) -> str | None:
    values = query.get(name) or []
    return values[0] if values else None


def _allowed_push_hosts(app: AppContext) -> tuple[str, ...]:
    env_hosts = _split_hosts(os.environ.get("ASEC_A2A_PUSH_ALLOWED_HOSTS", ""))
    if env_hosts:
        return env_hosts
    configured = app.config.section("a2a").get("push_allowed_hosts")
    if isinstance(configured, str):
        return _split_hosts(configured)
    if isinstance(configured, list):
        return tuple(item.strip().lower() for item in configured if isinstance(item, str) and item.strip())
    return ()


def _split_hosts(value: str) -> tuple[str, ...]:
    return tuple(item.strip().lower() for item in value.split(",") if item.strip())
