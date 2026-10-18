from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
import asyncio
import hashlib
import hmac
import json
from pathlib import Path

import pytest

from asec.application import AsecApplication, AsecPorts
from asec.application.a2a import A2aTaskService
from asec.application.a2a_delivery import A2aPushDeliveryWorker, A2aPushTransport
from asec.interfaces.a2a import AsecA2aServer, create_a2a_server
from asec.ports import ToolExecutionResult, WorkspaceHandle


def handle_json_rpc(server: AsecA2aServer, *args, **kwargs):
    return asyncio.run(server.handle_json_rpc(*args, **kwargs))


@dataclass
class FakeTransaction:
    def commit(self):
        return None

    def rollback(self):
        return None


@dataclass
class FakeState:
    rows: dict[tuple[str, str], dict[str, object]] = field(default_factory=dict)

    @contextmanager
    def transaction(self):
        yield FakeTransaction()

    def fetch_one(self, collection, key):
        return self.rows.get((collection, key))

    def fetch_many(self, collection, *, filters=None):
        filters = filters or {}
        rows = [value for (row_collection, _), value in self.rows.items() if row_collection == collection]
        return [row for row in rows if all(row.get(name) == value for name, value in filters.items())]

    def put(self, collection, key, value):
        self.rows[(collection, key)] = dict(value)


class FakeArtifacts:
    def read(self, artifact_id):
        return b""

    def write(self, *, kind, content, metadata=None):
        return "artifact-1"


class FakeModels:
    async def complete(self, *, role, prompt, system_prompt=None, metadata=None):
        return {"content": prompt}


class FakeTools:
    def execute(self, request):
        return ToolExecutionResult(exit_code=0)


class FakeWorkspaces:
    def open(self, project_id, *, task_id=None, writable=False):
        return WorkspaceHandle(root=Path("/repo"))


class FakeContext:
    def assemble(self, *, project_id, task_id, paths=()):
        return {}

    def query(self, *, bundle_id, kind, query=None, limit=50):
        return {}


class FakeLocks:
    def try_acquire(self, name, *, owner, ttl_seconds=None):
        return None

    def release(self, handle):
        return None


@dataclass
class FakeEvents:
    events: list[dict[str, object]] = field(default_factory=list)

    def emit(self, *, event_type, target_type, target_id, metadata=None):
        self.events.append({"event_type": event_type, "target_type": target_type, "target_id": target_id, "metadata": dict(metadata or {})})


class FakeClock:
    def now(self):
        return datetime(2026, 9, 19, tzinfo=timezone.utc)


@dataclass
class FakePushTransport(A2aPushTransport):
    status_code: int = 202
    response_body: str = "accepted"
    requests: list[dict[str, object]] = field(default_factory=list)

    def deliver(self, prepared):
        self.requests.append(dict(prepared))
        return self.status_code, self.response_body


@dataclass
class FakeIds:
    values: list[str] = field(default_factory=lambda: [
        "a2a-task-1",
        "a2a-context-1",
        "a2a-push-1",
        "a2a-push-2",
        "a2a-lease-1",
        "a2a-task-2",
        "a2a-context-2",
        "a2a-push-3",
    ])

    def new_id(self, prefix=None):
        if prefix is not None:
            for index, value in enumerate(self.values):
                if value.startswith(prefix):
                    return self.values.pop(index)
        return self.values.pop(0)


def make_server(*, allowed_push_hosts=()):
    state = FakeState()
    events = FakeEvents()
    app = AsecApplication(
        AsecPorts(
            state=state,
            artifacts=FakeArtifacts(),
            models=FakeModels(),
            tools=FakeTools(),
            workspaces=FakeWorkspaces(),
            context=FakeContext(),
            locks=FakeLocks(),
            events=events,
            clock=FakeClock(),
            ids=FakeIds(),
        )
    )
    return create_a2a_server(app, allowed_push_hosts=allowed_push_hosts), state, events


