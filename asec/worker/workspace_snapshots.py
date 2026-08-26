"""Workspace snapshot helpers for worker execution."""

from __future__ import annotations

import hashlib
import os
import shutil
from difflib import unified_diff
from pathlib import Path

from asec.worker.execution_results import WorkspaceSnapshot


_IGNORED_SNAPSHOT_DIRS = {
    ".asec",
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "htmlcov",
    "node_modules",
}


def snapshot_workspace(root: Path, *, capture_paths: list[str] | None = None) -> WorkspaceSnapshot:
    files: dict[str, str | None] = {}
    contents: dict[str, str | None] = {}
    for current_root, directory_names, file_names in os.walk(root, followlinks=False):
        directory_names[:] = [name for name in directory_names if name not in _IGNORED_SNAPSHOT_DIRS]
        current = Path(current_root)
        for name in file_names:
            path = current / name
            relative = path.relative_to(root).as_posix()
            if is_ignored_snapshot_path(relative) or not path.is_file():
                continue
            data = path.read_bytes()
            files[relative] = hashlib.sha256(data).hexdigest()
            if capture_paths and _path_is_captured(relative, capture_paths):
                contents[relative] = data.decode("utf-8", errors="replace")
    if capture_paths:
        for path in capture_paths:
            relative = Path(path).as_posix().lstrip("./")
            if relative not in contents and relative not in files:
                contents[relative] = None
    return WorkspaceSnapshot(files, contents)


def workspace_diff(before: WorkspaceSnapshot, after: WorkspaceSnapshot) -> str:
    """Build a unified diff from the bounded captured file contents."""
    lines: list[str] = []
    paths = sorted(set(before.contents) | set(after.contents))
    for path in paths:
        old = before.contents.get(path)
        new = after.contents.get(path)
        if old == new:
            continue
        old_lines = [] if old is None else old.splitlines(keepends=True)
        new_lines = [] if new is None else new.splitlines(keepends=True)
        lines.extend(unified_diff(old_lines, new_lines, fromfile=path, tofile=path))
    return "".join(lines)


def _path_is_captured(relative: str, capture_paths: list[str]) -> bool:
    normalized = relative.rstrip("/")
    return any(
        normalized == path.rstrip("/").lstrip("./")
        or normalized.startswith(path.rstrip("/").lstrip("./") + "/")
        for path in capture_paths
    )


def copy_owned_changes_back(*, source_root: Path, target_root: Path, changed_files: list[str]) -> None:
    for relative_path in changed_files:
        source = source_root / relative_path
        target = target_root / relative_path
        if source.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        elif target.exists():
            target.unlink()


def is_ignored_snapshot_path(relative: str) -> bool:
    parts = Path(relative).parts
    return any(part in _IGNORED_SNAPSHOT_DIRS for part in parts)
