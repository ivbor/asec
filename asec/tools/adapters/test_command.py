"""`test_command` tool adapter."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sys
import sqlite3
from pathlib import Path
from typing import Any

from asec.tools.allowlist import is_test_command_allowed, test_command_permanent_denial_reason
from asec.tools.adapters.command_runner import run_command, run_command_async
from asec.runtime.target_runtime import select_target_runtime
from asec.tools.results import ToolExecutionResult


def execute(
    conn: DatabaseConnection,
    request: sqlite3.Row,
    args: dict[str, Any],
    workdir: Path,
    timeout: int,
    *,
    target_runtime_required: bool = False,
) -> ToolExecutionResult:
    command = args.get("command")
    if not isinstance(command, list) or not command:
        raise ValueError("test_command requires command as a non-empty argv list")
    normalized_command = [str(part) for part in command]
    permanent_denial_reason = test_command_permanent_denial_reason(normalized_command)
    if permanent_denial_reason is not None:
        raise ValueError(f"permission denied: {permanent_denial_reason}")
    if not is_test_command_allowed(
        conn,
        command=normalized_command,
        project_id=request["project_id"],
        task_id=request["task_id"],
        working_directory=workdir,
    ):
        raise ValueError("test_command is not in the configured allowlist")
    command = _resolve_python_command(normalized_command, workdir, target_runtime_required)
    environment = _target_runtime_environment(workdir, target_runtime_required)
    command_timeout = _test_command_timeout(normalized_command, args, timeout)
    if environment:
        return run_command(command, workdir, command_timeout, environment)
    return run_command(command, workdir, command_timeout)


async def execute_async(
    conn: DatabaseConnection,
    request: sqlite3.Row,
    args: dict[str, Any],
    workdir: Path,
    timeout: int,
    *,
    target_runtime_required: bool = False,
) -> ToolExecutionResult:
    command = args.get("command")
    if not isinstance(command, list) or not command:
        raise ValueError("test_command requires command as a non-empty argv list")
    normalized_command = [str(part) for part in command]
    permanent_denial_reason = test_command_permanent_denial_reason(normalized_command)
    if permanent_denial_reason is not None:
        raise ValueError(f"permission denied: {permanent_denial_reason}")
    if not is_test_command_allowed(
        conn,
        command=normalized_command,
        project_id=request["project_id"],
        task_id=request["task_id"],
        working_directory=workdir,
    ):
        raise ValueError("test_command is not in the configured allowlist")
    command = _resolve_python_command(normalized_command, workdir, target_runtime_required)
    environment = _target_runtime_environment(workdir, target_runtime_required)
    command_timeout = _test_command_timeout(normalized_command, args, timeout)
    if environment:
        return await run_command_async(command, workdir, command_timeout, environment)
    return await run_command_async(command, workdir, command_timeout)


def _resolve_python_command(command: list[str], workdir: Path, target_runtime_required: bool = False) -> list[str]:
    if Path(command[0]).name == "python":
        if target_runtime_required:
            runtime = select_target_runtime(workdir)
            if not runtime.available or runtime.executable is None:
                raise RuntimeError(f"target runtime unavailable: {runtime.source}")
            return [str(runtime.executable), *command[1:]]
        return [sys.executable, *command[1:]]
    return command


def _target_runtime_environment(workdir: Path, required: bool) -> dict[str, str]:
    if not required:
        return {}
    return select_target_runtime(workdir).environment


def _test_command_timeout(command: list[str], args: dict[str, Any], default: int) -> int | None:
    if "timeout_seconds" in args:
        return _tool_timeout(args, default)
    if _is_full_pytest_command(command):
        return None
    return default


def _tool_timeout(args: dict[str, Any], default: int) -> int:
    if "timeout_seconds" not in args:
        return default
    value = args["timeout_seconds"]
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError("timeout_seconds must be a positive integer")
    return value


def _is_full_pytest_command(command: list[str]) -> bool:
    if not command:
        return False
    executable = Path(command[0]).name
    if executable == "pytest":
        return len(command) == 1
    if executable.startswith("python"):
        return command[1:] == ["-m", "pytest"]
    return False
