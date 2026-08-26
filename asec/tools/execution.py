"""Dispatch built-in tools admitted by the supervised lifecycle.

`asec.tools.executor` owns request lifecycle, approvals, locks, persistence,
and trace records. This module stays thin: it validates the working directory,
routes each supported tool to its dedicated adapter module, and exposes helper
policy used by request creation and result classification.
"""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
import subprocess
from pathlib import Path
from typing import Any

from asec.code_intelligence import mark_codebase_path_stale
from asec.control.ownership import normalize_relative
from asec.runtime.config import Config
from asec.tools.adapters import (
    code_intelligence_query,
    dry_run,
    edit_file,
    git_status,
    list_files,
    read_file,
    test_command,
    write_file,
)
from asec.tools.results import ToolExecutionResult
from asec.tools.storage.repositories import tools as tool_repo


def execute_tool(
    conn: DatabaseConnection,
    config: Config,
    request: sqlite3.Row,
    args: dict[str, Any],
    timeout: int,
    *,
    target_runtime_required: bool = False,
) -> ToolExecutionResult:
    tool_name = request["tool_name"]
    workdir = _resolve_workdir(config, request["working_directory"])
    if tool_name == "dry_run":
        return dry_run.execute(args)
    if tool_name == "read_file":
        return read_file.execute(config, args)
    if tool_name == "list_files":
        return list_files.execute(config, args)
    if tool_name == "code_intelligence_query":
        return code_intelligence_query.execute(conn, config, request, args)
    if tool_name == "write_file":
        return write_file.execute(conn, config, request, args)
    if tool_name == "edit_file":
        return edit_file.execute(conn, config, request, args)
    if tool_name == "git_status":
        return git_status.execute(config, timeout)
    if tool_name == "test_command":
        return test_command.execute(
            conn,
            request,
            args,
            workdir,
            timeout,
            target_runtime_required=target_runtime_required,
        )
    raise ValueError(f"unsupported tool: {tool_name}")


async def execute_tool_async(
    conn: DatabaseConnection,
    config: Config,
    request: sqlite3.Row,
    args: dict[str, Any],
    timeout: int,
    *,
    target_runtime_required: bool = False,
) -> ToolExecutionResult:
    """Async adapter for tool execution.

    This is intentionally limited to tool execution, not the full persisted tool
    lifecycle. The lifecycle still owns locks, state transitions, artifacts, and
    DB writes. Command-backed tools use native async subprocesses; fast in-process
    tools reuse the sync adapter until the dispatcher migration reaches DB
    connection ownership.
    """

    tool_name = request["tool_name"]
    workdir = _resolve_workdir(config, request["working_directory"])
    if tool_name == "git_status":
        return await git_status.execute_async(config, timeout)
    if tool_name == "test_command":
        return await test_command.execute_async(
            conn,
            request,
            args,
            workdir,
            timeout,
            target_runtime_required=target_runtime_required,
        )
    return execute_tool(
        conn,
        config,
        request,
        args,
        timeout,
        target_runtime_required=target_runtime_required,
    )


def lock_keys(config: Config, tool_name: str, args: dict[str, Any], working_directory: str) -> list[str]:
    if tool_name in {"write_file", "edit_file"}:
        path = args.get("path")
        if not isinstance(path, str) or not path:
            return ["workspace:."]
        relative = normalize_relative(config.root, path)
        return [f"path:{relative}"]
    if tool_name != "test_command":
        return []
    relative = normalize_relative(config.root, _resolve_workdir(config, working_directory))
    return [f"workspace:{relative}"]


def tool_error_class(exc: Exception) -> str:
    if isinstance(exc, subprocess.TimeoutExpired):
        return "timeout"
    message = str(exc).lower()
    if "owned_paths" in message or "outside project root" in message:
        return "ownership_violation"
    if "target runtime unavailable" in message:
        return "dependency_blocked"
    if "not in the configured allowlist" in message:
        return "permission_denied"
    if "not in the phase 0 allowlist" in message or "permission" in message:
        return "permission_denied"
    if isinstance(exc, (KeyError, TypeError, ValueError)):
        return "validation_error"
    return "executor_error"


def mark_written_path_stale(
    conn: DatabaseConnection,
    config: Config,
    path_config: Config,
    request: sqlite3.Row,
    arguments: dict[str, Any],
) -> None:
    path = arguments.get("path")
    if not isinstance(path, str) or not path:
        return
    project_id = request["project_id"] or _task_project_id(conn, request["task_id"])
    if project_id is None:
        return
    absolute_path = Path(path)
    if not absolute_path.is_absolute():
        absolute_path = path_config.root / absolute_path
    mark_codebase_path_stale(
        conn,
        config,
        project_id=project_id,
        path=str(absolute_path),
        actor="tool_executor",
    )


def _resolve_workdir(config: Config, working_directory: str) -> Path:
    workdir = Path(working_directory)
    if not workdir.is_absolute():
        workdir = config.root / workdir
    normalize_relative(config.root, workdir)
    return workdir


def _task_project_id(conn: DatabaseConnection, task_id: str | None) -> str | None:
    if task_id is None:
        return None
    row = tool_repo.get_task_project(conn, task_id)
    return row["project_id"] if row is not None else None
