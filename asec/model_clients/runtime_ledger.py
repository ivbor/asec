from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
from typing import Any

from asec.model_clients.base import ModelClient, ModelRequest, ModelResponse
from asec.monitoring.artifacts import now
from asec.monitoring.runtime_logs import RuntimeLogCreate, record_runtime_log
from asec.runtime.config import Config
from asec.storage.db import connection_scope
from asec.storage.types import DatabaseConnection
from asec.tracing import TraceContext, TraceEventCreate, record_trace_event


async def complete_model_with_runtime_ledger(
    conn: DatabaseConnection,
    config: Config,
    client: ModelClient,
    request: ModelRequest,
    *,
    context: TraceContext,
    actor: str,
    role: str,
    operation: str,
    source: str,
    fallback_model: str,
    metadata: dict[str, Any] | None = None,
    heartbeat_seconds: float | None = None,
) -> ModelResponse:
    call_metadata = {
        "role": role,
        "operation": operation,
        **(metadata or {}),
        **model_request_debug_metadata(request),
        "model_tier": request.metadata.get("model_tier"),
        "reasoning_effort": request.metadata.get("reasoning_effort"),
        "selected_model": request.metadata.get("selected_model"),
    }
    record_model_call_runtime_log(
        config,
        context=context,
        role=role,
        action_type=f"{operation}_requested",
        status="requested",
        summary=f"{role} model invocation requested for {operation}",
        actor=actor,
        metadata=call_metadata,
    )
    record_model_call_runtime_log(
        config,
        context=context,
        role=role,
        action_type=f"{operation}_started",
        status="started",
        summary=f"{role} model invocation started for {operation}",
        actor=actor,
        metadata=call_metadata,
    )
    started = time.monotonic()
    heartbeat_state: dict[str, Any] = {"count": 0, "last_elapsed_seconds": None, "last_at_monotonic": None}
    heartbeat_task = _start_model_heartbeat(
        conn,
        config=config,
        context=context,
        actor=actor,
        role=role,
        operation=operation,
        source=source,
        metadata=call_metadata,
        started=started,
        heartbeat_seconds=heartbeat_seconds,
        heartbeat_state=heartbeat_state,
    )
    try:
        response = await client.complete(request)
    except Exception as exc:
        response = ModelResponse(
            content="",
            exit_code=1,
            stderr=f"{type(exc).__name__}: {exc}",
            model=fallback_model,
        )
    except BaseException as exc:
        interrupted_metadata = {
            **call_metadata,
            **interruption_debug_metadata(
                exc,
                started=started,
                heartbeat_state=heartbeat_state,
                result_persisted=False,
                recommended_recovery_action="retry_model_invocation",
            ),
        }
        _record_model_trace_event(
            conn,
            "execution.snapshot",
            context=context,
            actor=actor,
            source=source,
            summary=f"{role} model invocation interrupted for {operation}",
            status="interrupted",
            metadata=interrupted_metadata,
        )
        record_model_call_runtime_log(
            config,
            context=context,
            role=role,
            action_type=f"{operation}_interrupted",
            status="interrupted",
            summary=f"{role} model invocation interrupted for {operation}",
            actor=actor,
            metadata=interrupted_metadata,
            started=started,
            payload=recovery_payload_from_metadata(interrupted_metadata),
        )
        raise
    finally:
        if heartbeat_task is not None:
            heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass

    record_model_call_runtime_log(
        config,
        context=context,
        role=role,
        action_type=f"{operation}_finished",
        status="finished" if response.exit_code == 0 else "failed",
        summary=f"{role} model invocation finished for {operation}",
        actor=actor,
        metadata={**call_metadata, "exit_code": response.exit_code},
        started=started,
    )
    _record_model_trace_event(
        conn,
        "model.invocation.requested",
        context=context,
        actor=actor,
        source=source,
        summary=f"{role} model invocation requested for {operation}",
        status="requested",
        metadata=call_metadata,
    )
    _record_model_trace_event(
        conn,
        "model.invocation.started",
        context=context,
        actor=actor,
        source=source,
        summary=f"{role} model invocation started for {operation}",
        status="started",
        metadata=call_metadata,
    )
    return response


