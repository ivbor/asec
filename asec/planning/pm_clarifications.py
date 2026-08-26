from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from typing import Any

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
    for turn in list_interview_turns(conn, project_id):
        if turn["source"] == normalized_source and turn["question"] == normalized_question:
            return turn["id"]
    turn_id = create_interview_turn(
        conn,
        config,
        InterviewTurnCreate(project_id=project_id, question=normalized_question, source=normalized_source),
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
