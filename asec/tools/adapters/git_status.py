"""`git_status` tool adapter."""

from __future__ import annotations

from asec.runtime.config import Config
from asec.tools.adapters.command_runner import run_command
from asec.tools.results import ToolExecutionResult


def execute(config: Config, timeout: int) -> ToolExecutionResult:
    return run_command(["git", *config.git_safe_args, "status", "--short"], config.root, timeout)
