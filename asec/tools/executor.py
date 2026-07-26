from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from asec.artifacts import now, write_artifact
from asec.approvals import create_approval
from asec.audit import record_event
from asec.code_intelligence import mark_codebase_path_stale
from asec.config import Config
from asec.locks import acquire_locks, release_locks
from asec.models import ApprovalCreate, ToolRequestCreate
from asec.ownership import normalize_relative, require_owned_path
from asec.permissions import classify_tool
from asec.states import validate_task_tool_execution_readiness
from asec.tools.registry import SUPPORTED_TOOLS
from asec.tools.results import ToolExecutionResult
from asec.tools.schemas import validate_tool_arguments


def create_tool_request(
    conn: sqlite3.Connection,
    config: Config,
    request: ToolRequestCreate,
    *,
    actor: str = "operator",
) -> str:
    request.validate()
    if request.tool_name not in SUPPORTED_TOOLS:
        raise ValueError(f"unsupported tool: {request.tool_name}")
    validate_tool_arguments(request.tool_name, request.arguments)
    decision = classify_tool(request.tool_name, request.arguments)
    lock_keys = _lock_keys(config, request.tool_name, request.arguments, request.working_directory)
    status = "denied" if decision.denied else "waiting_for_approval" if decision.approval_required else "validated"
    approval_status = "denied" if decision.denied else "required" if decision.approval_required else "not_required"
    request_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO tool_requests
            (id, project_id, task_id, requesting_agent, tool_name, arguments, working_directory,
             permission_class, schema_validation_status, lock_keys, approval_status, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            request_id,
            request.project_id,
            request.task_id,
            request.requesting_agent,
            request.tool_name,
            json.dumps(request.arguments, sort_keys=True),
            request.working_directory,
            decision.permission_class,
            "valid",
            json.dumps(lock_keys),
            approval_status,
            status,
            now(),
        ),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="tool.requested",
        target_type="tool_request",
        target_id=request_id,
        metadata={"tool_name": request.tool_name, "permission": decision.permission_class, "status": status},
    )
    if decision.denied:
        record_event(
            conn,
            config,
            actor=actor,
            event_type="tool.denied",
            target_type="tool_request",
            target_id=request_id,
            metadata={
                "tool_name": request.tool_name,
                "permission": decision.permission_class,
                "reason": decision.reason,
            },
        )
    return request_id


def approve_tool_request(conn: sqlite3.Connection, config: Config, request_id: str, *, actor: str = "operator") -> None:
    row = _request(conn, request_id)
    if row["status"] == "denied":
        raise ValueError("denied tool request cannot be approved")
    conn.execute(
        "UPDATE tool_requests SET approval_status = ?, status = ? WHERE id = ?",
        ("approved", "approved", request_id),
    )
    create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="tool_request",
            target_id=request_id,
            project_id=row["project_id"],
            task_id=row["task_id"],
            decision="approved",
            actor=actor,
            reason=f"approved tool request for {row['tool_name']}",
            metadata={
                "tool_name": row["tool_name"],
                "permission_class": row["permission_class"],
            },
        ),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="tool.approved",
        target_type="tool_request",
        target_id=request_id,
        metadata={"tool_name": row["tool_name"]},
    )


def get_tool_request_trace(conn: sqlite3.Connection, request_id: str) -> dict[str, Any]:
    row = _request(conn, request_id)
    result = conn.execute("SELECT * FROM tool_results WHERE tool_request_id = ?", (request_id,)).fetchone()
    approvals = conn.execute(
        """
        SELECT * FROM approvals
        WHERE target_type = 'tool_request' AND target_id = ?
        ORDER BY created_at
        """,
        (request_id,),
    ).fetchall()
    events = conn.execute(
        """
        SELECT * FROM audit_events
        WHERE target_type = 'tool_request' AND target_id = ?
        ORDER BY created_at
        """,
        (request_id,),
    ).fetchall()
    return {
        "request": _tool_request_dict(row),
        "result": _tool_result_dict(result) if result is not None else None,
        "approvals": [_approval_dict(approval) for approval in approvals],
        "events": [_audit_event_dict(event) for event in events],
    }


