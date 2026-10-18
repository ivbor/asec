from __future__ import annotations

from collections.abc import Mapping

from asec.application import AsecApplication
from asec.application.a2a import A2aTaskService
from asec.interfaces.mcp.types import McpToolSpec
from asec.interfaces.mcp.utils import object_schema, optional_int, optional_str, required_str
from asec.ports.contracts import JsonObject, JsonValue


def a2a_tools(app: AsecApplication) -> dict[str, McpToolSpec]:
    return {
        "asec.a2a.message.send": McpToolSpec(
            name="asec.a2a.message.send",
            description="Submit an A2A message as an asynchronous supervised ASEC task.",
            input_schema=object_schema(
                {
                    "message": "object",
                    "metadata": "object",
                    "contextId": "string",
                    "pushNotification": "object",
                    "pushNotificationConfig": "object",
                },
                required=["message"],
            ),
            handler=lambda args: _a2a_service(app).send_message(args),
        ),
        "asec.a2a.tasks.get": McpToolSpec(
            name="asec.a2a.tasks.get",
            description="Fetch an A2A task by id through the A2A lifecycle service.",
            input_schema=object_schema({"task_id": "string"}, required=["task_id"]),
            handler=lambda args: _a2a_service(app).get_task(required_str(args, "task_id")),
        ),
        "asec.a2a.tasks.list": McpToolSpec(
            name="asec.a2a.tasks.list",
            description="List A2A tasks with optional status and context filters.",
            input_schema=object_schema({"status": "string", "contextId": "string"}, required=[]),
            handler=lambda args: _a2a_service(app).list_tasks(args),
        ),
        "asec.a2a.tasks.events": McpToolSpec(
            name="asec.a2a.tasks.events",
            description="Read the durable A2A task event snapshot.",
            input_schema=object_schema({"task_id": "string"}, required=["task_id"]),
            handler=lambda args: _a2a_service(app).task_events(required_str(args, "task_id")),
        ),
        "asec.a2a.tasks.stream": McpToolSpec(
            name="asec.a2a.tasks.stream",
            description="Render the A2A task event stream as Server-Sent Events text.",
            input_schema=object_schema({"task_id": "string"}, required=["task_id"]),
            handler=lambda args: {"stream": _a2a_service(app).task_event_stream(required_str(args, "task_id"))},
        ),
        "asec.a2a.tasks.claim": McpToolSpec(
            name="asec.a2a.tasks.claim",
            description="Claim an A2A task lease for an async owner.",
            input_schema=object_schema({"task_id": "string", "owner": "string", "lease_seconds": "integer"}, required=["task_id", "owner"]),
            handler=lambda args: _a2a_service(app).claim_task(
                required_str(args, "task_id"),
                owner=required_str(args, "owner"),
                lease_seconds=optional_int(args, "lease_seconds") or 300,
            ),
        ),
        "asec.a2a.tasks.complete": McpToolSpec(
            name="asec.a2a.tasks.complete",
            description="Complete an A2A task. Claimed tasks require the active lease token.",
            input_schema=object_schema({"task_id": "string", "lease_token": "string", "message": "string"}, required=["task_id"]),
            handler=lambda args: _complete_a2a_task(app, args),
        ),
        "asec.a2a.tasks.cancel": McpToolSpec(
            name="asec.a2a.tasks.cancel",
            description="Cancel a non-terminal A2A task through the A2A lifecycle service.",
            input_schema=object_schema({"task_id": "string"}, required=["task_id"]),
            handler=lambda args: _a2a_service(app).cancel_task(required_str(args, "task_id")),
        ),
        "asec.a2a.push_notifications.list": McpToolSpec(
            name="asec.a2a.push_notifications.list",
            description="List A2A push notification outbox records with optional task and status filters.",
            input_schema=object_schema({"taskId": "string", "status": "string"}, required=[]),
            handler=lambda args: _a2a_service(app).list_push_notifications(args),
        ),
    }


def _a2a_service(app: AsecApplication) -> A2aTaskService:
    return A2aTaskService(app)


def _complete_a2a_task(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    service = _a2a_service(app)
    task_id = required_str(args, "task_id")
    message = optional_str(args, "message")
    lease_token = optional_str(args, "lease_token")
    if lease_token is not None:
        return service.complete_claimed_task(task_id, lease_token=lease_token, message_text=message)
    return service.complete_task(task_id, message_text=message)
