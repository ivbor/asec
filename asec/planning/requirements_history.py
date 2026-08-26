from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now, write_artifact
from ..runtime.config import Config
from .storage.repositories import requirements as requirements_repo


def record_requirements_history(
    conn: DatabaseConnection,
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
    requirements_repo.insert_requirements_history(
        conn,
        history_id=history_id,
        project_id=project_id,
        change_type=change_type,
        actor=actor,
        changed_fields_json=json.dumps(changed_fields),
        before_values_json=json.dumps(before_values, sort_keys=True),
        after_values_json=json.dumps(after_values, sort_keys=True),
        approval_status_before=approval_status_before,
        approval_status_after=approval_status_after,
        reason=reason,
        artifact_id=artifact_id,
        created_at=created_at,
    )
    return history_id


def list_requirements_history(conn: DatabaseConnection, project_id: str) -> list[sqlite3.Row]:
    return requirements_repo.list_requirements_history_for_project(conn, project_id)