def list_tool_request_summaries(
    conn: sqlite3.Connection,
    *,
    project_id: str | None = None,
    task_id: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[str] = []
    if project_id is not None:
        clauses.append("tr.project_id = ?")
        params.append(project_id)
    if task_id is not None:
        clauses.append("tr.task_id = ?")
        params.append(task_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""
        SELECT
            tr.*,
            result.exit_code AS result_exit_code,
            result.error_class AS result_error_class,
            result.result_summary AS result_summary,
            result.duration_ms AS result_duration_ms
        FROM tool_requests tr
        LEFT JOIN tool_results result ON result.tool_request_id = tr.id
        {where}
        ORDER BY tr.created_at
        """,
        params,
    ).fetchall()
    return [_tool_request_summary_dict(row) for row in rows]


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
    if lock_keys and not acquire_locks(conn, lock_keys, owner):
        conn.execute("UPDATE tool_requests SET status = ? WHERE id = ?", ("waiting_for_lock", request_id))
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
    started = now()
    conn.execute("UPDATE tool_requests SET status = ?, started_at = ? WHERE id = ?", ("running", started, request_id))
    start = time.monotonic()
    try:
        result = _execute(conn, config, row, arguments, timeout)
        result = _normalize_tool_result(result)
        status = "succeeded" if result.exit_code == 0 else "failed"
    except Exception as exc:
        result = ToolExecutionResult(1, "", str(exc), "tool execution failed", _tool_error_class(exc), 0)
        status = "failed"
    finally:
        release_locks(conn, lock_keys, owner)
    duration = result.duration_ms or int((time.monotonic() - start) * 1000)
    stdout_ref = write_artifact(conn, config, "tool_result", result.stdout, created_by="tool_executor", suffix=".txt")
    stderr_ref = write_artifact(conn, config, "tool_result", result.stderr, created_by="tool_executor", suffix=".txt")
    conn.execute(
        """
        INSERT OR REPLACE INTO tool_results
            (tool_request_id, exit_code, stdout_ref, stderr_ref, result_summary, artifacts,
             error_class, duration_ms, token_usage)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            request_id,
            result.exit_code,
            stdout_ref,
            stderr_ref,
            result.summary,
            json.dumps([stdout_ref, stderr_ref]),
            result.error_class,
            duration,
            None,
        ),
    )
    conn.execute(
        "UPDATE tool_requests SET status = ?, completed_at = ? WHERE id = ?",
        (status, now(), request_id),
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
        _mark_code_intelligence_stale(conn, config, row, arguments)
    return result


def _require_task_tool_execution_ready(conn: sqlite3.Connection, request: sqlite3.Row) -> None:
    if request["tool_name"] not in {"write_file", "edit_file", "test_command"}:
        return
    task_id = request["task_id"]
    if task_id is None:
        return
    allowed_statuses = {"ready", "running", "needs_review"} if request["tool_name"] == "test_command" else None
    validate_task_tool_execution_readiness(conn, task_id, allowed_statuses=allowed_statuses)


def _mark_code_intelligence_stale(
    conn: sqlite3.Connection,
    config: Config,
    request: sqlite3.Row,
    arguments: dict[str, Any],
) -> None:
    path = arguments.get("path")
    if not isinstance(path, str) or not path:
        return
    project_id = request["project_id"] or _task_project_id(conn, request["task_id"])
    if project_id is None:
        return
    mark_codebase_path_stale(
        conn,
        config,
        project_id=project_id,
        path=path,
        actor="tool_executor",
    )


def _task_project_id(conn: sqlite3.Connection, task_id: str | None) -> str | None:
    if task_id is None:
        return None
    row = conn.execute("SELECT project_id FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return row["project_id"] if row is not None else None


def _tool_error_class(exc: Exception) -> str:
    if isinstance(exc, subprocess.TimeoutExpired):
        return "timeout"
    message = str(exc).lower()
    if "owned_paths" in message or "outside project root" in message:
        return "ownership_violation"
    if "not in the phase 0 allowlist" in message or "permission" in message:
        return "permission_denied"
    if isinstance(exc, (KeyError, TypeError, ValueError)):
        return "validation_error"
    return "executor_error"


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


def _lock_keys(config: Config, tool_name: str, args: dict[str, Any], working_directory: str) -> list[str]:
    if tool_name in {"write_file", "edit_file"}:
        path = args.get("path")
        if not isinstance(path, str) or not path:
            return ["workspace:."]
        relative = normalize_relative(config.root, path)
        return [f"path:{relative}"]
    if tool_name != "test_command":
        return []
    workdir = Path(working_directory)
    if not workdir.is_absolute():
        workdir = config.root / workdir
    relative = normalize_relative(config.root, workdir)
    return [f"workspace:{relative}"]


def _request(conn: sqlite3.Connection, request_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM tool_requests WHERE id = ?", (request_id,)).fetchone()
    if row is None:
        raise ValueError(f"tool request not found: {request_id}")
    return row


def _tool_request_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "task_id": row["task_id"],
        "requesting_agent": row["requesting_agent"],
        "tool_name": row["tool_name"],
        "arguments": json.loads(row["arguments"]),
        "working_directory": row["working_directory"],
        "permission_class": row["permission_class"],
        "schema_validation_status": row["schema_validation_status"],
        "lock_keys": json.loads(row["lock_keys"]),
        "approval_status": row["approval_status"],
        "status": row["status"],
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
    }


def _tool_result_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "tool_request_id": row["tool_request_id"],
        "exit_code": row["exit_code"],
        "stdout_ref": row["stdout_ref"],
        "stderr_ref": row["stderr_ref"],
        "result_summary": row["result_summary"],
        "artifacts": json.loads(row["artifacts"]),
        "error_class": row["error_class"],
        "duration_ms": row["duration_ms"],
        "token_usage": json.loads(row["token_usage"]) if row["token_usage"] else None,
    }


def _approval_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "target_type": row["target_type"],
        "target_id": row["target_id"],
        "project_id": row["project_id"],
        "task_id": row["task_id"],
        "decision": row["decision"],
        "actor": row["actor"],
        "reason": row["reason"],
        "metadata": json.loads(row["metadata"]),
        "created_at": row["created_at"],
    }


