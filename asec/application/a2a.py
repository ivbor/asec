from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
import hashlib
import hmac
import ipaddress
import json
from urllib.parse import urlparse

from asec.application.services import AsecApplication
from asec.ports.contracts import JsonObject, JsonValue

A2A_TASK_COLLECTION = "a2a_tasks"
A2A_PUSH_COLLECTION = "a2a_push_notifications"
TERMINAL_STATES = {"completed", "failed", "canceled", "rejected"}
MAX_PUSH_DELIVERY_ATTEMPTS = 5
MAX_PUSH_PAYLOAD_BYTES = 64 * 1024
MAX_PUSH_RESPONSE_SNIPPET_BYTES = 2048


class A2aClientError(ValueError):
    """Client-correctable A2A request error."""


class A2aInvalidRequest(A2aClientError):
    pass


class A2aTaskNotFound(A2aClientError):
    pass


@dataclass(frozen=True)
class A2aTaskService:
    """Application-level A2A task lifecycle service."""

    app: AsecApplication
    allowed_push_hosts: tuple[str, ...] = ()

    def send_message(self, params: Mapping[str, JsonValue]) -> JsonObject:
        message = _mapping(params.get("message"))
        text = _message_text(message)
        push_notification = push_notification_config(params, allowed_hosts=self.allowed_push_hosts)
        task_id = self.app.new_id("a2a-task")
        context_id = _optional_str(params, "contextId") or self.app.new_id("a2a-context")
        now = _now_iso(self.app)
        task = {
            "id": task_id,
            "contextId": context_id,
            "status": {"state": "submitted", "timestamp": now},
            "history": [message],
            "artifacts": [],
            "metadata": {
                "asec_surface": "a2a",
                "async": True,
                "request_metadata": params.get("metadata") if isinstance(params.get("metadata"), Mapping) else {},
            },
            "kind": "task",
        }
        event = task_status_event(task_id=task_id, context_id=context_id, status=task["status"], final=False, timestamp=now)
        self.app.put_state(
            A2A_TASK_COLLECTION,
            task_id,
            {
                "id": task_id,
                "context_id": context_id,
                "status": "submitted",
                "request": json.dumps({"message": message, "metadata": task["metadata"]["request_metadata"]}, sort_keys=True),
                "response": json.dumps(task, sort_keys=True),
                "events": json.dumps([event], sort_keys=True),
                "push_notification": json.dumps(push_notification, sort_keys=True),
                "metadata": json.dumps(task["metadata"], sort_keys=True),
                "created_at": now,
                "updated_at": now,
            },
        )
        self._enqueue_push_notification(task_id, "task.status.submitted", event, push_notification, now)
        self.app.emit_event(
            event_type="a2a.message.submitted",
            target_type="a2a_task",
            target_id=task_id,
            metadata={"context_id": context_id, "text_length": len(text)},
        )
        return task

    def get_task(self, task_id: str) -> JsonObject:
        record = self.app.fetch_state(A2A_TASK_COLLECTION, task_id)
        if record is None:
            raise A2aTaskNotFound(f"A2A task not found: {task_id}")
        return task_from_record(record)

    def list_tasks(self, params: Mapping[str, JsonValue] | None = None) -> JsonObject:
        filters: dict[str, JsonValue] = {}
        status = _optional_str(params or {}, "status")
        context_id = _optional_str(params or {}, "contextId")
        if status is not None:
            filters["status"] = status
        if context_id is not None:
            filters["context_id"] = context_id
        records = self.app.ports.state.fetch_many(A2A_TASK_COLLECTION, filters=filters)
        return {"tasks": [task_from_record(record) for record in records]}

    def task_events(self, task_id: str) -> JsonObject:
        record = self.app.fetch_state(A2A_TASK_COLLECTION, task_id)
        if record is None:
            raise A2aTaskNotFound(f"A2A task not found: {task_id}")
        return {"taskId": task_id, "events": events_from_record(record)}

    def task_event_stream(self, task_id: str) -> str:
        events = self.task_events(task_id)["events"]
        lines: list[str] = []
        for event in events if isinstance(events, list) else []:
            if not isinstance(event, Mapping):
                continue
            event_type = str(event.get("kind") or "message")
            lines.append(f"event: {event_type}")
            lines.append(f"data: {json.dumps(event, sort_keys=True)}")
            lines.append("")
        return "\n".join(lines) + ("\n" if lines else "")

    def cancel_task(self, task_id: str) -> JsonObject:
        record = self.app.fetch_state(A2A_TASK_COLLECTION, task_id)
        if record is None:
            raise A2aTaskNotFound(f"A2A task not found: {task_id}")
        if record.get("status") in TERMINAL_STATES:
            return task_from_record(record)
        task = task_from_record(record)
        now = _now_iso(self.app)
        task["status"] = {"state": "canceled", "timestamp": now}
        event = task_status_event(task_id=task_id, context_id=str(record["context_id"]), status=task["status"], final=True, timestamp=now)
        events = events_from_record(record) + [event]
        updated = {
            **record,
            "status": "canceled",
            "response": json.dumps(task, sort_keys=True),
            "events": json.dumps(events, sort_keys=True),
            "updated_at": now,
        }
        self.app.put_state(A2A_TASK_COLLECTION, str(record["id"]), updated)
        self._enqueue_push_notification(task_id, "task.status.canceled", event, push_from_record(record), now)
        self.app.emit_event(
            event_type="a2a.task.canceled",
            target_type="a2a_task",
            target_id=task_id,
            metadata={"context_id": record["context_id"]},
        )
        return task

    def complete_task(self, task_id: str, *, message_text: str | None = None) -> JsonObject:
        record = self.app.fetch_state(A2A_TASK_COLLECTION, task_id)
        if record is None:
            raise A2aTaskNotFound(f"A2A task not found: {task_id}")
        self._require_lease_token(record, lease_token=None)
        return self._complete_task_record(record, message_text=message_text)

    def complete_claimed_task(self, task_id: str, *, lease_token: str, message_text: str | None = None) -> JsonObject:
        record = self.app.fetch_state(A2A_TASK_COLLECTION, task_id)
        if record is None:
            raise A2aTaskNotFound(f"A2A task not found: {task_id}")
        self._require_lease_token(record, lease_token=lease_token)
        return self._complete_task_record(record, message_text=message_text)

    def claim_task(self, task_id: str, *, owner: str, lease_seconds: int = 300) -> JsonObject:
        if not owner.strip():
            raise A2aInvalidRequest("A2A task lease owner is required")
        if lease_seconds < 1 or lease_seconds > 3600:
            raise A2aInvalidRequest("A2A task lease_seconds must be between 1 and 3600")
        record = self.app.fetch_state(A2A_TASK_COLLECTION, task_id)
        if record is None:
            raise A2aTaskNotFound(f"A2A task not found: {task_id}")
        if record.get("status") in TERMINAL_STATES:
            raise A2aInvalidRequest("A2A task lease cannot be acquired for a terminal task")
        metadata = metadata_from_record(record)
        now = self.app.now()
        lease = metadata.get("lease")
        if isinstance(lease, Mapping) and isinstance(lease.get("token"), str):
            expires_at = str(lease.get("expiresAt") or "")
            if expires_at and expires_at > _now_iso(self.app):
                raise A2aInvalidRequest("A2A task lease is already held")
        token = self.app.new_id("a2a-lease")
        metadata["lease"] = {
            "owner": owner.strip(),
            "token": token,
            "acquiredAt": now.isoformat(),
            "expiresAt": (now + timedelta(seconds=lease_seconds)).isoformat(),
        }
        updated = {
            **record,
            "metadata": json.dumps(metadata, sort_keys=True),
            "updated_at": now.isoformat(),
        }
        self.app.put_state(A2A_TASK_COLLECTION, str(record["id"]), updated)
        self.app.emit_event(
            event_type="a2a.task.lease_acquired",
            target_type="a2a_task",
            target_id=task_id,
            metadata={"context_id": record["context_id"], "owner": owner.strip()},
        )
        return {"taskId": task_id, "lease": metadata["lease"]}

    def prepare_push_delivery(self, push_id: str, *, shared_secret: str | None = None) -> JsonObject:
        record = self.app.fetch_state(A2A_PUSH_COLLECTION, push_id)
        if record is None:
            raise A2aTaskNotFound(f"A2A push notification not found: {push_id}")
        if int(record.get("attempt_count") or 0) >= MAX_PUSH_DELIVERY_ATTEMPTS:
            raise A2aInvalidRequest("A2A push notification has exhausted delivery attempts")
        target_url = str(record.get("target_url") or "")
        validated_push_target_url(target_url, allowed_hosts=self.allowed_push_hosts)
        payload = push_notification_from_record(record)["payload"]
        body = json.dumps(payload, sort_keys=True)
        if len(body.encode("utf-8")) > MAX_PUSH_PAYLOAD_BYTES:
            raise A2aInvalidRequest("A2A push notification payload exceeds delivery size limit")
        headers: JsonObject = {
            "Content-Type": "application/json",
            "X-ASEC-A2A-Event-Type": str(record.get("event_type") or ""),
            "X-ASEC-A2A-Push-ID": push_id,
        }
        if shared_secret:
            signature = hmac.new(shared_secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()
            headers["X-ASEC-A2A-Signature"] = f"sha256={signature}"
        return {
            "pushId": push_id,
            "method": "POST",
            "url": target_url,
            "headers": headers,
            "body": body,
        }

    def record_push_delivery_attempt(
        self,
        push_id: str,
        *,
        delivered: bool,
        status_code: int | None = None,
        response_body: str | None = None,
        error: str | None = None,
    ) -> JsonObject:
        record = self.app.fetch_state(A2A_PUSH_COLLECTION, push_id)
        if record is None:
            raise A2aTaskNotFound(f"A2A push notification not found: {push_id}")
        attempts = push_attempts_from_record(record)
        now = _now_iso(self.app)
        attempt = {
            "attempt": len(attempts) + 1,
            "delivered": delivered,
            "statusCode": status_code,
            "responseSnippet": _snippet(response_body or ""),
            "error": _snippet(error or ""),
            "attemptedAt": now,
        }
        attempts.append(attempt)
        attempt_count = len(attempts)
        status = "delivered" if delivered else "failed" if attempt_count >= MAX_PUSH_DELIVERY_ATTEMPTS else "pending"
        updated = {
            **record,
            "status": status,
            "attempt_count": attempt_count,
            "attempts": json.dumps(attempts, sort_keys=True),
            "last_error": None if delivered else attempt["error"],
            "next_attempt_at": None if delivered or status == "failed" else _now_plus_seconds_iso(self.app, min(300, 2 ** attempt_count)),
            "delivered_at": now if delivered else record.get("delivered_at"),
        }
        self.app.put_state(A2A_PUSH_COLLECTION, push_id, updated)
        self.app.emit_event(
            event_type="a2a.push.delivery_attempted",
            target_type="a2a_push_notification",
            target_id=push_id,
            metadata={"task_id": record.get("task_id"), "delivered": delivered, "attempt_count": attempt_count},
        )
        return push_notification_from_record(updated)

    def _complete_task_record(self, record: Mapping[str, JsonValue], *, message_text: str | None = None) -> JsonObject:
        if record.get("status") in TERMINAL_STATES:
            return task_from_record(record)
        task_id = str(record["id"])
        task = task_from_record(record)
        request = request_from_record(record)
        received_text = _message_text(_mapping(request.get("message")))
        now = _now_iso(self.app)
        task["status"] = {
            "state": "completed",
            "timestamp": now,
            "message": assistant_message(
                message_text
                or f"ASEC accepted the async A2A task. Use MCP, API, CLI, or A2A capability interfaces for supervised state changes. Summary: {received_text[:240]}"
            ),
        }
        task["artifacts"] = [
            {
                "artifactId": f"{task_id}:summary",
                "name": "asec-a2a-summary",
                "parts": [
                    {
                        "kind": "data",
                        "data": {
                            "received_text": received_text,
                            "available_interfaces": ["api", "cli", "mcp", "a2a"],
                            "execution_approval": "not_granted",
                        },
                    }
                ],
            }
        ]
        event = task_status_event(
            task_id=task_id,
            context_id=str(record["context_id"]),
            status=task["status"],
            final=True,
            timestamp=now,
        )
        events = events_from_record(record) + [event]
        updated = {
            **record,
            "status": "completed",
            "response": json.dumps(task, sort_keys=True),
            "events": json.dumps(events, sort_keys=True),
            "updated_at": now,
        }
        self.app.put_state(A2A_TASK_COLLECTION, str(record["id"]), updated)
        self._enqueue_push_notification(task_id, "task.status.completed", event, push_from_record(record), now)
        self.app.emit_event(
            event_type="a2a.task.completed",
            target_type="a2a_task",
            target_id=task_id,
            metadata={"context_id": record["context_id"]},
        )
        return task

    def _require_lease_token(self, record: Mapping[str, JsonValue], *, lease_token: str | None) -> None:
        metadata = metadata_from_record(record)
        lease = metadata.get("lease")
        if not isinstance(lease, Mapping):
            return
        expected = lease.get("token")
        if not isinstance(expected, str) or not expected.strip():
            return
        expires_at = str(lease.get("expiresAt") or "")
        if expires_at and expires_at <= _now_iso(self.app):
            return
        if lease_token != expected:
            raise A2aInvalidRequest("A2A task completion requires the active lease token")

    def list_push_notifications(self, params: Mapping[str, JsonValue] | None = None) -> JsonObject:
        filters: dict[str, JsonValue] = {}
        task_id = _optional_str(params or {}, "taskId") or _optional_str(params or {}, "task_id")
        status = _optional_str(params or {}, "status")
        if task_id is not None:
            filters["task_id"] = task_id
        if status is not None:
            filters["status"] = status
        records = self.app.ports.state.fetch_many(A2A_PUSH_COLLECTION, filters=filters)
        return {"pushNotifications": [push_notification_from_record(record) for record in records]}

    def _enqueue_push_notification(
        self,
        task_id: str,
        event_type: str,
        payload: JsonObject,
        push_notification: Mapping[str, JsonValue],
        now: str,
    ) -> None:
        target_url = push_target_url(push_notification)
        if target_url is None:
            return
        push_id = self.app.new_id("a2a-push")
        self.app.put_state(
            A2A_PUSH_COLLECTION,
            push_id,
            {
                "id": push_id,
                "task_id": task_id,
                "target_url": target_url,
                "event_type": event_type,
                "payload": json.dumps(payload, sort_keys=True),
                "status": "pending",
                "attempt_count": 0,
                "attempts": "[]",
                "last_error": None,
                "next_attempt_at": None,
                "created_at": now,
                "delivered_at": None,
            },
        )


def validate_push_notification_config(params: Mapping[str, JsonValue], *, allowed_hosts: tuple[str, ...] = ()) -> None:
    push_notification_config(params, allowed_hosts=allowed_hosts)


def task_from_record(record: Mapping[str, JsonValue]) -> JsonObject:
    response = record.get("response")
    if isinstance(response, str):
        decoded = json.loads(response)
        if isinstance(decoded, Mapping):
            return dict(decoded)
    raise ValueError("A2A task record has invalid response payload")


def request_from_record(record: Mapping[str, JsonValue]) -> JsonObject:
    request = record.get("request")
    if isinstance(request, str):
        decoded = json.loads(request)
        if isinstance(decoded, Mapping):
            return dict(decoded)
    return {}


def events_from_record(record: Mapping[str, JsonValue]) -> list[JsonObject]:
    events = record.get("events")
    if not isinstance(events, str):
        return []
    decoded = json.loads(events)
    if not isinstance(decoded, list):
        return []
    return [dict(event) for event in decoded if isinstance(event, Mapping)]


def push_from_record(record: Mapping[str, JsonValue]) -> JsonObject:
    push = record.get("push_notification")
    if isinstance(push, str):
        decoded = json.loads(push)
        if isinstance(decoded, Mapping):
            return dict(decoded)
    return {}


def metadata_from_record(record: Mapping[str, JsonValue]) -> JsonObject:
    metadata = record.get("metadata")
    if isinstance(metadata, str):
        decoded = json.loads(metadata)
        if isinstance(decoded, Mapping):
            return dict(decoded)
    if isinstance(metadata, Mapping):
        return dict(metadata)
    return {}


def push_notification_from_record(record: Mapping[str, JsonValue]) -> JsonObject:
    payload = record.get("payload")
    decoded_payload: JsonObject = {}
    if isinstance(payload, str):
        decoded = json.loads(payload)
        if isinstance(decoded, Mapping):
            decoded_payload = dict(decoded)
    return {
        "id": record.get("id"),
        "taskId": record.get("task_id"),
        "targetUrl": record.get("target_url"),
        "eventType": record.get("event_type"),
        "payload": decoded_payload,
        "status": record.get("status"),
        "attemptCount": record.get("attempt_count"),
        "attempts": push_attempts_from_record(record),
        "lastError": record.get("last_error"),
        "nextAttemptAt": record.get("next_attempt_at"),
        "createdAt": record.get("created_at"),
        "deliveredAt": record.get("delivered_at"),
    }


def push_attempts_from_record(record: Mapping[str, JsonValue]) -> list[JsonObject]:
    attempts = record.get("attempts")
    if not isinstance(attempts, str):
        return []
    decoded = json.loads(attempts)
    if not isinstance(decoded, list):
        return []
    return [dict(item) for item in decoded if isinstance(item, Mapping)]


def task_status_event(*, task_id: str, context_id: str, status: JsonObject, final: bool, timestamp: str) -> JsonObject:
    return {
        "eventId": f"{task_id}:{status.get('state')}:{timestamp}",
        "kind": "status-update",
        "taskId": task_id,
        "contextId": context_id,
        "status": status,
        "final": final,
        "timestamp": timestamp,
    }


def assistant_message(text: str) -> JsonObject:
    return {
        "messageId": "asec-response",
        "role": "agent",
        "parts": [{"kind": "text", "text": text}],
        "kind": "message",
    }


def push_notification_config(params: Mapping[str, JsonValue], *, allowed_hosts: tuple[str, ...] = ()) -> JsonObject:
    for name in ("pushNotification", "pushNotificationConfig"):
        value = params.get(name)
        if isinstance(value, Mapping):
            config = dict(value)
            push_target_url(config, allowed_hosts=allowed_hosts)
            return config
    return {}


def push_target_url(push_notification: Mapping[str, JsonValue], *, allowed_hosts: tuple[str, ...] = ()) -> str | None:
    for name in ("url", "target_url", "targetUrl", "callbackUrl"):
        value = push_notification.get(name)
        if isinstance(value, str) and value.strip():
            return validated_push_target_url(value.strip(), allowed_hosts=allowed_hosts)
    return None


def validated_push_target_url(value: str, *, allowed_hosts: tuple[str, ...] = ()) -> str:
    parsed = urlparse(value)
    if parsed.scheme != "https":
        raise A2aInvalidRequest("A2A push notification URL must use https")
    if not parsed.hostname:
        raise A2aInvalidRequest("A2A push notification URL must include a host")
    if parsed.username or parsed.password:
        raise A2aInvalidRequest("A2A push notification URL must not include credentials")
    host = parsed.hostname.strip("[]").lower()
    if host in {"localhost", "metadata.google.internal"} or host.endswith(".localhost"):
        raise A2aInvalidRequest("A2A push notification URL host is not allowed")
    normalized_allowed = {allowed.strip().lower() for allowed in allowed_hosts if allowed.strip()}
    if normalized_allowed and host not in normalized_allowed:
        raise A2aInvalidRequest("A2A push notification URL host is not in the configured allowlist")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return value
    if address.is_loopback or address.is_link_local or address.is_private or address.is_multicast or address.is_reserved or address.is_unspecified:
        raise A2aInvalidRequest("A2A push notification URL host is not allowed")
    return value


def _message_text(message: Mapping[str, JsonValue]) -> str:
    parts = message.get("parts")
    if not isinstance(parts, list):
        content = message.get("content")
        parts = content if isinstance(content, list) else []
    texts: list[str] = []
    for part in parts:
        if not isinstance(part, Mapping):
            continue
        text = part.get("text")
        if isinstance(text, str):
            texts.append(text)
    return "\n".join(texts).strip()


def _mapping(value: object) -> JsonObject:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError("expected object")
    return dict(value)


def _optional_str(params: Mapping[str, JsonValue], name: str) -> str | None:
    value = params.get(name)
    return value if isinstance(value, str) and value.strip() else None


def _now_iso(app: AsecApplication) -> str:
    value = app.now()
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _now_plus_seconds_iso(app: AsecApplication, seconds: int) -> str:
    value = app.now()
    if hasattr(value, "__add__"):
        return (value + timedelta(seconds=seconds)).isoformat()
    return str(value)


def _snippet(value: str) -> str:
    encoded = value.encode("utf-8")
    if len(encoded) <= MAX_PUSH_RESPONSE_SNIPPET_BYTES:
        return value
    return encoded[:MAX_PUSH_RESPONSE_SNIPPET_BYTES].decode("utf-8", errors="ignore")
