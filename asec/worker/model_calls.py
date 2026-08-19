"""Worker model invocation request and trace helpers."""

from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path
from typing import Any

from asec.model_clients.base import AsyncModelClient, ModelClient, ModelRequest, ModelResponse, complete_model_async
from asec.tracing import TraceContext, TraceEventCreate, record_trace_event


def worker_model_request(
    system_prompt: str,
    prompt: str,
    execution_root: Path,
    *,
    task_id: str,
    worker_run_id: str,
    isolate_worktree: bool,
    tool_round: int | None,
) -> ModelRequest:
    metadata = {
        "task_id": task_id,
        "worker_run_id": worker_run_id,
        "role": "general_software_engineer",
        "worktree_isolated": str(isolate_worktree),
    }
    if tool_round is not None:
        metadata["tool_round"] = str(tool_round)
    return ModelRequest(
        system_prompt=system_prompt,
        prompt=prompt,
        working_directory=str(execution_root),
        metadata=metadata,
    )


def complete_worker_model_with_trace(
    conn: sqlite3.Connection,
    client: ModelClient,
    request: ModelRequest,
    *,
    project_id: str,
    task_id: str,
    worker_run_id: str,
    worker_team_id: str | None,
    worker_team_task_id: str | None,
    actor: str,
    trace_context: TraceContext | None = None,
) -> tuple[ModelResponse, str, TraceContext]:
    invocation_id = str(uuid.uuid4())
    context = (
        (trace_context or TraceContext())
        .with_task(task_id, project_id=project_id)
        .with_worker_run(worker_run_id)
        .with_worker_team(worker_team_id=worker_team_id, worker_team_task_id=worker_team_task_id)
        .with_model_invocation(invocation_id)
    )
    metadata = {
        "role": request.metadata.get("role"),
        "worker_run_id": worker_run_id,
        "worker_team_id": worker_team_id,
        "worker_team_task_id": worker_team_task_id,
        "tool_round": request.metadata.get("tool_round"),
    }
    _record_model_trace_event(
        conn,
        "model.invocation.requested",
        context=context,
        actor=actor,
        summary="Worker model invocation requested",
        status="requested",
        metadata=metadata,
    )
    _record_model_trace_event(
        conn,
        "model.invocation.started",
        context=context,
        actor=actor,
        summary="Worker model invocation started",
        status="started",
        metadata=metadata,
    )
    return complete_worker_model(client, request), invocation_id, context


async def complete_worker_model_with_trace_async(
    conn: sqlite3.Connection,
    client: ModelClient | AsyncModelClient,
    request: ModelRequest,
    *,
    project_id: str,
    task_id: str,
    worker_run_id: str,
    worker_team_id: str | None,
    worker_team_task_id: str | None,
    actor: str,
    trace_context: TraceContext | None = None,
) -> tuple[ModelResponse, str, TraceContext]:
    invocation_id = str(uuid.uuid4())
    context = (
        (trace_context or TraceContext())
        .with_task(task_id, project_id=project_id)
        .with_worker_run(worker_run_id)
        .with_worker_team(worker_team_id=worker_team_id, worker_team_task_id=worker_team_task_id)
        .with_model_invocation(invocation_id)
    )
    metadata = {
        "role": request.metadata.get("role"),
        "worker_run_id": worker_run_id,
        "worker_team_id": worker_team_id,
        "worker_team_task_id": worker_team_task_id,
        "tool_round": request.metadata.get("tool_round"),
        "execution_mode": "async",
    }
    _record_model_trace_event(
        conn,
        "model.invocation.requested",
        context=context,
        actor=actor,
        summary="Worker model invocation requested",
        status="requested",
        metadata=metadata,
    )
    _record_model_trace_event(
        conn,
        "model.invocation.started",
        context=context,
        actor=actor,
        summary="Worker model invocation started",
        status="started",
        metadata=metadata,
    )
    return await complete_worker_model_async(client, request), invocation_id, context


def complete_worker_model(client: ModelClient, request: ModelRequest) -> ModelResponse:
    try:
        return client.complete(request)
    except Exception as exc:
        return ModelResponse(
            content="",
            exit_code=1,
            stderr=f"{type(exc).__name__}: {exc}",
            model="worker-client",
        )


async def complete_worker_model_async(client: ModelClient | AsyncModelClient, request: ModelRequest) -> ModelResponse:
    try:
        return await complete_model_async(client, request)
    except Exception as exc:
        return ModelResponse(
            content="",
            exit_code=1,
            stderr=f"{type(exc).__name__}: {exc}",
            model="worker-client",
        )


def metadata_text(metadata: dict[str, Any] | None, key: str) -> str | None:
    if metadata is None:
        return None
    value = metadata.get(key)
    return str(value) if value else None


def _record_model_trace_event(
    conn: sqlite3.Connection,
    event_type: str,
    *,
    context: TraceContext,
    actor: str,
    summary: str,
    status: str,
    metadata: dict[str, Any],
) -> None:
    record_trace_event(
        conn,
        TraceEventCreate(
            event_type=event_type,
            actor=actor,
            source="model.general_software_engineer",
            summary=summary,
            context=context,
            target_type="model_invocation_result",
            target_id=context.model_invocation_id,
            status=status,
            metadata={key: value for key, value in metadata.items() if value is not None},
        ),
    )
