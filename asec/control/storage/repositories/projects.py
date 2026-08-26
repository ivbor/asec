from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.projects import INSERT_PROJECT, LIST_PROJECTS, SELECT_PROJECT_BY_ID


def insert_project(
    conn: DatabaseConnection,
    *,
    project_id: str,
    name: str,
    description: str,
    repo_path: str,
    project_kind: str,
    owner: str,
    timestamp: str,
) -> None:
    conn.execute(
        INSERT_PROJECT,
        (
            project_id,
            name,
            description,
            repo_path,
            project_kind,
            "initialized",
            owner,
            "phase-0",
            None,
            timestamp,
            timestamp,
        ),
    )


def list_projects(conn: DatabaseConnection) -> list[Any]:
    return list(conn.execute(LIST_PROJECTS).fetchall())


def get_project(conn: DatabaseConnection, project_id: str) -> Any | None:
    return conn.execute(SELECT_PROJECT_BY_ID, (project_id,)).fetchone()
