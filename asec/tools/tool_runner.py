"""Tool execution lifecycle service."""

from __future__ import annotations

import json
import sqlite3
import time

from asec.control.states import validate_task_tool_execution_readiness
from asec.monitoring.artifacts import now, write_artifact
from asec.monitoring.audit import record_event
from asec.runtime.config import Config
from asec.tools.execution import execute_tool, mark_written_path_stale, tool_error_class
from asec.tools.locks import acquire_locks, release_locks
from asec.tools.results import ToolExecutionResult
from asec.tools.storage.repositories import tools as tool_repo
from asec.tools.telemetry import (
    record_tool_execution_runtime_log,
    record_tool_execution_trace_event,
    tool_execution_trace_metadata,
)
from asec.tracing import TraceContext


def run_tool_request(conn: sqlite3.Connection, config: Config, request_id: str, *, timeout: int = 30) -> ToolExecutionResult:
    row = _request(conn, request_id)
    if row["status"] == "denied":
        raise ValueError("tool request is denied")
    if row["approval_status"] == "required":
        raise ValueError("tool request requires approval before execution")
    _require_task_tool_execution_ready(conn, row)
    arguments = json.loads(row["arguments"])
    lock_keys = json.loads(row["lock_keys"])
    owner = f"tool_request:{request_id}"
    trace_context = TraceContext(project_id=row["project_id"], task_id=row["task_id"]).with_tool_execution(request_id)
    if lock_keys and not acquire_locks(
        conn,
        lock_keys,
        owner,
        trace_context=trace_context,
        actor="tool_executor",
        source="tool.executor",
    ):
        tool_repo.set_tool_request_waiting_for_lock(conn, request_id)
        record_event(
            conn,
            config,
            actor="tool_executor",
            event_type="tool.waiting_for_lock",
            target_type="tool_request",
            target_id=request_id,
            metadata={
                "tool_name": row["tool_name"],
                "lock_keys": lock_keys,
                "owner": owner,
            },
        )
        raise ValueError("tool request is waiting for lock")
    trace_metadata = tool_execution_trace_metadata(
        row,
        arguments,
        lock_keys=lock_keys,
        timeout=timeout,
    )
    started = now()
    tool_repo.mark_tool_request_running(conn, request_id=request_id, started_at=started)
    record_tool_execution_trace_event(
        conn,
        "tool.execution.started",
        context=trace_context,
        summary=f"Tool execution started for {row['tool_name']}",
        status="started",
        metadata=trace_metadata,
    )
    start = time.monotonic()
    try:
        result = execute_tool(conn, config, row, arguments, timeout)
        result = _normalize_tool_result(result)
        status = "succeeded" if result.exit_code == 0 else "failed"
    except Exception as exc:
        result = ToolExecutionResult(1, "", str(exc), "tool execution failed", tool_error_class(exc), 0)
        status = "failed"
    finally:
        release_locks(conn, lock_keys, owner, trace_context=trace_context, actor="tool_executor", source="tool.executor")
    duration = result.duration_ms or int((time.monotonic() - start) * 1000)
    stdout_ref = write_artifact(conn, config, "tool_result", result.stdout, created_by="tool_executor", suffix=".txt")
    stderr_ref = write_artifact(conn, config, "tool_result", result.stderr, created_by="tool_executor", suffix=".txt")
    completed = now()
    tool_repo.replace_tool_result(
        conn,
        request_id=request_id,
        exit_code=result.exit_code,
        stdout_ref=stdout_ref,
        stderr_ref=stderr_ref,
        result_summary=result.summary,
        artifacts_json=json.dumps([stdout_ref, stderr_ref]),
        error_class=result.error_class,
        duration_ms=duration,
        token_usage_json=None,
    )
    tool_repo.mark_tool_request_completed(conn, request_id=request_id, status=status, completed_at=completed)
    record_tool_execution_trace_event(
        conn,
        "tool.execution.finished" if status == "succeeded" else "tool.execution.failed",
        context=trace_context,
        summary=result.summary,
        status=status,
        metadata={
            **trace_metadata,
            "exit_code": result.exit_code,
            "error_class": result.error_class,
            "duration_ms": duration,
            "stdout_ref": stdout_ref,
            "stderr_ref": stderr_ref,
        },
    )
    record_event(
        conn,
        config,
        actor="tool_executor",
        event_type="tool.executed",
        target_type="tool_request",
        target_id=request_id,
        metadata={"status": status, "exit_code": result.exit_code},
    )
    if status == "failed":
        record_event(
            conn,
            config,
            actor="tool_executor",
            event_type="tool.failed",
            target_type="tool_request",
            target_id=request_id,
            metadata={
                "tool_name": row["tool_name"],
                "exit_code": result.exit_code,
                "error_class": result.error_class,
                "summary": result.summary,
                "stdout_ref": stdout_ref,
                "stderr_ref": stderr_ref,
            },
        )
    elif row["tool_name"] in {"write_file", "edit_file"}:
        mark_written_path_stale(conn, config, row, arguments)
    record_tool_execution_runtime_log(
        conn,
        config,
        row,
        request_id=request_id,
        arguments=arguments,
        result=result,
        status=status,
        stdout_ref=stdout_ref,
        stderr_ref=stderr_ref,
        started_at=started,
        completed_at=completed,
        duration_ms=duration,
    )
    return result


def _require_task_tool_execution_ready(conn: sqlite3.Connection, request: sqlite3.Row) -> None:
    if request["tool_name"] not in {"write_file", "edit_file", "test_command"}:
        return
    task_id = request["task_id"]
    if task_id is None:
        return
    allowed_statuses = {"ready", "running", "needs_review"} if request["tool_name"] == "test_command" else None
    validate_task_tool_execution_readiness(conn, task_id, allowed_statuses=allowed_statuses)


def _normalize_tool_result(result: ToolExecutionResult) -> ToolExecutionResult:
    if result.error_class is not None:
        return result
    error_class = "none" if result.exit_code == 0 else "executor_error"
    return ToolExecutionResult(
        result.exit_code,
        result.stdout,
        result.stderr,
        result.summary,
        error_class,
        result.duration_ms,
    )


def _request(conn: sqlite3.Connection, request_id: str) -> sqlite3.Row:
    row = tool_repo.get_tool_request(conn, request_id)
    if row is None:
        raise ValueError(f"tool request not found: {request_id}")
    return row
