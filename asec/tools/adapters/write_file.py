"""`write_file` tool adapter."""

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
        raise ValueError("write_file requires task_id")
    path = args.get("path")
    content = args.get("content")
    if not isinstance(path, str) or not path.strip():
        raise ValueError("write_file requires path")
    if not isinstance(content, str):
        raise ValueError("write_file requires content as string")
    if not tool_repo.task_exists(conn, task_id):
        raise ValueError(f"task not found: {task_id}")
    require_owned_path(config.root, path, effective_owned_paths(conn, task_id))
    relative = normalize_relative(config.root, path)
    target = config.root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return ToolExecutionResult(0, str(relative), "", f"wrote {relative}", None, 0)