def _audit_event_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "actor": row["actor"],
        "event_type": row["event_type"],
        "target_type": row["target_type"],
        "target_id": row["target_id"],
        "metadata": json.loads(row["metadata"]),
        "artifact_id": row["artifact_id"],
        "created_at": row["created_at"],
    }


def _tool_request_summary_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "task_id": row["task_id"],
        "requesting_agent": row["requesting_agent"],
        "tool_name": row["tool_name"],
        "permission_class": row["permission_class"],
        "approval_status": row["approval_status"],
        "status": row["status"],
        "lock_keys": json.loads(row["lock_keys"]),
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "result": {
            "exit_code": row["result_exit_code"],
            "error_class": row["result_error_class"],
            "summary": row["result_summary"],
            "duration_ms": row["result_duration_ms"],
        }
        if row["result_exit_code"] is not None
        else None,
    }


def _execute(
    conn: sqlite3.Connection,
    config: Config,
    request: sqlite3.Row,
    args: dict[str, Any],
    timeout: int,
) -> ToolExecutionResult:
    tool_name = request["tool_name"]
    working_directory = request["working_directory"]
    workdir = Path(working_directory)
    if not workdir.is_absolute():
        workdir = config.root / workdir
    normalize_relative(config.root, workdir)
    if tool_name == "dry_run":
        return ToolExecutionResult(0, json.dumps(args, sort_keys=True), "", "dry run validated", None, 0)
    if tool_name == "read_file":
        relative = normalize_relative(config.root, args["path"])
        data = (config.root / relative).read_text(encoding="utf-8")
        return ToolExecutionResult(0, data, "", f"read {relative}", None, 0)
    if tool_name == "list_files":
        relative = normalize_relative(config.root, args.get("path", "."))
        base = config.root / relative
        files = sorted(str(path.relative_to(config.root)) for path in base.rglob("*") if path.is_file())
        return ToolExecutionResult(0, "\n".join(files), "", f"listed {len(files)} files", None, 0)
    if tool_name == "write_file":
        return _write_file(conn, config, request, args)
    if tool_name == "edit_file":
        return _edit_file(conn, config, request, args)
    if tool_name == "git_status":
        return _run_command(["git", *config.git_safe_args, "status", "--short"], config.root, timeout)
    if tool_name == "test_command":
        command = args.get("command")
        if not isinstance(command, list) or not command:
            raise ValueError("test_command requires command as a non-empty argv list")
        normalized_command = [str(part) for part in command]
        if not _is_allowed_test_command(normalized_command):
            raise ValueError("test_command is not in the Phase 0 allowlist")
        return _run_command(_resolve_python_command(normalized_command), workdir, timeout)
    raise ValueError(f"unsupported tool: {tool_name}")


