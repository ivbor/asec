from __future__ import annotations

import json
import sqlite3
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

from asec.artifacts import now, write_artifact
from asec.audit import record_event
from asec.config import Config
from asec.models import ToolRequestCreate
from asec.ownership import normalize_relative
from asec.permissions import classify_tool
from asec.tools.registry import SUPPORTED_TOOLS
from asec.tools.results import ToolExecutionResult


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
    decision = classify_tool(request.tool_name, request.arguments)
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
            json.dumps([]),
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
    return request_id


def approve_tool_request(conn: sqlite3.Connection, config: Config, request_id: str, *, actor: str = "operator") -> None:
    row = _request(conn, request_id)
    if row["status"] == "denied":
        raise ValueError("denied tool request cannot be approved")
    conn.execute(
        "UPDATE tool_requests SET approval_status = ?, status = ? WHERE id = ?",
        ("approved", "approved", request_id),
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


def run_tool_request(conn: sqlite3.Connection, config: Config, request_id: str, *, timeout: int = 30) -> ToolExecutionResult:
    row = _request(conn, request_id)
    if row["status"] == "denied":
        raise ValueError("tool request is denied")
    if row["approval_status"] == "required":
        raise ValueError("tool request requires approval before execution")
    arguments = json.loads(row["arguments"])
    started = now()
    conn.execute("UPDATE tool_requests SET status = ?, started_at = ? WHERE id = ?", ("running", started, request_id))
    start = time.monotonic()
    try:
        result = _execute(config, row["tool_name"], arguments, row["working_directory"], timeout)
        status = "succeeded" if result.exit_code == 0 else "failed"
    except Exception as exc:
        result = ToolExecutionResult(1, "", str(exc), "tool execution failed", exc.__class__.__name__, 0)
        status = "failed"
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
    return result


def _request(conn: sqlite3.Connection, request_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM tool_requests WHERE id = ?", (request_id,)).fetchone()
    if row is None:
        raise ValueError(f"tool request not found: {request_id}")
    return row


def _execute(config: Config, tool_name: str, args: dict[str, Any], working_directory: str, timeout: int) -> ToolExecutionResult:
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
    if tool_name == "git_status":
        return _run_command(["git", *config.git_safe_args, "status", "--short"], config.root, timeout)
    if tool_name == "test_command":
        command = args.get("command")
        if not isinstance(command, list) or not command:
            raise ValueError("test_command requires command as a non-empty argv list")
        if not _is_allowed_test_command([str(part) for part in command]):
            raise ValueError("test_command is not in the Phase 0 allowlist")
        return _run_command([str(part) for part in command], workdir, timeout)
    raise ValueError(f"unsupported tool: {tool_name}")


def _is_allowed_test_command(command: list[str]) -> bool:
    if not command:
        return False
    executable = Path(command[0]).name
    if executable == "pytest":
        return True
    if executable.startswith("python"):
        return len(command) >= 3 and command[1:3] == ["-m", "pytest"]
    return False


def _run_command(command: list[str], cwd: Path, timeout: int) -> ToolExecutionResult:
    start = time.monotonic()
    completed = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
    duration = int((time.monotonic() - start) * 1000)
    return ToolExecutionResult(
        completed.returncode,
        completed.stdout,
        completed.stderr,
        "command completed" if completed.returncode == 0 else "command failed",
        None if completed.returncode == 0 else "CommandFailed",
        duration,
    )