def test_a2a_agent_card_and_message_task_lifecycle():
    server, state, events = make_server()

    assert isinstance(server, AsecA2aServer)
    card = server.agent_card()
    task = server.send_message(
        {
            "message": {
                "messageId": "message-1",
                "role": "user",
                "parts": [{"kind": "text", "text": "Hello ASEC"}],
                "kind": "message",
            },
            "pushNotification": {"url": "https://client.example/a2a"},
        }
    )
    fetched = server.get_task(task["id"])
    listed = server.list_tasks({"status": "submitted"})
    events_snapshot = server.task_events(task["id"])
    stream = server.task_event_stream(task["id"])
    completed = server.complete_task(task["id"])
    push_notifications = server.list_push_notifications({"taskId": task["id"]})

    assert card["name"] == "ASEC"
    assert card["capabilities"]["streaming"] is True
    assert card["capabilities"]["pushNotifications"] is True
    assert task["status"]["state"] == "submitted"
    assert fetched["id"] == "a2a-task-1"
    assert listed["tasks"] == [fetched]
    assert events_snapshot["events"][0]["status"]["state"] == "submitted"
    assert "event: status-update" in stream
    assert completed["status"]["state"] == "completed"
    assert completed["artifacts"][0]["parts"][0]["data"]["execution_approval"] == "not_granted"
    assert state.fetch_one("a2a_tasks", "a2a-task-1")["status"] == "completed"
    assert [event["event_type"] for event in events.events] == ["a2a.message.submitted", "a2a.task.completed"]
    assert [item["eventType"] for item in push_notifications["pushNotifications"]] == [
        "task.status.submitted",
        "task.status.completed",
    ]


def test_a2a_task_service_owns_lifecycle_without_transport():
    server, state, _ = make_server()
    service = A2aTaskService(server.app)

    task = service.send_message(
        {
            "message": {
                "messageId": "message-1",
                "role": "user",
                "parts": [{"kind": "text", "text": "From service"}],
                "kind": "message",
            }
        }
    )
    completed = service.complete_task(task["id"])

    assert task["status"]["state"] == "submitted"
    assert completed["status"]["state"] == "completed"
    assert state.fetch_one("a2a_tasks", task["id"])["status"] == "completed"


def test_a2a_claimed_task_requires_lease_token_for_completion():
    server, state, events = make_server()
    task = server.send_message(
        {
            "message": {
                "messageId": "message-1",
                "role": "user",
                "parts": [{"kind": "text", "text": "Claim me"}],
                "kind": "message",
            }
        }
    )
    claimed = server.claim_task(task["id"], owner="worker-1", lease_seconds=60)

    with pytest.raises(ValueError, match="active lease token"):
        server.complete_task(task["id"])
    with pytest.raises(ValueError, match="active lease token"):
        server.complete_task(task["id"], lease_token="wrong")
    completed = server.complete_task(task["id"], lease_token=claimed["lease"]["token"])

    metadata = json.loads(state.fetch_one("a2a_tasks", task["id"])["metadata"])
    assert claimed["lease"]["owner"] == "worker-1"
    assert metadata["lease"]["token"] == "a2a-lease-1"
    assert completed["status"]["state"] == "completed"
    assert [event["event_type"] for event in events.events] == [
        "a2a.message.submitted",
        "a2a.task.lease_acquired",
        "a2a.task.completed",
    ]


def test_a2a_cancel_emits_lifecycle_event():
    server, state, events = make_server()
    service = A2aTaskService(server.app)
    task = service.send_message(
        {
            "message": {
                "messageId": "message-1",
                "role": "user",
                "parts": [{"kind": "text", "text": "Cancel me"}],
                "kind": "message",
            }
        }
    )

    canceled = service.cancel_task(task["id"])

    assert canceled["status"]["state"] == "canceled"
    assert state.fetch_one("a2a_tasks", task["id"])["status"] == "canceled"
    assert [event["event_type"] for event in events.events] == ["a2a.message.submitted", "a2a.task.canceled"]


