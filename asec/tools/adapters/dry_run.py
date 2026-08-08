"""`dry_run` tool adapter."""

from __future__ import annotations

import json
from typing import Any

from asec.tools.results import ToolExecutionResult


def execute(args: dict[str, Any]) -> ToolExecutionResult:
    return ToolExecutionResult(0, json.dumps(args, sort_keys=True), "", "dry run validated", None, 0)
