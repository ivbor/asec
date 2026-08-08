"""`test_command` tool adapter."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from asec.tools.adapters.command_runner import run_command
from asec.tools.results import ToolExecutionResult


def execute(args: dict[str, Any], workdir: Path, timeout: int) -> ToolExecutionResult:
    command = args.get("command")
    if not isinstance(command, list) or not command:
        raise ValueError("test_command requires command as a non-empty argv list")
    normalized_command = [str(part) for part in command]
    if not _is_allowed_test_command(normalized_command):
        raise ValueError("test_command is not in the configured allowlist")
    return run_command(
        _resolve_python_command(normalized_command),
        workdir,
        _test_command_timeout(normalized_command, args, timeout),
    )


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
