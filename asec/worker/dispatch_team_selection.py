"""Selection helpers for worker-team packages and internal tasks."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from ..runtime.config import Config
from .dispatch_locks import paths_overlap
from .worker_teams import list_ready_worker_team_tasks


def select_parallel_ready_team_packages(packages: list[dict[str, object]], *, limit: int) -> list[dict[str, object]]:
    selected: list[dict[str, object]] = []
    selected_paths: list[str] = []
    for package in packages:
        owned_paths = package["owned_paths"]
        if not isinstance(owned_paths, list):
            continue
        if any(
            paths_overlap(str(path), selected_path)
            for path in owned_paths
            for selected_path in selected_paths
        ):
            continue
        selected.append(package)
        selected_paths.extend(str(path) for path in owned_paths)
        if len(selected) >= limit:
            break
    return selected


def select_parallel_ready_team_tasks(
    conn: DatabaseConnection,
    worker_team_id: str,
    *,
    limit: int,
    config: Config | None = None,
) -> list[dict[str, object]]:
    ready_tasks = list_ready_worker_team_tasks(conn, worker_team_id, config=config)
    selected: list[dict[str, object]] = []
    selected_paths: list[str] = []
    for team_task in ready_tasks:
        owned_paths = team_task["owned_paths"]
        if not isinstance(owned_paths, list):
            continue
        if any(
            paths_overlap(str(path), selected_path)
            for path in owned_paths
            for selected_path in selected_paths
        ):
            continue
        selected.append(team_task)
        selected_paths.extend(str(path) for path in owned_paths)
        if len(selected) >= limit:
            break
    return selected
