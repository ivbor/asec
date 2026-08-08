"""`read_file` tool adapter."""

from __future__ import annotations

from typing import Any

from asec.control.ownership import normalize_relative
from asec.runtime.config import Config
from asec.tools.results import ToolExecutionResult


def execute(config: Config, args: dict[str, Any]) -> ToolExecutionResult:
    relative = normalize_relative(config.root, args["path"])
    target = config.root / relative
    if not target.exists():
        return ToolExecutionResult(
            1,
            "",
            f"file not found: {relative}",
            f"file not found: {relative}",
            "file_not_found",
            0,
        )
    data = target.read_text(encoding="utf-8")
    start_line = args.get("start_line")
    end_line = args.get("end_line")
    if start_line is not None or end_line is not None:
        data = _slice_text_lines(data, start_line=start_line, end_line=end_line)
        if start_line is None:
            return ToolExecutionResult(0, data, "", f"read {relative} through line {end_line}", None, 0)
        if end_line is None:
            return ToolExecutionResult(0, data, "", f"read {relative} from line {start_line}", None, 0)
        return ToolExecutionResult(0, data, "", f"read {relative} lines {start_line}-{end_line}", None, 0)
    return ToolExecutionResult(0, data, "", f"read {relative}", None, 0)


def _slice_text_lines(data: str, *, start_line: int | None, end_line: int | None) -> str:
    lines = data.splitlines(keepends=True)
    start_index = 0 if start_line is None else start_line - 1
    end_index = None if end_line is None else end_line
    return "".join(lines[start_index:end_index])