def test_a2a_json_rpc_dispatches_task_methods():
    server, _, _ = make_server()
    sent = handle_json_rpc(server, 
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "message/send",
            "params": {
                "message": {
                    "messageId": "message-1",
                    "role": "user",
                    "parts": [{"kind": "text", "text": "Hello"}],
                    "kind": "message",
                }
            },
        }
    )
    task_id = sent["result"]["id"]
    fetched = handle_json_rpc(server, {"jsonrpc": "2.0", "id": 2, "method": "tasks/get", "params": {"id": task_id}})
    listed = handle_json_rpc(server, {"jsonrpc": "2.0", "id": 3, "method": "tasks/list", "params": {"status": "submitted"}})
    completed = handle_json_rpc(server, {"jsonrpc": "2.0", "id": 4, "method": "asec/tasks/complete", "params": {"id": task_id}})
    unknown = handle_json_rpc(server, {"jsonrpc": "2.0", "id": 4, "method": "missing"})
    missing_id = handle_json_rpc(server, {"jsonrpc": "2.0", "id": 5, "method": "tasks/get", "params": {}})
    missing_task = handle_json_rpc(server, {"jsonrpc": "2.0", "id": 6, "method": "tasks/get", "params": {"id": "missing"}})

    assert fetched["result"]["id"] == task_id
    assert listed["result"]["tasks"][0]["id"] == task_id
    assert completed["result"]["status"]["state"] == "completed"
    assert unknown["error"]["code"] == -32601
    assert missing_id["error"] == {"code": -32602, "message": "id is required"}
    assert missing_task["error"] == {"code": -32004, "message": "A2A task not found: missing"}
    assert json.loads(server.app.fetch_state("a2a_tasks", task_id)["response"])["kind"] == "task"


def test_a2a_json_rpc_claim_and_complete_with_lease_token():
    server, _, _ = make_server()
    sent = handle_json_rpc(server, 
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "message/send",
            "params": {
                "message": {
                    "messageId": "message-1",
                    "role": "user",
                    "parts": [{"kind": "text", "text": "Hello"}],
                    "kind": "message",
                }
            },
        }
    )
    task_id = sent["result"]["id"]
    claimed = handle_json_rpc(server, {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "asec/tasks/claim",
        "params": {"id": task_id, "owner": "worker-1", "leaseSeconds": 60},
    })
    rejected = handle_json_rpc(server, {
        "jsonrpc": "2.0",
        "id": 3,
        "method": "asec/tasks/complete",
        "params": {"id": task_id},
    })
    completed = handle_json_rpc(server, {
        "jsonrpc": "2.0",
        "id": 4,
        "method": "asec/tasks/complete",
        "params": {"id": task_id, "leaseToken": claimed["result"]["lease"]["token"]},
    })

    assert claimed["result"]["lease"]["token"] == "a2a-lease-1"
    assert rejected["error"] == {"code": -32602, "message": "A2A task completion requires the active lease token"}
    assert completed["result"]["status"]["state"] == "completed"


def test_a2a_json_rpc_masks_unexpected_errors(monkeypatch):
    server, state, _ = make_server()

    def fail(*args, **kwargs):
        raise RuntimeError("database password leaked")

    monkeypatch.setattr(state, "fetch_many", fail)

    result = handle_json_rpc(server, {"jsonrpc": "2.0", "id": 1, "method": "tasks/list", "params": {}})

    assert result["error"] == {"code": -32000, "message": "internal A2A server error"}


@pytest.mark.parametrize(
    "url",
    [
        "http://client.example/a2a",
        "https://localhost/a2a",
        "https://127.0.0.1/a2a",
        "https://169.254.169.254/latest/meta-data",
        "https://user:secret@client.example/a2a",
        "https:///missing-host",
        "https://metadata.google.internal/computeMetadata/v1",
    ],
)
def test_a2a_rejects_unsafe_push_notification_urls(url):
    server, _, _ = make_server()

    with pytest.raises(ValueError, match="A2A push notification URL"):
        server.send_message(
            {
                "message": {
                    "messageId": "message-1",
                    "role": "user",
                    "parts": [{"kind": "text", "text": "Hello"}],
                    "kind": "message",
                },
                "pushNotification": {"url": url},
            }
        )


