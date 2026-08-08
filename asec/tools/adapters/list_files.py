"""`list_files` tool adapter."""

from __future__ import annotations

from typing import Any

from asec.control.ownership import normalize_relative
from asec.runtime.config import Config
from asec.tools.results import ToolExecutionResult


IGNORED_LIST_DIRS = {
    ".asec",
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "htmlcov",
}
DEFAULT_LIST_LIMIT = 500


def execute(config: Config, args: dict[str, Any]) -> ToolExecutionResult:
    relative = normalize_relative(config.root, args.get("path", "."))
    base = config.root / relative
    files = sorted(
        str(path.relative_to(config.root))
        for path in base.rglob("*")
        if path.is_file() and not _is_ignored(path.relative_to(config.root))
    )
    visible = files[:DEFAULT_LIST_LIMIT]
    output = "\n".join(visible)
    if len(files) > DEFAULT_LIST_LIMIT:
        output = f"{output}\n[truncated: showing {DEFAULT_LIST_LIMIT} of {len(files)} files]"
    return ToolExecutionResult(0, output, "", f"listed {len(visible)} of {len(files)} files", None, 0)


def _is_ignored(relative_path) -> bool:
    return any(part in IGNORED_LIST_DIRS or part.endswith(".egg-info") for part in relative_path.parts)
