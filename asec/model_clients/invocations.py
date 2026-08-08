from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from ..runtime.config import Config
from ..runtime.constants import RESOLUTION_STRATEGIES
from asec.model_clients.models import ModelInvocationResultCreate
from ..monitoring.artifacts import now, write_artifact
from ..monitoring.audit import record_event
from ..monitoring.storage.repositories import monitoring as monitoring_repo
from ..tracing import TraceContext, TraceEventCreate, record_trace_event
from .errors import MODEL_ERROR_CLASSES


def create_model_invocation_result(
    conn: sqlite3.Connection,
    config: Config,
    invocation: ModelInvocationResultCreate,
    *,
    actor: str = "model_client",
    trace_context: TraceContext | None = None,
    invocation_id: str | None = None,
) -> str:
    invocation.validate()
    if invocation.error_class not in MODEL_ERROR_CLASSES:
        raise ValueError(f"invalid model error_class: {invocation.error_class}")
    if invocation.resolution_strategy != "continue" and invocation.resolution_strategy not in RESOLUTION_STRATEGIES:
        raise ValueError(f"invalid resolution_strategy: {invocation.resolution_strategy}")
    invocation_id = invocation_id or str(uuid.uuid4())
    created_at = now()
    prompt_ref = _write_optional_artifact(
        conn,
        config,
        invocation.prompt,
        created_by=actor,
        project_id=invocation.project_id,
        task_id=invocation.task_id,
    )
    output_ref = _write_optional_artifact(
        conn,
        config,
        invocation.output,
        created_by=actor,
        project_id=invocation.project_id,
        task_id=invocation.task_id,
    )
    stderr_ref = _write_optional_artifact(
        conn,
        config,
        invocation.stderr,
        created_by=actor,
        project_id=invocation.project_id,
        task_id=invocation.task_id,
    )
    monitoring_repo.insert_model_invocation_result(
        conn,
        invocation_id=invocation_id,
        project_id=invocation.project_id,
        task_id=invocation.task_id,
        role=invocation.role,
        prompt_definition_id=invocation.prompt_definition_id,
        model=invocation.model,
        exit_code=invocation.exit_code,
        error_class=invocation.error_class,
        retryable=invocation.retryable,
        resolution_strategy=invocation.resolution_strategy,
        provider_error_code=invocation.provider_error_code,
        prompt_ref=prompt_ref,
        output_ref=output_ref,
        stderr_ref=stderr_ref,
        token_usage_json=json.dumps(invocation.token_usage, sort_keys=True) if invocation.token_usage is not None else None,
        metadata_json=json.dumps(invocation.metadata, sort_keys=True),
        created_at=created_at,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="model_invocation.recorded",
        target_type="model_invocation_result",
        target_id=invocation_id,
        metadata={
            "project_id": invocation.project_id,
            "task_id": invocation.task_id,
            "role": invocation.role,
            "error_class": invocation.error_class,
            "retryable": invocation.retryable,
        },
    )
    _record_model_invocation_trace(
        conn,
        invocation,
        invocation_id=invocation_id,
        actor=actor,
        trace_context=trace_context,
    )
    return invocation_id


def _record_model_invocation_trace(
    conn: sqlite3.Connection,
    invocation: ModelInvocationResultCreate,
    *,
    invocation_id: str,
    actor: str,
    trace_context: TraceContext | None,
) -> None:
    context = (trace_context or TraceContext(project_id=invocation.project_id, task_id=invocation.task_id)).with_model_invocation(
        invocation_id
    )
    event_type = _model_invocation_trace_event_type(invocation.error_class)
    record_trace_event(
        conn,
        TraceEventCreate(
            event_type=event_type,
            actor=actor,
            source=f"model.{invocation.role}",
            summary=f"Model invocation {invocation.role} recorded with error_class={invocation.error_class}",
            context=context,
            target_type="model_invocation_result",
            target_id=invocation_id,
            status=_model_invocation_trace_status(invocation.error_class),
            metadata={
                "role": invocation.role,
                "model": invocation.model,
                "exit_code": invocation.exit_code,
                "error_class": invocation.error_class,
                "retryable": invocation.retryable,
                "resolution_strategy": invocation.resolution_strategy,
                "provider_error_code": invocation.provider_error_code,
                "prompt_definition_id": invocation.prompt_definition_id,
                **_trace_metadata_from_invocation_metadata(invocation.metadata),
            },
        ),
    )


def _model_invocation_trace_event_type(error_class: str) -> str:
    if error_class == "none":
        return "model.invocation.finished"
    if error_class == "timeout":
        return "model.invocation.timed_out"
    return "model.invocation.failed"


def _model_invocation_trace_status(error_class: str) -> str:
    if error_class == "none":
        return "finished"
    if error_class == "timeout":
        return "timed_out"
    return "failed"


def _trace_metadata_from_invocation_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    keys = {
        "operation",
        "worker_run_id",
        "worker_team_id",
        "worker_team_task_id",
        "engineering_team_plan_id",
        "engineering_team_package_id",
        "model_call_test",
        "fixture_id",
        "run_name",
    }
    return {key: value for key, value in metadata.items() if key in keys}


def get_model_invocation_result(conn: sqlite3.Connection, invocation_id: str) -> sqlite3.Row | None:
    return monitoring_repo.get_model_invocation_result(conn, invocation_id)


def list_model_invocation_results(
    conn: sqlite3.Connection,
    *,
    project_id: str | None = None,
    task_id: str | None = None,
    role: str | None = None,
    error_class: str | None = None,
) -> list[sqlite3.Row]:
    clauses: list[str] = []
    params: list[str] = []
    for column, value in [
        ("project_id", project_id),
        ("task_id", task_id),
        ("role", role),
        ("error_class", error_class),
    ]:
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    return monitoring_repo.list_model_invocation_results(conn, clauses=clauses, params=params)


def _write_optional_artifact(
    conn: sqlite3.Connection,
    config: Config,
    content: str | dict[str, Any] | list[Any] | None,
    *,
    created_by: str,
    project_id: str | None,
    task_id: str | None,
) -> str | None:
    if content is None:
        return None
    return write_artifact(
        conn,
        config,
        "model_invocation",
        content,
        created_by=created_by,
        project_id=project_id,
        task_id=task_id,
    )