def test_a2a_push_notification_host_allowlist_is_enforced():
    server, _, _ = make_server(allowed_push_hosts=("client.example",))

    accepted = server.send_message(
        {
            "message": {
                "messageId": "message-1",
                "role": "user",
                "parts": [{"kind": "text", "text": "Hello"}],
                "kind": "message",
            },
            "pushNotification": {"url": "https://client.example/a2a"},
        }
    )

    assert accepted["status"]["state"] == "submitted"
    with pytest.raises(ValueError, match="configured allowlist"):
        server.send_message(
            {
                "message": {
                    "messageId": "message-2",
                    "role": "user",
                    "parts": [{"kind": "text", "text": "Hello"}],
                    "kind": "message",
                },
                "pushNotification": {"url": "https://other.example/a2a"},
            }
        )


def test_a2a_push_delivery_preparation_rechecks_policy_and_signs_payload():
    server, _, _ = make_server(allowed_push_hosts=("client.example",))
    task = server.send_message(
        {
            "message": {
                "messageId": "message-1",
                "role": "user",
                "parts": [{"kind": "text", "text": "Hello"}],
                "kind": "message",
            },
            "pushNotification": {"url": "https://client.example/a2a"},
        }
    )
    push_id = server.list_push_notifications({"taskId": task["id"]})["pushNotifications"][0]["id"]

    delivery = server.prepare_push_delivery(push_id, shared_secret="shared-secret")

    expected_signature = hmac.new(
        b"shared-secret",
        delivery["body"].encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    assert delivery["method"] == "POST"
    assert delivery["url"] == "https://client.example/a2a"
    assert delivery["headers"]["X-ASEC-A2A-Push-ID"] == push_id
    assert delivery["headers"]["X-ASEC-A2A-Signature"] == f"sha256={expected_signature}"


def test_a2a_push_delivery_attempts_are_bounded_and_snippets_are_retained():
    server, state, events = make_server(allowed_push_hosts=("client.example",))
    task = server.send_message(
        {
            "message": {
                "messageId": "message-1",
                "role": "user",
                "parts": [{"kind": "text", "text": "Hello"}],
                "kind": "message",
            },
            "pushNotification": {"url": "https://client.example/a2a"},
        }
    )
    push_id = server.list_push_notifications({"taskId": task["id"]})["pushNotifications"][0]["id"]

    first = server.record_push_delivery_attempt(push_id, delivered=False, status_code=503, response_body="x" * 3000, error="unavailable")
    for _ in range(4):
        final = server.record_push_delivery_attempt(push_id, delivered=False, status_code=503, error="still unavailable")

    assert first["status"] == "pending"
    assert first["attemptCount"] == 1
    assert len(first["attempts"][0]["responseSnippet"].encode("utf-8")) == 2048
    assert final["status"] == "failed"
    assert final["attemptCount"] == 5
    assert state.fetch_one("a2a_push_notifications", push_id)["attempt_count"] == 5
    assert [event["event_type"] for event in events.events].count("a2a.push.delivery_attempted") == 5
    with pytest.raises(ValueError, match="exhausted delivery attempts"):
        server.prepare_push_delivery(push_id)


def test_a2a_push_delivery_attempt_success_marks_delivered():
    server, _, _ = make_server(allowed_push_hosts=("client.example",))
    task = server.send_message(
        {
            "message": {
                "messageId": "message-1",
                "role": "user",
                "parts": [{"kind": "text", "text": "Hello"}],
                "kind": "message",
            },
            "pushNotification": {"url": "https://client.example/a2a"},
        }
    )
    push_id = server.list_push_notifications({"taskId": task["id"]})["pushNotifications"][0]["id"]

    delivered = server.record_push_delivery_attempt(push_id, delivered=True, status_code=202, response_body="accepted")

    assert delivered["status"] == "delivered"
    assert delivered["attemptCount"] == 1
    assert delivered["deliveredAt"] is not None
    assert delivered["attempts"][0]["responseSnippet"] == "accepted"


def test_a2a_push_delivery_worker_delivers_pending_notifications_without_real_network():
    server, state, events = make_server(allowed_push_hosts=("client.example",))
    service = A2aTaskService(server.app, allowed_push_hosts=("client.example",))
    transport = FakePushTransport(status_code=202, response_body="accepted")
    task = server.send_message(
        {
            "message": {
                "messageId": "message-1",
                "role": "user",
                "parts": [{"kind": "text", "text": "Hello"}],
                "kind": "message",
            },
            "pushNotification": {"url": "https://client.example/a2a"},
        }
    )
    push_id = server.list_push_notifications({"taskId": task["id"]})["pushNotifications"][0]["id"]

    result = A2aPushDeliveryWorker(service, transport, shared_secret="shared-secret").deliver_pending()

    assert [item.push_id for item in result.delivered] == [push_id]
    assert result.failed == []
    assert transport.requests[0]["url"] == "https://client.example/a2a"
    assert "X-ASEC-A2A-Signature" in transport.requests[0]["headers"]
    assert state.fetch_one("a2a_push_notifications", push_id)["status"] == "delivered"
    assert [event["event_type"] for event in events.events].count("a2a.push.delivery_attempted") == 1


def test_a2a_push_delivery_worker_records_http_failure_for_retry():
    server, state, _ = make_server(allowed_push_hosts=("client.example",))
    service = A2aTaskService(server.app, allowed_push_hosts=("client.example",))
    transport = FakePushTransport(status_code=503, response_body="unavailable")
    task = server.send_message(
        {
            "message": {
                "messageId": "message-1",
                "role": "user",
                "parts": [{"kind": "text", "text": "Hello"}],
                "kind": "message",
            },
            "pushNotification": {"url": "https://client.example/a2a"},
        }
    )
    push_id = server.list_push_notifications({"taskId": task["id"]})["pushNotifications"][0]["id"]

    result = A2aPushDeliveryWorker(service, transport).deliver_pending()

    record = state.fetch_one("a2a_push_notifications", push_id)
    assert result.delivered == []
    assert [item.push_id for item in result.failed] == [push_id]
    assert record["status"] == "pending"
    assert record["attempt_count"] == 1
    assert record["last_error"] == "HTTP 503"


def test_a2a_push_delivery_worker_rechecks_egress_policy_before_transport():
    server, state, _ = make_server(allowed_push_hosts=("client.example",))
    service = A2aTaskService(server.app, allowed_push_hosts=("client.example",))
    transport = FakePushTransport()
    state.put(
        "a2a_push_notifications",
        "a2a-push-forged",
        {
            "id": "a2a-push-forged",
            "task_id": "a2a-task-1",
            "target_url": "https://other.example/a2a",
            "event_type": "task.status.submitted",
            "payload": "{}",
            "status": "pending",
            "attempt_count": 0,
            "attempts": "[]",
            "last_error": None,
            "next_attempt_at": None,
            "created_at": "2026-09-19T00:00:00+00:00",
            "delivered_at": None,
        },
    )

    result = A2aPushDeliveryWorker(service, transport).deliver_pending()

    record = state.fetch_one("a2a_push_notifications", "a2a-push-forged")
    assert transport.requests == []
    assert result.failed[0].error == "A2A push notification URL host is not in the configured allowlist"
    assert record["attempt_count"] == 1
    assert record["last_error"] == "A2A push notification URL host is not in the configured allowlist"


def test_a2a_push_delivery_preparation_rejects_disallowed_host_at_delivery_time():
    server, state, _ = make_server(allowed_push_hosts=("client.example",))
    state.put(
        "a2a_push_notifications",
        "a2a-push-forged",
        {
            "id": "a2a-push-forged",
            "task_id": "a2a-task-1",
            "target_url": "https://other.example/a2a",
            "event_type": "task.status.submitted",
            "payload": "{}",
            "status": "pending",
            "created_at": "2026-09-19T00:00:00+00:00",
            "delivered_at": None,
        },
    )

    with pytest.raises(ValueError, match="configured allowlist"):
        server.prepare_push_delivery("a2a-push-forged")
