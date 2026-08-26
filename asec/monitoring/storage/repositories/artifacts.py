from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.artifacts import (
    INSERT_ARTIFACT,
    SELECT_ARTIFACT_BY_ID,
    SELECT_ARTIFACTS_FILTERED,
    SELECT_TASKS_WITH_CONTEXT_BUNDLES,
)


def insert_artifact(
    conn: DatabaseConnection,
    *,
    artifact_id: str,
    project_id: str | None,
    task_id: str | None,
    artifact_type: str,
    content_ref: str,
    content_hash: str,
    created_by: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_ARTIFACT,
        (artifact_id, project_id, task_id, artifact_type, content_ref, content_hash, created_by, created_at),
    )


def get_artifact(conn: DatabaseConnection, artifact_id: str) -> Any | None:
    return conn.execute(SELECT_ARTIFACT_BY_ID, (artifact_id,)).fetchone()


def list_artifacts(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(SELECT_ARTIFACTS_FILTERED.format(where=where), params).fetchall())


def list_tasks_with_context_bundles(conn: DatabaseConnection, *, project_id: str | None) -> list[Any]:
    if project_id is None:
        return list(conn.execute(SELECT_TASKS_WITH_CONTEXT_BUNDLES.format(project_filter="")).fetchall())
    return list(
        conn.execute(
            SELECT_TASKS_WITH_CONTEXT_BUNDLES.format(project_filter="AND project_id = ?"),
            (project_id,),
        ).fetchall()
    )
