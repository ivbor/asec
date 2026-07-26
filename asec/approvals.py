from __future__ import annotations

import json
import sqlite3
import uuid

from .artifacts import now, write_artifact
from .config import Config
from .models import ApprovalCreate


def create_approval(conn: sqlite3.Connection, config: Config, approval: ApprovalCreate) -> str:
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
    conn.execute(
        """
        INSERT INTO approvals
            (id, target_type, target_id, project_id, task_id, decision, actor, reason,
             metadata, artifact_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            approval_id,
            approval.target_type,
            approval.target_id,
            approval.project_id,
            approval.task_id,
            approval.decision,
            approval.actor,
            approval.reason,
            json.dumps(approval.metadata, sort_keys=True),
            artifact_id,
            created_at,
        ),
    )
    return approval_id


def list_approvals(
    conn: sqlite3.Connection,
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
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(f"SELECT * FROM approvals {where} ORDER BY created_at", params).fetchall())
