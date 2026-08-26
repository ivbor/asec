from __future__ import annotations

from asec.storage.types import DatabaseConnection

import fnmatch
import hashlib
from pathlib import Path
from typing import Any


IGNORED_DIRS = {
    ".asec",
    ".coverage",
    ".git",
    ".hypothesis",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "prompts",
    "*.egg-info",
    "tests/model_calls/records/dry_run/*/*",
    "tests/model_calls/records/live/*/*",
    "htmlcov",
}

GENERATED_DIRS = {"build", "dist"}
MAPPING_RULE_TYPES = {"ignore", "generated", "source_root", "test_root"}


def inventory_files(repo_root: Path, ignored_paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for path in repo_root.rglob("*"):
        if not path.is_file():
            continue
        relative_path = str(path.relative_to(repo_root))
        if any(path_matches(relative_path, ignored_path) for ignored_path in ignored_paths):
            continue
        files.append(path)
    return sorted(files, key=lambda path: str(path.relative_to(repo_root)))


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def is_test_path(path: str, test_roots: list[str]) -> bool:
    if any(path_matches(path, test_root) for test_root in test_roots):
        return True
    parts = Path(path).parts
    return "tests" in parts or Path(path).name.startswith("test_")


def is_generated_path(path: str, generated_paths: list[str]) -> bool:
    return any(path_matches(path, generated_path) for generated_path in generated_paths)


def rule_paths(rules: list[dict[str, Any]], rule_type: str) -> set[str]:
    return {rule["path_pattern"] for rule in rules if rule["rule_type"] == rule_type}


def normalize_rule_path(path_pattern: str) -> str:
    path = path_pattern.strip().strip("/")
    if not path:
        raise ValueError("path_pattern is required")
    if path.startswith("..") or "/../" in f"/{path}/":
        raise ValueError("path_pattern must not traverse outside repository")
    return path


def path_matches(path: str, pattern: str) -> bool:
    normalized_path = path.strip("/")
    normalized_pattern = pattern.strip("/")
    if normalized_path == normalized_pattern or normalized_path.startswith(f"{normalized_pattern}/"):
        return True
    if fnmatch.fnmatch(normalized_path, normalized_pattern):
        return True
    parts = normalized_path.split("/")
    if "/" not in normalized_pattern and any(fnmatch.fnmatch(part, normalized_pattern) for part in parts):
        return True
    return any(fnmatch.fnmatch("/".join(parts[:index]), normalized_pattern) for index in range(1, len(parts) + 1))


def persist_dependency_edges(
    conn: DatabaseConnection,
    repo: Any,
    *,
    codebase_map_id: str,
    edges: list[Any],
    python_module_index: dict[str, str],
    timestamp: str,
) -> None:
    for edge in edges:
        target_path = resolve_dependency_target(edge, python_module_index)
        repo.insert_code_dependency_edge(
            conn,
            edge_id=_new_id(),
            codebase_map_id=codebase_map_id,
            source_path=edge.source_path,
            target=edge.target,
            target_path=target_path,
            dependency_type=edge.dependency_type,
            is_resolved=target_path is not None,
            language=edge.language,
            created_at=timestamp,
        )


def resolve_dependency_target(edge: Any, python_module_index: dict[str, str]) -> str | None:
    if edge.language != "python" or edge.dependency_type != "import":
        return edge.target_path
    module_name = resolve_python_module_name(edge.source_path, edge.target)
    if module_name is None:
        return None
    return python_module_index.get(module_name)


def resolve_python_module_name(source_path: str, target: str) -> str | None:
    if not target.startswith("."):
        return target
    source_module = python_module_name(source_path)
    if source_module is None:
        return None
    source_package = source_module if source_path.endswith("__init__.py") else source_module.rsplit(".", 1)[0]
    source_parts = source_package.split(".") if source_package else []
    dot_count = len(target) - len(target.lstrip("."))
    remainder = target[dot_count:]
    if dot_count > 1:
        if dot_count - 1 > len(source_parts):
            return None
        source_parts = source_parts[: -(dot_count - 1)]
    if remainder:
        source_parts.append(remainder)
    return ".".join(part for part in source_parts if part)


def python_module_index(files: list[Path], repo_root: Path) -> dict[str, str]:
    modules: dict[str, str] = {}
    for path in files:
        if path.suffix != ".py":
            continue
        relative_path = str(path.relative_to(repo_root))
        module_name = python_module_name(relative_path)
        if module_name is not None:
            modules[module_name] = relative_path
    return modules


def python_module_name(path: str) -> str | None:
    relative = Path(path)
    if relative.suffix != ".py":
        return None
    if relative.name == "__init__.py":
        parts = relative.parent.parts
    else:
        parts = (*relative.parent.parts, relative.stem)
    if not parts:
        return None
    return ".".join(parts)


def _new_id() -> str:
    import uuid

    return str(uuid.uuid4())
