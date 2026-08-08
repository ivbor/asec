"""Workspace snapshot helpers for worker execution."""

from __future__ import annotations

import hashlib
import shutil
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


def snapshot_workspace(root: Path) -> WorkspaceSnapshot:
    files: dict[str, str | None] = {}
    for path in root.rglob("*"):
        relative = path.relative_to(root).as_posix()
        if is_ignored_snapshot_path(relative):
            continue
        if path.is_file():
            files[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return WorkspaceSnapshot(files)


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