def record_model_call_runtime_log(
    config: Config,
    *,
    context: TraceContext,
    role: str,
    action_type: str,
    status: str,
    summary: str,
    actor: str,
    metadata: dict[str, Any],
    started: float | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    """Best-effort committed model-call ledger entry.

    Trace rows written on the orchestration connection can remain invisible
    while a long model call is in flight. Runtime logs written through a fresh
    connection make start/heartbeat/interruption state visible to operators.
    """

    duration_ms = None
    if started is not None:
        duration_ms = max(0, round((time.monotonic() - started) * 1000))
    _append_model_call_jsonl(
        config,
        context=context,
        role=role,
        action_type=action_type,
        status=status,
        summary=summary,
        actor=actor,
        metadata=metadata,
        payload=payload,
        duration_ms=duration_ms,
    )
    try:
        with connection_scope(config) as ledger_conn:
            if config.database.active_backend == "sqlite":
                ledger_conn.execute("PRAGMA busy_timeout = 50")
            record_runtime_log(
                ledger_conn,
                config,
                RuntimeLogCreate(
                    log_type="model_call",
                    action_type=action_type,
                    status=status,
                    summary=summary,
                    project_id=context.project_id,
                    task_id=context.task_id,
                    run_id=context.worker_run_id,
                    target_type="model_invocation_result",
                    target_id=context.model_invocation_id,
                    arguments_summary={
                        "role": role,
                        "model_tier": metadata.get("model_tier"),
                        "selected_model": metadata.get("selected_model"),
                        "operation": metadata.get("operation"),
                        "tool_round": metadata.get("tool_round"),
                    },
                    payload=payload,
                    metadata={key: value for key, value in metadata.items() if value is not None},
                    duration_ms=duration_ms,
                ),
                actor=actor,
            )
            ledger_conn.commit()
    except Exception:
        # Observability must never break execution or mask the original error.
        return


def model_request_debug_metadata(request: ModelRequest) -> dict[str, Any]:
    full_prompt = f"{request.system_prompt or ''}\n\n{request.prompt}"
    metadata: dict[str, Any] = {
        "working_directory": request.working_directory,
        "request_model": request.model,
        "request_reasoning_effort": request.reasoning_effort,
        "system_prompt_chars": len(request.system_prompt or ""),
        "prompt_chars": len(request.prompt or ""),
        "prompt_sha256": hashlib.sha256(full_prompt.encode("utf-8", errors="replace")).hexdigest(),
        "image_count": len(request.images or []),
    }
    for key in ("task_id", "task_title", "task_description_summary", "fixture", "model_timeout_seconds"):
        value = request.metadata.get(key)
        if value is not None:
            metadata[key] = value
    return metadata


def interruption_debug_metadata(
    exc: BaseException,
    *,
    started: float,
    heartbeat_state: dict[str, Any] | None = None,
    result_persisted: bool,
    recommended_recovery_action: str,
) -> dict[str, Any]:
    now_monotonic = time.monotonic()
    heartbeat_state = heartbeat_state or {}
    last_at = heartbeat_state.get("last_at_monotonic")
    last_heartbeat_age = None
    if isinstance(last_at, int | float):
        last_heartbeat_age = round(now_monotonic - float(last_at), 3)
    return {
        "execution_phase": "model_call",
        "model_elapsed_seconds": round(now_monotonic - started, 3),
        "interruption_class": type(exc).__name__,
        "interruption_module": type(exc).__module__,
        "interruption_message": _truncate(str(exc), 1000),
        "heartbeat_count": int(heartbeat_state.get("count") or 0),
        "last_heartbeat_elapsed_seconds": heartbeat_state.get("last_elapsed_seconds"),
        "last_heartbeat_age_seconds": last_heartbeat_age,
        "result_persisted": result_persisted,
        "recommended_recovery_action": recommended_recovery_action,
        "recovery_scope": "model_invocation",
        "retryable": True,
    }


def recovery_payload_from_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    keys = [
        "interruption_class",
        "interruption_module",
        "interruption_message",
        "model_elapsed_seconds",
        "heartbeat_count",
        "last_heartbeat_elapsed_seconds",
        "last_heartbeat_age_seconds",
        "result_persisted",
        "recommended_recovery_action",
        "recovery_scope",
        "retryable",
        "working_directory",
        "request_model",
        "selected_model",
        "model_tier",
        "reasoning_effort",
        "operation",
        "prompt_sha256",
        "prompt_chars",
        "system_prompt_chars",
    ]
    return {key: metadata.get(key) for key in keys if metadata.get(key) is not None}


def _truncate(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[: limit - 3] + "..."


def _append_model_call_jsonl(
    config: Config,
    *,
    context: TraceContext,
    role: str,
    action_type: str,
    status: str,
    summary: str,
    actor: str,
    metadata: dict[str, Any],
    payload: dict[str, Any] | None,
    duration_ms: int | None,
) -> None:
    try:
        config.state_dir.mkdir(parents=True, exist_ok=True)
        path = config.state_dir / "model_call_ledger.jsonl"
        entry = {
            "created_at": now(),
            "role": role,
            "action_type": action_type,
            "status": status,
            "summary": summary,
            "actor": actor,
            "project_id": context.project_id,
            "task_id": context.task_id,
            "worker_run_id": context.worker_run_id,
            "worker_team_id": context.worker_team_id,
            "worker_team_task_id": context.worker_team_task_id,
            "model_invocation_id": context.model_invocation_id,
            "metadata": {key: value for key, value in metadata.items() if value is not None},
            "payload": payload or {},
            "duration_ms": duration_ms,
        }
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")
    except Exception:
        return


def model_heartbeat_interval_seconds(value: float | str | None = None) -> float | None:
    if value is None:
        value = os.environ.get("ASEC_MODEL_HEARTBEAT_SECONDS") or os.environ.get("ASEC_LIVE_MODEL_HEARTBEAT_SECONDS")
    if value is None:
        return None
    try:
        interval = float(value)
    except (TypeError, ValueError):
        return None
    return interval if interval > 0 else None


def _record_model_trace_event(
    conn: DatabaseConnection,
    event_type: str,
    *,
    context: TraceContext,
    actor: str,
    source: str,
    summary: str,
    status: str,
    metadata: dict[str, Any],
) -> None:
    try:
        record_trace_event(
            conn,
            TraceEventCreate(
                event_type=event_type,
                actor=actor,
                source=source,
                summary=summary,
                context=context,
                target_type="model_invocation_result",
                target_id=context.model_invocation_id,
                status=status,
                metadata={key: value for key, value in metadata.items() if value is not None},
            ),
        )
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return


def _start_model_heartbeat(
    conn: DatabaseConnection,
    *,
    config: Config,
    context: TraceContext,
    actor: str,
    role: str,
    operation: str,
    source: str,
    metadata: dict[str, Any],
    started: float,
    heartbeat_seconds: float | None,
    heartbeat_state: dict[str, Any],
) -> asyncio.Task[None] | None:
    interval = model_heartbeat_interval_seconds(heartbeat_seconds)
    if interval is None:
        return None
    return asyncio.create_task(
        _model_heartbeat_loop(
            conn,
            config=config,
            context=context,
            actor=actor,
            role=role,
            operation=operation,
            source=source,
            metadata=metadata,
            started=started,
            interval=interval,
            heartbeat_state=heartbeat_state,
        )
    )


async def _model_heartbeat_loop(
    conn: DatabaseConnection,
    *,
    config: Config,
    context: TraceContext,
    actor: str,
    role: str,
    operation: str,
    source: str,
    metadata: dict[str, Any],
    started: float,
    interval: float,
    heartbeat_state: dict[str, Any],
) -> None:
    while True:
        await asyncio.sleep(interval)
        elapsed = round(time.monotonic() - started, 3)
        heartbeat_state["count"] = int(heartbeat_state.get("count") or 0) + 1
        heartbeat_state["last_elapsed_seconds"] = elapsed
        heartbeat_state["last_at_monotonic"] = time.monotonic()
        heartbeat_metadata = {
            **metadata,
            "execution_phase": "model_call",
            "model_elapsed_seconds": elapsed,
            "model_heartbeat_seconds": interval,
            "heartbeat_count": heartbeat_state["count"],
        }
        record_model_call_runtime_log(
            config,
            context=context,
            role=role,
            action_type=f"{operation}_heartbeat",
            status="running",
            summary=f"{role} model invocation still running for {operation}",
            actor=actor,
            metadata=heartbeat_metadata,
            started=started,
        )
