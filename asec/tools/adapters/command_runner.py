"""Shared subprocess runner for command-backed tools."""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
import time
from pathlib import Path

from asec.tools.results import ToolExecutionResult


def run_command(
    command: list[str],
    cwd: Path,
    timeout: int | None,
    env: dict[str, str] | None = None,
) -> ToolExecutionResult:
    start = time.monotonic()
    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            env={**os.environ, **(env or {})},
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        return _missing_dependency_result(exc, start)
    except subprocess.TimeoutExpired as exc:
        duration = int((time.monotonic() - start) * 1000)
        stdout = _decode_timeout_output(exc.stdout)
        stderr = _decode_timeout_output(exc.stderr)
        return ToolExecutionResult(1, stdout, stderr, "command timed out", "timeout", duration)
    duration = int((time.monotonic() - start) * 1000)
    error_class = _command_error_class(completed.returncode, completed.stdout, completed.stderr, cwd)
    return ToolExecutionResult(
        completed.returncode,
        completed.stdout,
        completed.stderr,
        "command completed" if completed.returncode == 0 else _command_summary(error_class),
        error_class,
        duration,
    )


async def run_command_async(
    command: list[str],
    cwd: Path,
    timeout: int | None,
    env: dict[str, str] | None = None,
) -> ToolExecutionResult:
    start = time.monotonic()
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=cwd,
            env={**os.environ, **(env or {})},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        return _missing_dependency_result(exc, start)
    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except TimeoutError:
        process.kill()
        stdout_bytes, stderr_bytes = await process.communicate()
        duration = int((time.monotonic() - start) * 1000)
        return ToolExecutionResult(
            1,
            _decode_timeout_output(stdout_bytes),
            _decode_timeout_output(stderr_bytes),
            "command timed out",
            "timeout",
            duration,
        )
    duration = int((time.monotonic() - start) * 1000)
    stdout = stdout_bytes.decode("utf-8", errors="replace") if stdout_bytes else ""
    stderr = stderr_bytes.decode("utf-8", errors="replace") if stderr_bytes else ""
    error_class = _command_error_class(process.returncode or 0, stdout, stderr, cwd)
    return ToolExecutionResult(
        process.returncode or 0,
        stdout,
        stderr,
        "command completed" if process.returncode == 0 else _command_summary(error_class),
        error_class,
        duration,
    )


def _command_error_class(exit_code: int, stdout: str, stderr: str, cwd: Path) -> str:
    if exit_code == 0:
        return "none"
    if _is_external_dependency_error(stdout, stderr, cwd):
        return "dependency_blocked"
    return "command_failed"


def _is_external_dependency_error(stdout: str, stderr: str, cwd: Path) -> bool:
    """Only classify imports as dependencies when the missing module is not local.

    A repository-layout mistake such as ``No module named 'package.module'``
    must remain a command failure. Treating every import error as an install
    request creates an unproductive capability loop for source packages.
    """
    import_match = re.search(r"no module named ['\"]([^'\"]+)['\"]", f"{stdout}\n{stderr}", re.IGNORECASE)
    if import_match is None:
        return False
    module_name = import_match.group(1).split(".", 1)[0]
    return not (cwd / module_name).exists()


def _command_summary(error_class: str) -> str:
    if error_class == "dependency_blocked":
        return "required command dependency is unavailable"
    return "command failed"


def _missing_dependency_result(exc: FileNotFoundError, start: float) -> ToolExecutionResult:
    duration = int((time.monotonic() - start) * 1000)
    return ToolExecutionResult(
        127,
        "",
        str(exc),
        "required command dependency is unavailable",
        "dependency_blocked",
        duration,
    )


def _decode_timeout_output(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value
