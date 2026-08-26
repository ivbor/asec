"""`edit_file` tool adapter."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from typing import Any

from asec.control.ownership import normalize_relative, require_owned_path
from asec.runtime.config import Config
from asec.tools.results import ToolExecutionResult
from asec.tools.storage.repositories import tools as tool_repo
from asec.worker.path_expansions import effective_owned_paths


def execute(
    conn: DatabaseConnection,
    config: Config,
    request: sqlite3.Row,
    args: dict[str, Any],
) -> ToolExecutionResult:
    task_id = request["task_id"]
    if not task_id:
        raise ValueError("edit_file requires task_id")
    path = args.get("path")
    old = args.get("old")
    new = args.get("new")
    if not isinstance(path, str) or not path.strip():
        raise ValueError("edit_file requires path")
    if not isinstance(old, str) or not old:
        raise ValueError("edit_file requires non-empty old text")
    if not isinstance(new, str):
        raise ValueError("edit_file requires new text as string")
    if not tool_repo.task_exists(conn, task_id):
        raise ValueError(f"task not found: {task_id}")
    require_owned_path(config.root, path, effective_owned_paths(conn, task_id))
    relative = normalize_relative(config.root, path)
    target = config.root / relative
    data = target.read_text(encoding="utf-8")
    matches = data.count(old)
    if matches == 0:
        raise ValueError("edit_file old text was not found")
    if matches > 1:
        raise ValueError("edit_file old text must match exactly once")
    target.write_text(data.replace(old, new, 1), encoding="utf-8")
    return ToolExecutionResult(0, str(relative), "", f"edited {relative}", None, 0)
