from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from dataclasses import dataclass, field
from typing import Any

from asec.runtime.config import Config
from asec.control.storage.repositories.projects import get_project
from asec.monitoring.events import Event, LocalEventBroker
from asec.model_clients.base import ModelResponse
from asec.model_clients.errors import ModelErrorClassification
from asec.model_clients.invocations import create_model_invocation_result
from asec.model_clients.models import ModelInvocationResultCreate
from asec.tracing import TraceContext


MODEL_INVOCATION_COMPLETED_TOPIC = "model_invocation.completed"


@dataclass
class ModelInvocationStorageSubscriber:
    conn: DatabaseConnection
    config: Config
    actor: str = "model_call_test_runner"
    invocation_ids: list[str] = field(default_factory=list)

    def handle(self, event: Event) -> None:
        if event.topic != MODEL_INVOCATION_COMPLETED_TOPIC:
            return
        invocation = _invocation_from_event(event)
        invocation_id = create_model_invocation_result(
            self.conn,
            self.config,
            invocation,
            actor=self.actor,
            trace_context=event.payload.get("trace_context"),
            invocation_id=event.payload.get("model_invocation_id"),
        )
        event.payload["model_invocation_id"] = invocation_id
        self.invocation_ids.append(invocation_id)


def record_model_call_invocation(
    conn: DatabaseConnection,
    config: Config,
    *,
    test_name: str,
    role: str,
    run_name: str,
    fixture: dict[str, Any],
    system_prompt: str,
    fixture_prompt: str,
    response: ModelResponse,
    model_error: ModelErrorClassification,
    broker: LocalEventBroker | None = None,
    model_invocation_id: str | None = None,
    trace_context: TraceContext | None = None,
) -> str:
    broker = broker or LocalEventBroker()
    subscriber = ModelInvocationStorageSubscriber(conn, config)
    subscription = broker.subscribe(MODEL_INVOCATION_COMPLETED_TOPIC, subscriber.handle)
    event = build_model_call_invocation_event(
        conn,
        test_name=test_name,
        role=role,
        run_name=run_name,
        fixture=fixture,
        system_prompt=system_prompt,
        fixture_prompt=fixture_prompt,
        response=response,
        model_error=model_error,
        model_invocation_id=model_invocation_id,
        trace_context=trace_context,
    )
    try:
        broker.publish(event)
    finally:
        broker.unsubscribe(subscription)
    invocation_id = event.payload.get("model_invocation_id")
    if not isinstance(invocation_id, str):
        raise RuntimeError("model invocation storage subscriber did not record an invocation")
    return invocation_id


def build_model_call_invocation_event(
    conn: DatabaseConnection,
    *,
    test_name: str,
    role: str,
    run_name: str,
    fixture: dict[str, Any],
    system_prompt: str,
    fixture_prompt: str,
    response: ModelResponse,
    model_error: ModelErrorClassification,
    model_invocation_id: str | None = None,
    trace_context: TraceContext | None = None,
) -> Event:
    inputs = fixture.get("inputs", {})
    project_id = inputs.get("project_id") if isinstance(inputs, dict) else None
    if not isinstance(project_id, str) or not _project_exists(conn, project_id):
        project_id = None
    return Event(
        topic=MODEL_INVOCATION_COMPLETED_TOPIC,
        payload={
            "project_id": project_id,
            "task_id": inputs.get("task_id") if isinstance(inputs, dict) else None,
            "model_invocation_id": model_invocation_id,
            "trace_context": trace_context,
            "role": role,
            "model": response.model,
            "exit_code": response.exit_code,
            "error_class": model_error.error_class,
            "retryable": model_error.retryable,
            "resolution_strategy": model_error.resolution_strategy,
            "prompt": {
                "system_prompt": system_prompt,
                "prompt": fixture_prompt,
            },
            "output": response.content,
            "stderr": response.stderr,
            "token_usage": response.token_usage,
            "duration_ms": response.duration_ms,
            "metadata": {
                "model_call_test": test_name,
                "fixture_id": fixture["id"],
                "run_name": run_name,
            },
        },
    )


def _invocation_from_event(event: Event) -> ModelInvocationResultCreate:
    payload = event.payload
    return ModelInvocationResultCreate(
        project_id=payload.get("project_id"),
        task_id=payload.get("task_id"),
        prompt_definition_id=payload.get("prompt_definition_id"),
        role=payload["role"],
        model=payload.get("model"),
        exit_code=payload["exit_code"],
        error_class=payload["error_class"],
        retryable=payload["retryable"],
        resolution_strategy=payload["resolution_strategy"],
        provider_error_code=payload.get("provider_error_code"),
        prompt=payload.get("prompt"),
        output=payload.get("output"),
        stderr=payload.get("stderr"),
        token_usage=payload.get("token_usage"),
        duration_ms=payload.get("duration_ms"),
        metadata=payload.get("metadata", {}),
    )


def _project_exists(conn: DatabaseConnection, project_id: str) -> bool:
    return get_project(conn, project_id) is not None
