from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.workflow_gates import (
    INSERT_WORKFLOW_GATE,
    LIST_WORKFLOW_GATES,
    RESOLVE_WORKFLOW_GATES_FOR_TARGET,
    SELECT_OPEN_WORKFLOW_GATE,
    UPDATE_WORKFLOW_GATE_TOUCH,
)


def get_open_workflow_gate(
    conn: DatabaseConnection,
    *,
    project_id: str,
    gate_type: str,
    target_type: str,
    target_id: str,
    source: str,
) -> Any | None:
    return conn.execute(
        SELECT_OPEN_WORKFLOW_GATE,
        (project_id, gate_type, target_type, target_id, source),
    ).fetchone()


def insert_workflow_gate(
    conn: DatabaseConnection,
    *,
    gate_id: str,
    project_id: str,
    task_id: str | None,
    gate_type: str,
    source: str,
    source_id: str | None,
    target_type: str,
    target_id: str,
    status: str,
    owner: str,
    reason: str,
    allowed_actions_json: str,
    recommended_action: str | None,
    metadata_json: str,
    timestamp: str,
) -> None:
    conn.execute(
        INSERT_WORKFLOW_GATE,
        (
            gate_id,
            project_id,
            task_id,
            gate_type,
            source,
            source_id,
            target_type,
            target_id,
            status,
            owner,
            reason,
            allowed_actions_json,
            recommended_action,
            metadata_json,
            timestamp,
            timestamp,
        ),
    )


def touch_workflow_gate(
    conn: DatabaseConnection,
    *,
    gate_id: str,
    reason: str,
    allowed_actions_json: str,
    recommended_action: str | None,
    metadata_json: str,
    updated_at: str,
) -> None:
    conn.execute(
        UPDATE_WORKFLOW_GATE_TOUCH,
        (reason, allowed_actions_json, recommended_action, metadata_json, updated_at, gate_id),
    )


def resolve_workflow_gates_for_target(
    conn: DatabaseConnection,
    *,
    target_type: str,
    target_id: str,
    resolved_by: str,
    resolution: str,
    timestamp: str,
) -> int:
    cursor = conn.execute(
        RESOLVE_WORKFLOW_GATES_FOR_TARGET,
        (timestamp, resolved_by, resolution, timestamp, target_type, target_id),
    )
    return int(cursor.rowcount or 0)


def list_workflow_gates(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    status: str | None = "open",
    limit: int = 50,
    offset: int = 0,
) -> list[Any]:
    return list(conn.execute(LIST_WORKFLOW_GATES, (project_id, project_id, status, status, limit, offset)).fetchall())
