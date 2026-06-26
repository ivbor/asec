from __future__ import annotations

from pathlib import Path


def normalize_relative(project_root: str | Path, requested_path: str | Path) -> Path:
    root = Path(project_root).resolve()
    path = Path(requested_path)
    if not path.is_absolute():
        path = root / path
    resolved = path.resolve()
    try:
        return resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"path is outside project root: {requested_path}") from exc


def is_owned_path(project_root: str | Path, requested_path: str | Path, owned_paths: list[str]) -> bool:
    relative = normalize_relative(project_root, requested_path)
    for owned in owned_paths:
        owned_relative = normalize_relative(project_root, owned)
        if relative == owned_relative or owned_relative in relative.parents:
            return True
    return False


def require_owned_path(project_root: str | Path, requested_path: str | Path, owned_paths: list[str]) -> None:
    if not is_owned_path(project_root, requested_path, owned_paths):
        raise ValueError(f"path is not in task owned_paths: {requested_path}")

