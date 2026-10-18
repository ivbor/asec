"""Worker model invocation request and trace helpers."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import asyncio
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from asec.model_clients.base import ModelClient, ModelRequest, ModelResponse
from asec.model_clients.runtime_ledger import (
    interruption_debug_metadata,
    model_request_debug_metadata,
    record_model_call_runtime_log,
    recovery_payload_from_metadata,
)
from asec.model_clients.selection import suggest_model_selection
from asec.model_clients.token_usage import estimate_token_usage
from asec.runtime.config import Config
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
    model_timeout_seconds: float | None = None,
    model_heartbeat_seconds: float | None = None,
    task_description: str | None = None,
    available_models: dict[str, str] | None = None,
) -> ModelRequest:
    selection = suggest_model_selection(task_description or prompt, available_models=available_models)
    estimated_prompt_tokens = estimate_token_usage(_full_prompt(system_prompt, prompt), "")["prompt_tokens"]
    metadata = {
        "task_id": task_id,
        "worker_run_id": worker_run_id,
        "role": "general_software_engineer",
        "worktree_isolated": str(isolate_worktree),
        "model_tier": selection.model_tier,
        "reasoning_effort": selection.reasoning_effort,
        "model_selection_confidence": f"{selection.confidence:.2f}",
        "model_selection_score": str(selection.signal_score),
        "model_selection_reasons": "; ".join(selection.reasons),
        "estimated_prompt_tokens": str(estimated_prompt_tokens),
    }
    if selection.model is not None:
        metadata["selected_model"] = selection.model
    if tool_round is not None:
        metadata["tool_round"] = str(tool_round)
    if model_timeout_seconds is not None:
        metadata["model_timeout_seconds"] = str(model_timeout_seconds)
    if model_heartbeat_seconds is not None:
        metadata["model_heartbeat_seconds"] = str(model_heartbeat_seconds)
    return ModelRequest(
        system_prompt=system_prompt,
        prompt=prompt,
        working_directory=str(execution_root),
        metadata=metadata,
        model=selection.model,
        reasoning_effort=selection.reasoning_effort,
    )


async def complete_worker_model_with_trace_async(
    conn: DatabaseConnection,
    config: Config,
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
        **model_request_debug_metadata(request),
        "tool_round": request.metadata.get("tool_round"),
        "model_timeout_seconds": request.metadata.get("model_timeout_seconds"),
        "model_tier": request.metadata.get("model_tier"),
        "reasoning_effort": request.metadata.get("reasoning_effort"),
        "selected_model": request.metadata.get("selected_model"),
        "model_selection_confidence": request.metadata.get("model_selection_confidence"),
        "model_selection_score": request.metadata.get("model_selection_score"),
        "estimated_prompt_tokens": request.metadata.get("estimated_prompt_tokens"),
        "model_heartbeat_seconds": request.metadata.get("model_heartbeat_seconds"),
        "execution_mode": "async",
    }
    record_model_call_runtime_log(
        config,
        context=context,
        role="general_software_engineer",
        action_type="worker_model_requested",
        status="requested",
        summary="Worker model invocation requested",
        actor=actor,
        metadata=metadata,
    )
    record_model_call_runtime_log(
        config,
        context=context,
        role="general_software_engineer",
        action_type="worker_model_started",
        status="started",
        summary="Worker model invocation started",
        actor=actor,
        metadata=metadata,
    )
    started = time.monotonic()
    heartbeat_snapshots: list[dict[str, Any]] = []
    heartbeat_task = _start_worker_model_heartbeat(
        conn,
        context=context,
        actor=actor,
        metadata=metadata,
        started=started,
        config=config,
        snapshots=heartbeat_snapshots,
    )
    try:
        response = await complete_worker_model_async(client, request)
    except BaseException as exc:
        interrupted_metadata = {
            **metadata,
            **interruption_debug_metadata(
                exc,
                started=started,
                heartbeat_state={
                    "count": len(heartbeat_snapshots),
                    "last_elapsed_seconds": heartbeat_snapshots[-1].get("elapsed_seconds")
                    if heartbeat_snapshots
                    else None,
                    "last_at_monotonic": heartbeat_snapshots[-1].get("_heartbeat_monotonic")
                    if heartbeat_snapshots
                    else None,
                },
                result_persisted=False,
                recommended_recovery_action="retry_worker_model_invocation",
            ),
        }
        record_model_call_runtime_log(
            config,
            context=context,
            role="general_software_engineer",
            action_type="worker_model_interrupted",
            status="interrupted",
            summary="Worker model invocation interrupted before completion",
            actor=actor,
            metadata=interrupted_metadata,
            started=started,
            payload=recovery_payload_from_metadata(interrupted_metadata),
        )
        _record_execution_snapshot(
            conn,
            context=context,
            actor=actor,
            status="interrupted",
            metadata=interrupted_metadata,
        )
        raise
    finally:
        if heartbeat_task is not None:
            heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass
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
    _record_execution_snapshot(
        conn,
        context=context,
        actor=actor,
        status="started",
        metadata=metadata,
    )
    for snapshot in heartbeat_snapshots:
        _record_execution_snapshot(
            conn,
            context=context,
            actor=actor,
            status="running",
            metadata={key: value for key, value in snapshot.items() if key != "_heartbeat_monotonic"},
        )
    _record_execution_snapshot(
        conn,
        context=context,
        actor=actor,
        status="finished" if response.exit_code == 0 else "failed",
        metadata={
            **metadata,
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "exit_code": response.exit_code,
        },
    )
    record_model_call_runtime_log(
        config,
        context=context,
        role="general_software_engineer",
        action_type="worker_model_finished",
        status="finished" if response.exit_code == 0 else "failed",
        summary="Worker model invocation finished",
        actor=actor,
        metadata={**metadata, "exit_code": response.exit_code},
        started=started,
    )
    return response, invocation_id, context


async def complete_worker_model_async(client: ModelClient, request: ModelRequest) -> ModelResponse:
    try:
        return await client.complete(request)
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
    conn: DatabaseConnection,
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
    _commit_best_effort(conn)


def _record_execution_snapshot(
    conn: DatabaseConnection,
    *,
    context: TraceContext,
    actor: str,
    status: str,
    metadata: dict[str, Any],
) -> None:
    timeout = metadata.get("model_timeout_seconds")
    elapsed = metadata.get("elapsed_seconds", 0)
    remaining = None
    timeout_value = None
    if timeout is not None:
        try:
            timeout_value = float(timeout)
            remaining = max(timeout_value - float(elapsed), 0.0)
        except (TypeError, ValueError):
            remaining = None
    record_trace_event(
        conn,
        TraceEventCreate(
            event_type="execution.snapshot",
            actor=actor,
            source="worker.execution",
            summary="Worker model execution snapshot",
            context=context,
            target_type="model_invocation_result",
            target_id=context.model_invocation_id,
            status=status,
            metadata={
                "execution_phase": "worker_model_call",
                "model_timeout_seconds": timeout_value,
                "model_elapsed_seconds": elapsed,
                "model_remaining_seconds": remaining,
                "model_tier": metadata.get("model_tier"),
                "reasoning_effort": metadata.get("reasoning_effort"),
                "selected_model": metadata.get("selected_model"),
                "estimated_prompt_tokens": metadata.get("estimated_prompt_tokens"),
                "tool_round": metadata.get("tool_round"),
                "worker_run_id": metadata.get("worker_run_id"),
                "worker_team_id": metadata.get("worker_team_id"),
                "worker_team_task_id": metadata.get("worker_team_task_id"),
                "exit_code": metadata.get("exit_code"),
            },
        ),
    )
    _commit_best_effort(conn)


def _start_worker_model_heartbeat(
    conn: DatabaseConnection,
    *,
    config: Config,
    context: TraceContext,
    actor: str,
    metadata: dict[str, Any],
    started: float,
    snapshots: list[dict[str, Any]],
) -> asyncio.Task[None] | None:
    interval = _heartbeat_interval_seconds(metadata)
    if interval is None:
        return None
    return asyncio.create_task(
        _worker_model_heartbeat_loop(
            conn,
            context=context,
            actor=actor,
            metadata=metadata,
            started=started,
            interval=interval,
            config=config,
            snapshots=snapshots,
        )
    )


async def _worker_model_heartbeat_loop(
    conn: DatabaseConnection,
    *,
    config: Config,
    context: TraceContext,
    actor: str,
    metadata: dict[str, Any],
    started: float,
    interval: float,
    snapshots: list[dict[str, Any]],
) -> None:
    while True:
        await asyncio.sleep(interval)
        snapshot = {
            **metadata,
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "_heartbeat_monotonic": time.monotonic(),
        }
        snapshots.append(snapshot)
        trace_snapshot = {key: value for key, value in snapshot.items() if key != "_heartbeat_monotonic"}
        record_model_call_runtime_log(
            config,
            context=context,
            role="general_software_engineer",
            action_type="worker_model_heartbeat",
            status="running",
            summary="Worker model invocation still running",
            actor=actor,
            metadata={
                **trace_snapshot,
                "model_heartbeat_seconds": interval,
                "heartbeat_count": len(snapshots),
            },
            started=started,
        )


def _heartbeat_interval_seconds(metadata: dict[str, Any]) -> float | None:
    value = metadata.get("model_heartbeat_seconds")
    if value is None:
        return None
    try:
        interval = float(value)
    except (TypeError, ValueError):
        return None
    return interval if interval > 0 else None


def _full_prompt(system_prompt: str, prompt: str) -> str:
    return f"{system_prompt}\n\n{prompt}" if system_prompt else prompt


def _commit_best_effort(conn: DatabaseConnection) -> None:
    try:
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
