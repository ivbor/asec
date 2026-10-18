from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..runtime.config import Config
from ..runtime.constants import RESOLUTION_STRATEGIES
from asec.model_clients.models import ModelInvocationResultCreate
from ..monitoring.artifacts import now, read_artifact, write_artifact
from ..monitoring.audit import record_event
from ..monitoring.storage.repositories.artifacts import get_artifact
from ..monitoring.storage.repositories import monitoring as monitoring_repo
from ..tracing import TraceContext, TraceEventCreate, record_trace_event
from .errors import MODEL_ERROR_CLASSES
from .token_usage import estimate_token_usage, token_usage_or_estimate


def create_model_invocation_result(
    conn: DatabaseConnection,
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
    token_usage, token_usage_source = token_usage_or_estimate(
        invocation.token_usage,
        prompt=invocation.prompt,
        output=invocation.output,
    )
    invocation = replace(
        invocation,
        token_usage=token_usage,
        metadata={
            **invocation.metadata,
            "token_usage_source": invocation.metadata.get("token_usage_source", token_usage_source),
        },
    )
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
        duration_ms=invocation.duration_ms,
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
    conn: DatabaseConnection,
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
                "model_tier": invocation.metadata.get("model_tier"),
                "reasoning_effort": invocation.metadata.get("reasoning_effort"),
                "selected_model": invocation.metadata.get("selected_model"),
                "model_selection_confidence": invocation.metadata.get("model_selection_confidence"),
                "model_selection_score": invocation.metadata.get("model_selection_score"),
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


def get_model_invocation_result(conn: DatabaseConnection, invocation_id: str) -> sqlite3.Row | None:
    return monitoring_repo.get_model_invocation_result(conn, invocation_id)


def list_model_invocation_results(
    conn: DatabaseConnection,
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


def backfill_model_invocation_token_usage(conn: DatabaseConnection, config: Config) -> dict[str, int]:
    """Estimate missing usage from persisted prompt and output artifacts."""
    rows = monitoring_repo.list_model_invocation_results(conn, clauses=["token_usage IS NULL"], params=[])
    result = {"scanned": len(rows), "backfilled": 0, "skipped_missing_artifacts": 0}
    for row in rows:
        prompt = _read_invocation_artifact(conn, config, row["prompt_ref"])
        output = _read_invocation_artifact(conn, config, row["output_ref"])
        if prompt is _MISSING or output is _MISSING:
            result["skipped_missing_artifacts"] += 1
            continue
        metadata = json.loads(row["metadata"] or "{}")
        metadata["token_usage_source"] = "estimated_backfill"
        if monitoring_repo.update_model_invocation_token_usage(
            conn,
            invocation_id=row["id"],
            token_usage_json=json.dumps(estimate_token_usage(prompt, output), sort_keys=True),
            metadata_json=json.dumps(metadata, sort_keys=True),
        ):
            result["backfilled"] += 1
    conn.commit()
    return result


_MISSING = object()


def _read_invocation_artifact(conn: DatabaseConnection, config: Config, artifact_id: str | None) -> Any:
    if not artifact_id:
        return _MISSING
    artifact = get_artifact(conn, artifact_id)
    if artifact is None:
        return _MISSING
    try:
        content = read_artifact(config, artifact["content_ref"])
    except (FileNotFoundError, OSError):
        return _MISSING
    if Path(artifact["content_ref"]).suffix.lower() == ".json":
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return _MISSING
    return content


def _write_optional_artifact(
    conn: DatabaseConnection,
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
