"""Trace and runtime-log helpers for supervised tool execution."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from typing import Any

from asec.monitoring.runtime_logs import RuntimeLogCreate, record_runtime_log, summarize_arguments
from asec.runtime.config import Config
from asec.tools.models import ToolRequestCreate
from asec.tools.results import ToolExecutionResult
from asec.tracing import TraceContext, TraceEventCreate, record_trace_event


def record_tool_request_runtime_log(
    conn: DatabaseConnection,
    config: Config,
    request: ToolRequestCreate,
    *,
    request_id: str,
    decision: Any,
    lock_keys: list[str],
    approval_status: str,
    status: str,
    actor: str,
) -> None:
    record_runtime_log(
        conn,
        config,
        RuntimeLogCreate(
            project_id=request.project_id,
            task_id=request.task_id,
            log_type="tool_request",
            node_name=request.requesting_agent,
            action_type="tool.request",
            target_type="tool_request",
            target_id=request_id,
            status=status,
            summary=f"{request.tool_name} request {status}",
            arguments_summary=summarize_arguments(request.arguments),
            payload={
                "tool_name": request.tool_name,
                "arguments": request.arguments,
                "working_directory": request.working_directory,
                "permission_class": decision.permission_class,
                "approval_status": approval_status,
                "status": status,
                "reason": decision.reason,
                "lock_keys": lock_keys,
            },
            metadata={"permission_class": decision.permission_class},
        ),
        actor=actor,
    )


def record_permission_decision_trace(
    conn: DatabaseConnection,
    request: ToolRequestCreate,
    *,
    request_id: str,
    decision: Any,
    lock_keys: list[str],
    approval_status: str,
    status: str,
    actor: str,
) -> None:
    record_trace_event(
        conn,
        TraceEventCreate(
            event_type="permission.decision.recorded",
            actor=actor,
            source="permission.tool_classifier",
            summary=f"Tool request classified as {decision.permission_class}",
            context=TraceContext(project_id=request.project_id, task_id=request.task_id),
            target_type="tool_request",
            target_id=request_id,
            status=status,
            metadata={
                "tool_name": request.tool_name,
                "permission_class": decision.permission_class,
                "approval_required": decision.approval_required,
                "denied": decision.denied,
                "reason": decision.reason,
                "approval_status": approval_status,
                "arguments_summary": summarize_arguments(request.arguments),
                "lock_keys": lock_keys,
            },
        ),
    )


def tool_execution_trace_metadata(
    request: sqlite3.Row,
    arguments: dict[str, Any],
    *,
    lock_keys: list[str],
    timeout: int,
) -> dict[str, Any]:
    return {
        "tool_name": request["tool_name"],
        "permission_class": request["permission_class"],
        "working_directory": request["working_directory"],
        "arguments_summary": summarize_arguments(arguments),
        "lock_keys": lock_keys,
        "timeout_seconds": timeout,
    }


def record_tool_execution_trace_event(
    conn: DatabaseConnection,
    event_type: str,
    *,
    context: TraceContext,
    summary: str,
    status: str,
    metadata: dict[str, Any],
) -> None:
    record_trace_event(
        conn,
        TraceEventCreate(
            event_type=event_type,
            actor="tool_executor",
            source="tool.executor",
            summary=summary,
            context=context,
            target_type="tool_request",
            target_id=context.tool_execution_id,
            status=status,
            metadata={key: value for key, value in metadata.items() if value is not None},
        ),
    )


def record_tool_execution_runtime_log(
    conn: DatabaseConnection,
    config: Config,
    request: sqlite3.Row,
    *,
    request_id: str,
    arguments: dict[str, Any],
    result: ToolExecutionResult,
    status: str,
    stdout_ref: str,
    stderr_ref: str,
    started_at: str,
    completed_at: str,
    duration_ms: int,
) -> None:
    record_runtime_log(
        conn,
        config,
        RuntimeLogCreate(
            project_id=request["project_id"],
            task_id=request["task_id"],
            run_id=request_id,
            log_type="tool_execution",
            node_name="tool_executor",
            action_type="tool.execute",
            target_type="tool_request",
            target_id=request_id,
            status=status,
            summary=result.summary,
            arguments_summary=summarize_arguments(arguments),
            payload={
                "tool_name": request["tool_name"],
                "arguments": arguments,
                "working_directory": request["working_directory"],
                "exit_code": result.exit_code,
                "error_class": result.error_class,
                "stdout_ref": stdout_ref,
                "stderr_ref": stderr_ref,
                "summary": result.summary,
                "duration_ms": duration_ms,
            },
            metadata={"tool_name": request["tool_name"], "permission_class": request["permission_class"]},
            started_at=started_at,
            completed_at=completed_at,
            duration_ms=duration_ms,
        ),
        actor="tool_executor",
    )