def _write_file(
    conn: sqlite3.Connection,
    config: Config,
    request: sqlite3.Row,
    args: dict[str, Any],
) -> ToolExecutionResult:
    task_id = request["task_id"]
    if not task_id:
        raise ValueError("write_file requires task_id")
    path = args.get("path")
    content = args.get("content")
    if not isinstance(path, str) or not path.strip():
        raise ValueError("write_file requires path")
    if not isinstance(content, str):
        raise ValueError("write_file requires content as string")
    task = conn.execute("SELECT owned_paths FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    owned_paths = json.loads(task["owned_paths"])
    require_owned_path(config.root, path, owned_paths)
    relative = normalize_relative(config.root, path)
    target = config.root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return ToolExecutionResult(0, str(relative), "", f"wrote {relative}", None, 0)


def _edit_file(
    conn: sqlite3.Connection,
    config: Config,
    request: sqlite3.Row,
    args: dict[str, Any],
) -> ToolExecutionResult:
    task_id = request["task_id"]
    if not task_id:
        raise ValueError("edit_file requires task_id")
    path = args.get("path")
    old = args.get("old")
    new = args.get("new")
    if not isinstance(path, str) or not path.strip():
        raise ValueError("edit_file requires path")
    if not isinstance(old, str) or not old:
        raise ValueError("edit_file requires non-empty old text")
    if not isinstance(new, str):
        raise ValueError("edit_file requires new text as string")
    task = conn.execute("SELECT owned_paths FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    owned_paths = json.loads(task["owned_paths"])
    require_owned_path(config.root, path, owned_paths)
    relative = normalize_relative(config.root, path)
    target = config.root / relative
    data = target.read_text(encoding="utf-8")
    matches = data.count(old)
    if matches == 0:
        raise ValueError("edit_file old text was not found")
    if matches > 1:
        raise ValueError("edit_file old text must match exactly once")
    target.write_text(data.replace(old, new, 1), encoding="utf-8")
    return ToolExecutionResult(0, str(relative), "", f"edited {relative}", None, 0)


def _is_allowed_test_command(command: list[str]) -> bool:
    if not command:
        return False
    executable = Path(command[0]).name
    if executable == "pytest":
        return True
    if executable.startswith("python"):
        return len(command) >= 3 and command[1:3] == ["-m", "pytest"]
    return False


def _resolve_python_command(command: list[str]) -> list[str]:
    if Path(command[0]).name == "python":
        return [sys.executable, *command[1:]]
    return command


def _run_command(command: list[str], cwd: Path, timeout: int) -> ToolExecutionResult:
    start = time.monotonic()
    try:
        completed = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        duration = int((time.monotonic() - start) * 1000)
        stdout = _decode_timeout_output(exc.stdout)
        stderr = _decode_timeout_output(exc.stderr)
        return ToolExecutionResult(1, stdout, stderr, "command timed out", "timeout", duration)
    duration = int((time.monotonic() - start) * 1000)
    return ToolExecutionResult(
        completed.returncode,
        completed.stdout,
        completed.stderr,
        "command completed" if completed.returncode == 0 else "command failed",
        "none" if completed.returncode == 0 else "command_failed",
        duration,
    )


def _decode_timeout_output(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value
