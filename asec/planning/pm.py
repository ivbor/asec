from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
import json
import uuid

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from asec.planning.models import InterviewTurnCreate
from asec.planning.models import RequirementsUpdate
from asec.control.storage.repositories.projects import get_project
from .storage.repositories import requirements as requirements_repo
from .requirements import check_completeness, ensure_requirements, update_requirements


QUESTION_BY_FIELD = {
    "target_users": "Who are the target users and operators of this system?",
    "core_workflows": "What are the core workflows the system must support first?",
    "data_model_expectations": "What important entities, records, or data relationships must the system track?",
    "integrations": "Which external tools, APIs, CLIs, repositories, or services must it integrate with?",
    "acceptance_criteria": "What concrete acceptance criteria define success for the first usable outcome?",
    "non_functional_requirements": "What reliability, security, performance, usability, or maintainability constraints matter?",
    "assumptions": "Which assumptions should be made explicit before architecture begins?",
}

VALIDATION_QUESTION_BY_FIELD = {
    "target_users": "For this validation run, who is the intended operator and user of the target project's software?",
    "core_workflows": "For this validation run, which user-visible workflows should be prioritized?",
    "data_model_expectations": "For this validation run, which entities, records, or relationships are important to preserve or improve?",
    "integrations": "For this validation run, which external tools, APIs, CLIs, repositories, or services must remain supported?",
    "acceptance_criteria": "What concrete outcome would make you accept this validation run as successful?",
    "non_functional_requirements": "What reliability, security, performance, usability, or maintainability constraints should guide this validation run?",
    "assumptions": "Which assumptions about the requested outcome should be explicit before implementation begins?",
}

FIELD_BY_QUESTION = {
    **{question: field for field, question in QUESTION_BY_FIELD.items()},
    **{question: field for field, question in VALIDATION_QUESTION_BY_FIELD.items()},
}


def ask_next_questions(
    conn: DatabaseConnection,
    config: Config,
    project_id: str,
    *,
    actor: str = "pm",
    limit: int = 3,
) -> list[str]:
    ensure_requirements(conn, project_id)
    missing = check_completeness(conn, project_id)["missing"]
    project = get_project(conn, project_id)
    question_map = (
        VALIDATION_QUESTION_BY_FIELD
        if project is not None and project["project_kind"] == "product_validation"
        else QUESTION_BY_FIELD
    )
    questions = [question_map[field] for field in missing[:limit]]
    for question in questions:
        create_interview_turn(
            conn,
            config,
            InterviewTurnCreate(project_id=project_id, question=question, source="pm"),
            actor=actor,
        )
    return questions


def create_interview_turn(
    conn: DatabaseConnection,
    config: Config,
    turn: InterviewTurnCreate,
    *,
    actor: str = "pm",
) -> str:
    turn.validate()
    ensure_requirements(conn, turn.project_id)
    turn_id = str(uuid.uuid4())
    created_at = now()
    answered_at = now() if turn.answer else None
    requirements_repo.insert_pm_interview_turn(
        conn,
        turn_id=turn_id,
        project_id=turn.project_id,
        question=turn.question,
        answer=turn.answer,
        source=turn.source,
        origin=turn.origin,
        origin_id=turn.origin_id,
        purpose=turn.purpose,
        metadata_json=json.dumps(turn.metadata),
        created_at=created_at,
        answered_at=answered_at,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="pm_interview.turn_created",
        target_type="pm_interview_turn",
        target_id=turn_id,
        metadata={"project_id": turn.project_id, "answered": bool(turn.answer)},
    )
    return turn_id


def answer_interview_turn(
    conn: DatabaseConnection,
    config: Config,
    turn_id: str,
    answer: str,
    *,
    actor: str = "operator",
) -> None:
    if not answer.strip():
        raise ValueError("answer is required")
    row = requirements_repo.get_pm_interview_turn(conn, turn_id)
    if row is None:
        raise ValueError(f"interview turn not found: {turn_id}")
    normalized_answer = answer.strip()
    requirements_repo.update_pm_interview_turn_answer(conn, turn_id=turn_id, answer=normalized_answer, answered_at=now())
    requirements_field = FIELD_BY_QUESTION.get(row["question"])
    if requirements_field:
        update_requirements(
            conn,
            config,
            RequirementsUpdate(project_id=row["project_id"], **{requirements_field: [normalized_answer]}),
            actor=actor,
        )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="pm_interview.answered",
        target_type="pm_interview_turn",
        target_id=turn_id,
        metadata={"requirements_field": requirements_field},
    )
    from asec.control.workflow_gates import resolve_workflow_gates_for_target

    resolve_workflow_gates_for_target(
        conn,
        config,
        target_type="pm_interview_turn",
        target_id=turn_id,
        resolved_by=actor,
        resolution="answered",
    )


def list_interview_turns(conn: DatabaseConnection, project_id: str) -> list[sqlite3.Row]:
    ensure_requirements(conn, project_id)
    return requirements_repo.list_pm_interview_turns(conn, project_id)
