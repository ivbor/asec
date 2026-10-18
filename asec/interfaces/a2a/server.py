from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from asec.application.a2a import A2aClientError, A2aInvalidRequest, A2aTaskNotFound, A2aTaskService, validate_push_notification_config
from asec.application import AsecApplication
from asec.interfaces.json_rpc import JsonRpcClientError, JsonRpcInvalidParams, JsonRpcMethodNotFound, JsonRpcNotFound, json_rpc_error
from asec.ports.contracts import JsonObject, JsonValue

A2A_PROTOCOL_VERSION = "0.2.2"


@dataclass(frozen=True)
class AsecA2aServer:
    """A2A-shaped facade over the importable ASEC application boundary."""

    app: AsecApplication
    public_url: str = "/a2a/v1"
    allowed_push_hosts: tuple[str, ...] = ()

    @property
    def tasks(self) -> A2aTaskService:
        return A2aTaskService(self.app, allowed_push_hosts=self.allowed_push_hosts)

    def agent_card(self) -> JsonObject:
        return {
            "name": "ASEC",
            "description": "Local supervised agentic software engineering control plane.",
            "url": self.public_url,
            "version": "0.1.0",
            "protocolVersion": A2A_PROTOCOL_VERSION,
            "preferredTransport": "JSONRPC",
            "capabilities": {"streaming": True, "pushNotifications": True},
            "defaultInputModes": ["text/plain", "application/json"],
            "defaultOutputModes": ["text/plain", "application/json"],
            "skills": [
                {
                    "id": "asec-control-plane",
                    "name": "ASEC Control Plane",
                    "description": "Inspect ASEC state, create supervised tool-gap proposals, and exchange portable project state.",
                    "tags": ["software-engineering", "tool-gap", "portable-bundles"],
                    "inputModes": ["text/plain", "application/json"],
                    "outputModes": ["text/plain", "application/json"],
                }
            ],
        }

    async def handle_json_rpc(self, request: Mapping[str, Any]) -> JsonObject:
        request_id = request.get("id")
        method = request.get("method")
        params = request.get("params") if isinstance(request.get("params"), Mapping) else {}
        try:
            if method == "message/send":
                result = self.send_message(_mapping(params))
            elif method == "tasks/get":
                result = self.get_task(_required_param(_mapping(params), "id"))
            elif method == "tasks/list":
                result = self.list_tasks(_mapping(params))
            elif method == "tasks/cancel":
                result = self.cancel_task(_required_param(_mapping(params), "id"))
            elif method == "tasks/pushNotificationConfig/list":
                result = self.list_push_notifications(_mapping(params))
            elif method == "asec/tasks/claim":
                result = self.claim_task(
                    _required_param(_mapping(params), "id"),
                    owner=_required_param(_mapping(params), "owner"),
                    lease_seconds=_optional_int(_mapping(params), "leaseSeconds") or 300,
                )
            elif method == "asec/tasks/complete":
                result = self.complete_task(
                    _required_param(_mapping(params), "id"),
                    lease_token=_optional_str(_mapping(params), "leaseToken"),
                    message_text=_optional_str(_mapping(params), "message"),
                )
            elif method == "asec/pushNotifications/prepareDelivery":
                result = self.prepare_push_delivery(
                    _required_param(_mapping(params), "id"),
                    shared_secret=_optional_str(_mapping(params), "sharedSecret"),
                )
            elif method == "asec/pushNotifications/recordDeliveryAttempt":
                result = self.record_push_delivery_attempt(
                    _required_param(_mapping(params), "id"),
                    delivered=_required_bool(_mapping(params), "delivered"),
                    status_code=_optional_int(_mapping(params), "statusCode"),
                    response_body=_optional_str(_mapping(params), "responseBody"),
                    error=_optional_str(_mapping(params), "error"),
                )
            else:
                raise JsonRpcMethodNotFound(f"method not found: {method}")
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except JsonRpcClientError as exc:
            return json_rpc_error(request_id, exc)
        except A2aClientError as exc:
            return json_rpc_error(request_id, _json_rpc_client_error(exc))
        except Exception:
            return _json_rpc_error(request_id, -32000, "internal A2A server error")

    def send_message(self, params: Mapping[str, JsonValue]) -> JsonObject:
        return self.tasks.send_message(params)

    def get_task(self, task_id: str) -> JsonObject:
        return self.tasks.get_task(task_id)

    def list_tasks(self, params: Mapping[str, JsonValue] | None = None) -> JsonObject:
        return self.tasks.list_tasks(params)

    def task_events(self, task_id: str) -> JsonObject:
        return self.tasks.task_events(task_id)

    def task_event_stream(self, task_id: str) -> str:
        return self.tasks.task_event_stream(task_id)

    def cancel_task(self, task_id: str) -> JsonObject:
        return self.tasks.cancel_task(task_id)

    def complete_task(self, task_id: str, *, lease_token: str | None = None, message_text: str | None = None) -> JsonObject:
        if lease_token is not None:
            return self.tasks.complete_claimed_task(task_id, lease_token=lease_token, message_text=message_text)
        return self.tasks.complete_task(task_id, message_text=message_text)

    def claim_task(self, task_id: str, *, owner: str, lease_seconds: int = 300) -> JsonObject:
        return self.tasks.claim_task(task_id, owner=owner, lease_seconds=lease_seconds)

    def list_push_notifications(self, params: Mapping[str, JsonValue] | None = None) -> JsonObject:
        return self.tasks.list_push_notifications(params)

    def prepare_push_delivery(self, push_id: str, *, shared_secret: str | None = None) -> JsonObject:
        return self.tasks.prepare_push_delivery(push_id, shared_secret=shared_secret)

    def record_push_delivery_attempt(
        self,
        push_id: str,
        *,
        delivered: bool,
        status_code: int | None = None,
        response_body: str | None = None,
        error: str | None = None,
    ) -> JsonObject:
        return self.tasks.record_push_delivery_attempt(
            push_id,
            delivered=delivered,
            status_code=status_code,
            response_body=response_body,
            error=error,
        )


