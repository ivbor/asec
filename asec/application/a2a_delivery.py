from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
import urllib.error
import urllib.request

from asec.application.a2a import A2aClientError, A2aTaskService
from asec.ports.contracts import JsonObject, JsonValue


@dataclass(frozen=True)
class A2aPushDeliveryResult:
    push_id: str
    delivered: bool
    status_code: int | None = None
    error: str | None = None


@dataclass(frozen=True)
class A2aPushDeliveryRun:
    delivered: list[A2aPushDeliveryResult] = field(default_factory=list)
    failed: list[A2aPushDeliveryResult] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    def to_dict(self) -> JsonObject:
        return {
            "delivered": [result.__dict__ for result in self.delivered],
            "failed": [result.__dict__ for result in self.failed],
            "skipped": list(self.skipped),
        }


class A2aPushTransport:
    def deliver(self, prepared: Mapping[str, JsonValue]) -> tuple[int, str]:
        raise NotImplementedError


@dataclass(frozen=True)
class UrllibA2aPushTransport(A2aPushTransport):
    timeout_seconds: float = 10.0

    def deliver(self, prepared: Mapping[str, JsonValue]) -> tuple[int, str]:
        body = str(prepared["body"]).encode("utf-8")
        headers = {str(key): str(value) for key, value in _mapping(prepared.get("headers")).items()}
        request = urllib.request.Request(
            str(prepared["url"]),
            data=body,
            headers=headers,
            method=str(prepared.get("method") or "POST"),
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                return int(response.status), response.read(2048).decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            return int(exc.code), exc.read(2048).decode("utf-8", errors="replace")


@dataclass(frozen=True)
class A2aPushDeliveryWorker:
    service: A2aTaskService
    transport: A2aPushTransport
    shared_secret: str | None = None
    max_deliveries: int = 10

    def deliver_pending(self) -> A2aPushDeliveryRun:
        if self.max_deliveries < 1:
            raise ValueError("max_deliveries must be at least 1")
        delivered: list[A2aPushDeliveryResult] = []
        failed: list[A2aPushDeliveryResult] = []
        skipped: list[str] = []
        pending = self.service.list_push_notifications({"status": "pending"})["pushNotifications"]
        for record in pending if isinstance(pending, list) else []:
            if not isinstance(record, Mapping):
                continue
            push_id = str(record.get("id") or "")
            if not push_id:
                continue
            if len(delivered) + len(failed) >= self.max_deliveries:
                skipped.append(push_id)
                continue
            if _not_due(record):
                skipped.append(push_id)
                continue
            try:
                prepared = self.service.prepare_push_delivery(push_id, shared_secret=self.shared_secret)
                status_code, response_body = self.transport.deliver(prepared)
                ok = 200 <= status_code < 300
                self.service.record_push_delivery_attempt(
                    push_id,
                    delivered=ok,
                    status_code=status_code,
                    response_body=response_body,
                    error=None if ok else f"HTTP {status_code}",
                )
                result = A2aPushDeliveryResult(push_id=push_id, delivered=ok, status_code=status_code, error=None if ok else f"HTTP {status_code}")
            except A2aClientError as exc:
                self.service.record_push_delivery_attempt(push_id, delivered=False, error=str(exc))
                result = A2aPushDeliveryResult(push_id=push_id, delivered=False, error=str(exc))
            except Exception as exc:
                self.service.record_push_delivery_attempt(push_id, delivered=False, error=f"{type(exc).__name__}: {exc}")
                result = A2aPushDeliveryResult(push_id=push_id, delivered=False, error=f"{type(exc).__name__}: {exc}")
            if result.delivered:
                delivered.append(result)
            else:
                failed.append(result)
        return A2aPushDeliveryRun(delivered=delivered, failed=failed, skipped=skipped)


def _not_due(record: Mapping[str, JsonValue]) -> bool:
    next_attempt_at = record.get("nextAttemptAt")
    if not isinstance(next_attempt_at, str) or not next_attempt_at.strip():
        return False
    try:
        return datetime.fromisoformat(next_attempt_at) > datetime.now(datetime.fromisoformat(next_attempt_at).tzinfo)
    except ValueError:
        return False


def _mapping(value: object) -> JsonObject:
    return dict(value) if isinstance(value, Mapping) else {}
