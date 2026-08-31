from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import uuid
from typing import Any

from asec.control.models import WorkflowGateCreate
from asec.monitoring.artifacts import now
from asec.monitoring.audit import record_event
from asec.runtime.config import Config
from asec.runtime.constants import WORKFLOW_GATE_STATUSES

from .storage.repositories import workflow_gates as gate_repo


def ensure_workflow_gate(
    conn: DatabaseConnection,
    config: Config,
    gate: WorkflowGateCreate,
    *,
    actor: str = "orchestrator",
) -> str:
    gate.validate()
    timestamp = now()
    allowed_actions_json = json.dumps(gate.allowed_actions)
    metadata_json = json.dumps(gate.metadata)
    existing = gate_repo.get_open_workflow_gate(
        conn,
        project_id=gate.project_id,
        gate_type=gate.gate_type,
        target_type=gate.target_type,
        target_id=gate.target_id,
        source=gate.source,
    )
    if existing is not None:
        gate_repo.touch_workflow_gate(
            conn,
            gate_id=existing["id"],
            reason=gate.reason,
            allowed_actions_json=allowed_actions_json,
            recommended_action=gate.recommended_action,
            metadata_json=metadata_json,
            updated_at=timestamp,
        )
        return existing["id"]
    gate_id = str(uuid.uuid4())
    gate_repo.insert_workflow_gate(
        conn,
        gate_id=gate_id,
        project_id=gate.project_id,
        task_id=gate.task_id,
        gate_type=gate.gate_type,
        source=gate.source,
        source_id=gate.source_id,
        target_type=gate.target_type,
        target_id=gate.target_id,
        status="open",
        owner=gate.owner,
        reason=gate.reason,
        allowed_actions_json=allowed_actions_json,
        recommended_action=gate.recommended_action,
        metadata_json=metadata_json,
        timestamp=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="workflow_gate.opened",
        target_type="workflow_gate",
        target_id=gate_id,
        metadata={
            "project_id": gate.project_id,
            "gate_type": gate.gate_type,
            "target_type": gate.target_type,
            "target_id": gate.target_id,
            "source": gate.source,
        },
    )
    return gate_id


def resolve_workflow_gates_for_target(
    conn: DatabaseConnection,
    config: Config,
    *,
    target_type: str,
    target_id: str,
    resolved_by: str,
    resolution: str,
) -> int:
    count = gate_repo.resolve_workflow_gates_for_target(
        conn,
        target_type=target_type,
        target_id=target_id,
        resolved_by=resolved_by,
        resolution=resolution,
        timestamp=now(),
    )
    if count:
        record_event(
            conn,
            config,
            actor=resolved_by,
            event_type="workflow_gate.resolved",
            target_type=target_type,
            target_id=target_id,
            metadata={"resolution": resolution, "resolved_gate_count": count},
        )
    return count


def list_workflow_gates(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    status: str | None = "open",
    limit: int = 50,
    offset: int = 0,
) -> list[dict[str, Any]]:
    if status is not None and status not in WORKFLOW_GATE_STATUSES:
        raise ValueError(f"status must be one of: {', '.join(sorted(WORKFLOW_GATE_STATUSES))}")
    rows = gate_repo.list_workflow_gates(conn, project_id=project_id, status=status, limit=limit, offset=offset)
    return [_gate_dict(row) for row in rows]


def _gate_dict(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "task_id": row["task_id"],
        "gate_type": row["gate_type"],
        "source": row["source"],
        "source_id": row["source_id"],
        "target_type": row["target_type"],
        "target_id": row["target_id"],
        "status": row["status"],
        "owner": row["owner"],
        "reason": row["reason"],
        "allowed_actions": json.loads(row["allowed_actions"]),
        "recommended_action": row["recommended_action"],
        "metadata": json.loads(row["metadata"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "resolved_at": row["resolved_at"],
        "resolved_by": row["resolved_by"],
        "resolution": row["resolution"],
    }
