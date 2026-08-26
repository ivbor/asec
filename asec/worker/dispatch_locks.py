from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3

from .storage.repositories import worker_dispatcher as dispatcher_repo


def owned_paths_for_rows(rows: list[sqlite3.Row]) -> list[str]:
    paths: list[str] = []
    for row in rows:
        paths.extend(json.loads(row["owned_paths"]))
    return paths


def lock_keys_for_rows(rows: list[sqlite3.Row]) -> list[str]:
    return [f"worker:path:{path.strip('/')}" for path in owned_paths_for_rows(rows)]


def overlapping_locked_paths(conn: DatabaseConnection, owned_paths: list[str]) -> str | None:
    rows = dispatcher_repo.list_worker_path_lock_keys(conn)
    locked_paths = [row["key"].removeprefix("worker:path:") for row in rows]
    conflicts = sorted(
        locked_path
        for locked_path in locked_paths
        if any(paths_overlap(locked_path, owned_path) for owned_path in owned_paths)
    )
    return ", ".join(conflicts) if conflicts else None


def paths_overlap(first: str, second: str) -> bool:
    left = first.strip("/")
    right = second.strip("/")
    return left == right or left.startswith(f"{right}/") or right.startswith(f"{left}/")

