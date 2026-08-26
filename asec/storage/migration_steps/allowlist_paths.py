"""Normalize repository-owned paths in existing test-command allowlist rows."""

from __future__ import annotations

import json
from pathlib import Path

from asec.storage.types import DatabaseConnection
from asec.tools.allowlist import command_key, normalize_command_paths


def apply(conn: DatabaseConnection) -> None:
    rows = conn.execute(
        """
        SELECT requests.id, requests.command, requests.metadata, projects.repo_path
        FROM test_command_allowlist_requests AS requests
        LEFT JOIN projects ON projects.id = requests.project_id
        """
    ).fetchall()
    for row in rows:
        if not row["repo_path"]:
            continue
        command = json.loads(row["command"])
        repo_root = Path(row["repo_path"])
        normalized = normalize_command_paths(command, repo_root=repo_root, working_directory=repo_root)
        if normalized == command:
            continue
        metadata = json.loads(row["metadata"] or "{}")
        metadata.setdefault("original_command", command)
        metadata["command_path_normalized"] = True
        conn.execute(
            """
            UPDATE test_command_allowlist_requests
            SET command = ?, command_key = ?, metadata = ?
            WHERE id = ?
            """,
            (json.dumps(normalized), command_key(normalized), json.dumps(metadata, sort_keys=True), row["id"]),
        )
