from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from typing import Any

from asec.control.models import WorkflowGateCreate
from asec.control.workflow_gates import ensure_workflow_gate
from asec.monitoring.audit import record_event
from asec.planning.models import InterviewTurnCreate
from asec.planning.pm import create_interview_turn, list_interview_turns
from asec.runtime.config import Config


def create_pm_clarification_turn(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str,
    question: str,
    source: str,
    metadata: dict[str, Any] | None = None,
    actor: str = "engineering_lead",
) -> str:
    if not project_id.strip():
        raise ValueError("PM clarification requires project_id")
    if not question.strip():
        raise ValueError("PM clarification requires question")
    if not source.strip():
        raise ValueError("PM clarification requires source")
    normalized_question = question.strip()
    normalized_source = source.strip()
    origin = str((metadata or {}).get("origin") or "workflow")
    gate_type = {
        "architecture_council": "architecture_clarification",
        "sprint_planning": "sprint_clarification",
    }.get(origin, "requirements_approval")
    for turn in list_interview_turns(conn, project_id):
        if turn["source"] == normalized_source and turn["question"] == normalized_question:
            _ensure_clarification_gate(
                conn,
                config,
                project_id=project_id,
                turn_id=turn["id"],
                gate_type=gate_type,
                source=normalized_source,
                question=normalized_question,
                origin=origin,
                metadata=metadata or {},
                actor=actor,
            )
            return turn["id"]
    turn_id = create_interview_turn(
        conn,
        config,
        InterviewTurnCreate(
            project_id=project_id,
            question=normalized_question,
            source=normalized_source,
            origin=str((metadata or {}).get("origin") or "workflow"),
            origin_id=str((metadata or {}).get("origin_id")) if (metadata or {}).get("origin_id") else None,
            purpose="clarification",
            metadata=metadata or {},
        ),
        actor=actor,
    )
    _ensure_clarification_gate(
        conn,
        config,
        project_id=project_id,
        turn_id=turn_id,
        gate_type=gate_type,
        source=normalized_source,
        question=normalized_question,
        origin=origin,
        metadata=metadata or {},
        actor=actor,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="pm_clarification.requested",
        target_type="pm_interview_turn",
        target_id=turn_id,
        metadata={
            "project_id": project_id,
            "source": normalized_source,
            **(metadata or {}),
        },
    )
    return turn_id


def _ensure_clarification_gate(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str,
    turn_id: str,
    gate_type: str,
    source: str,
    question: str,
    origin: str,
    metadata: dict[str, Any],
    actor: str,
) -> None:
    ensure_workflow_gate(
        conn,
        config,
        WorkflowGateCreate(
            project_id=project_id,
            gate_type=gate_type,
            source=source,
            source_id=turn_id,
            target_type="pm_interview_turn",
            target_id=turn_id,
            owner="operator",
            reason=question,
            allowed_actions=["answer_pm_turn"],
            recommended_action="answer_pm_turn",
            metadata={"origin": origin, **metadata},
        ),
        actor=actor,
    )
