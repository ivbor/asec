"""Shared subprocess runner for command-backed tools."""

from __future__ import annotations

import asyncio
import subprocess
import time
from pathlib import Path

from asec.tools.results import ToolExecutionResult


def run_command(command: list[str], cwd: Path, timeout: int | None) -> ToolExecutionResult:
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


async def run_command_async(command: list[str], cwd: Path, timeout: int | None) -> ToolExecutionResult:
    start = time.monotonic()
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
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
    return ToolExecutionResult(
        process.returncode or 0,
        stdout,
        stderr,
        "command completed" if process.returncode == 0 else "command failed",
        "none" if process.returncode == 0 else "command_failed",
        duration,
    )


def _decode_timeout_output(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value
