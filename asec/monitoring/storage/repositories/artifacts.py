from __future__ import annotations

from typing import Any

from ..sql.artifacts import INSERT_ARTIFACT, SELECT_ARTIFACT_BY_ID


def insert_artifact(
    conn: Any,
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


def get_artifact(conn: Any, artifact_id: str) -> Any | None:
    return conn.execute(SELECT_ARTIFACT_BY_ID, (artifact_id,)).fetchone()
