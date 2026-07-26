from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from .artifacts import now, write_artifact
from .config import Config


def record_requirements_history(
    conn: sqlite3.Connection,
    config: Config,
    *,
    project_id: str,
    change_type: str,
    actor: str,
    changed_fields: list[str],
    before_values: dict[str, Any],
    after_values: dict[str, Any],
    approval_status_before: str | None,
    approval_status_after: str | None,
    reason: str | None = None,
) -> str | None:
    if not changed_fields and approval_status_before == approval_status_after:
        return None
    history_id = str(uuid.uuid4())
    created_at = now()
    payload = {
        "id": history_id,
        "project_id": project_id,
        "change_type": change_type,
        "actor": actor,
        "changed_fields": changed_fields,
        "before_values": before_values,
        "after_values": after_values,
        "approval_status_before": approval_status_before,
        "approval_status_after": approval_status_after,
        "reason": reason,
        "created_at": created_at,
    }
    artifact_id = write_artifact(
        conn,
        config,
        "requirements_history",
        payload,
        created_by=actor,
        project_id=project_id,
    )
    conn.execute(
        """
        INSERT INTO requirements_history
            (id, project_id, change_type, actor, changed_fields, before_values, after_values,
             approval_status_before, approval_status_after, reason, artifact_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            history_id,
            project_id,
            change_type,
            actor,
            json.dumps(changed_fields),
            json.dumps(before_values, sort_keys=True),
            json.dumps(after_values, sort_keys=True),
            approval_status_before,
            approval_status_after,
            reason,
            artifact_id,
            created_at,
        ),
    )
    return history_id


def list_requirements_history(conn: sqlite3.Connection, project_id: str) -> list[sqlite3.Row]:
    return list(
        conn.execute(
            "SELECT * FROM requirements_history WHERE project_id = ? ORDER BY created_at",
            (project_id,),
        ).fetchall()
    )
