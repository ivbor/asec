from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ToolExecutionResult:
    exit_code: int
    stdout: str
    stderr: str
    summary: str
    error_class: str | None
    duration_ms: int

