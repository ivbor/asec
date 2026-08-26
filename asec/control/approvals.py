from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid

from ..monitoring.artifacts import now, write_artifact
from ..runtime.config import Config
from asec.control.models import ApprovalCreate
from .storage.repositories.controls import insert_approval, list_approvals as list_approval_rows


def create_approval(conn: DatabaseConnection, config: Config, approval: ApprovalCreate) -> str:
    approval.validate()
    approval_id = str(uuid.uuid4())
    created_at = now()
    payload = {
        "id": approval_id,
        "target_type": approval.target_type,
        "target_id": approval.target_id,
        "project_id": approval.project_id,
        "task_id": approval.task_id,
        "decision": approval.decision,
        "actor": approval.actor,
        "reason": approval.reason,
        "metadata": approval.metadata,
        "created_at": created_at,
    }
    artifact_id = write_artifact(
        conn,
        config,
        "approval_record",
        payload,
        created_by=approval.actor,
        project_id=approval.project_id,
        task_id=approval.task_id,
    )
    insert_approval(
        conn,
        approval_id=approval_id,
        target_type=approval.target_type,
        target_id=approval.target_id,
        project_id=approval.project_id,
        task_id=approval.task_id,
        decision=approval.decision,
        actor=approval.actor,
        reason=approval.reason,
        metadata_json=json.dumps(approval.metadata, sort_keys=True),
        artifact_id=artifact_id,
        created_at=created_at,
    )
    return approval_id


def list_approvals(
    conn: DatabaseConnection,
    *,
    target_type: str | None = None,
    target_id: str | None = None,
    project_id: str | None = None,
    task_id: str | None = None,
) -> list[sqlite3.Row]:
    clauses: list[str] = []
    params: list[str] = []
    for column, value in [
        ("target_type", target_type),
        ("target_id", target_id),
        ("project_id", project_id),
        ("task_id", task_id),
    ]:
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    return list_approval_rows(conn, clauses=clauses, params=params)
