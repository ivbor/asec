from __future__ import annotations

import asyncio
import json

from asec.interfaces.api import ApiRequest, handle_api_request_async
from asec.runtime.app import AppContext


def handle_api_request(app: AppContext, request: ApiRequest):
    return asyncio.run(handle_api_request_async(app, request))


def test_api_serves_a2a_agent_card_and_task_flow(conn, config):
    app = AppContext(config)

    card = handle_api_request(app, ApiRequest(method="GET", target="/.well-known/agent.json"))
    versioned_card = handle_api_request(app, ApiRequest(method="GET", target="/a2a/v1/card"))
    sent = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/a2a/v1/message:send",
            body=json.dumps({
                "message": {
                    "messageId": "message-1",
                    "role": "user",
                    "parts": [{"kind": "text", "text": "Inspect the ASEC control plane."}],
                    "kind": "message",
                },
                "metadata": {"source": "api-test"},
                "pushNotification": {"url": "https://client.example/a2a"},
            }).encode(),
        ),
    )
    task_id = sent.body["id"]
    fetched = handle_api_request(app, ApiRequest(method="GET", target=f"/a2a/v1/tasks/{task_id}"))
    listed = handle_api_request(app, ApiRequest(method="GET", target="/a2a/v1/tasks?status=submitted"))
    events = handle_api_request(app, ApiRequest(method="GET", target=f"/a2a/v1/tasks/{task_id}/events"))
    stream = handle_api_request(app, ApiRequest(method="GET", target=f"/a2a/v1/tasks/{task_id}/stream"))
    completed = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target=f"/a2a/v1/tasks/{task_id}/complete",
            body=json.dumps({"message": "Complete through the async A2A hook."}).encode(),
        ),
    )
    push_notifications = handle_api_request(app, ApiRequest(method="GET", target=f"/a2a/v1/push-notifications?taskId={task_id}"))
    rpc = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/a2a/v1/rpc",
            body=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tasks/get", "params": {"id": task_id}}).encode(),
        ),
    )

    assert card.status == 200
    assert card.body["name"] == "ASEC"
    assert card.body["protocolVersion"] == "0.2.2"
    assert card.body["capabilities"]["streaming"] is True
    assert card.body["capabilities"]["pushNotifications"] is True
    assert versioned_card.body == card.body
    assert sent.status == 200
    assert sent.body["kind"] == "task"
    assert sent.body["status"]["state"] == "submitted"
    assert fetched.status == 200
    assert fetched.body["id"] == task_id
    assert listed.status == 200
    assert [task["id"] for task in listed.body["tasks"]] == [task_id]
    assert events.body["events"][0]["status"]["state"] == "submitted"
    assert stream.content_type == "text/event-stream; charset=utf-8"
    assert "event: status-update" in stream.to_json_bytes().decode("utf-8")
    assert completed.body["status"]["state"] == "completed"
    assert completed.body["artifacts"][0]["parts"][0]["data"]["execution_approval"] == "not_granted"
    assert [item["eventType"] for item in push_notifications.body["pushNotifications"]] == [
        "task.status.submitted",
        "task.status.completed",
    ]
    assert rpc.status == 200
    assert rpc.body["result"]["status"]["state"] == "completed"


def test_api_blocks_a2a_completion_json_rpc_extension_when_local_control_is_disabled(config):
    response = handle_api_request(
        AppContext(config, local_control_enabled=False),
        ApiRequest(
            method="POST",
            target="/a2a/v1/rpc",
            body=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "asec/tasks/complete", "params": {"id": "task-1"}}).encode(),
        ),
    )

    assert response.status == 403
    assert response.body == {
        "error": {"code": "forbidden", "message": "local control route is disabled for this API server"}
    }


def test_api_a2a_message_rejects_unsafe_push_notification_url(config):
    response = handle_api_request(
        AppContext(config),
        ApiRequest(
            method="POST",
            target="/a2a/v1/message:send",
            body=json.dumps({
                "message": {
                    "messageId": "message-1",
                    "role": "user",
                    "parts": [{"kind": "text", "text": "Hello"}],
                    "kind": "message",
                },
                "pushNotification": {"url": "http://127.0.0.1/a2a"},
            }).encode(),
        ),
    )

    assert response.status == 400
    assert response.body == {
        "error": {"code": "invalid_a2a_request", "message": "A2A push notification URL must use https"}
    }


def test_api_a2a_push_notification_host_allowlist_from_config(conn, config):
    config.settings["a2a"] = {"push_allowed_hosts": ["client.example"]}
    app = AppContext(config)

    accepted = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/a2a/v1/message:send",
            body=json.dumps({
                "message": {
                    "messageId": "message-1",
                    "role": "user",
                    "parts": [{"kind": "text", "text": "Hello"}],
                    "kind": "message",
                },
                "pushNotification": {"url": "https://client.example/a2a"},
            }).encode(),
        ),
    )
    rejected = handle_api_request(
        app,
        ApiRequest(
            method="POST",
            target="/a2a/v1/message:send",
            body=json.dumps({
                "message": {
                    "messageId": "message-2",
                    "role": "user",
                    "parts": [{"kind": "text", "text": "Hello"}],
                    "kind": "message",
                },
                "pushNotification": {"url": "https://other.example/a2a"},
            }).encode(),
        ),
    )

    assert accepted.status == 200
    assert rejected.status == 400
    assert rejected.body == {
        "error": {
            "code": "invalid_a2a_request",
            "message": "A2A push notification URL host is not in the configured allowlist",
        }
    }