def create_a2a_server(
    app: AsecApplication,
    *,
    public_url: str = "/a2a/v1",
    allowed_push_hosts: tuple[str, ...] = (),
) -> AsecA2aServer:
    return AsecA2aServer(app, public_url=public_url, allowed_push_hosts=allowed_push_hosts)


def _mapping(value: object) -> JsonObject:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise JsonRpcInvalidParams("expected object")
    return dict(value)


def _required_param(params: Mapping[str, JsonValue], name: str) -> str:
    value = params.get(name)
    if not isinstance(value, str) or not value.strip():
        raise JsonRpcInvalidParams(f"{name} is required")
    return value


def _optional_str(params: Mapping[str, JsonValue], name: str) -> str | None:
    value = params.get(name)
    return value if isinstance(value, str) and value.strip() else None


def _optional_int(params: Mapping[str, JsonValue], name: str) -> int | None:
    value = params.get(name)
    if value is None:
        return None
    if not isinstance(value, int):
        raise JsonRpcInvalidParams(f"{name} must be an integer")
    return value


def _required_bool(params: Mapping[str, JsonValue], name: str) -> bool:
    value = params.get(name)
    if not isinstance(value, bool):
        raise JsonRpcInvalidParams(f"{name} must be a boolean")
    return value


def _json_rpc_error(request_id: object, code: int, message: str) -> JsonObject:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _json_rpc_client_error(exc: A2aClientError) -> JsonRpcClientError:
    if isinstance(exc, A2aTaskNotFound):
        return JsonRpcNotFound(str(exc))
    if isinstance(exc, A2aInvalidRequest):
        return JsonRpcInvalidParams(str(exc))
    return JsonRpcInvalidParams(str(exc))
