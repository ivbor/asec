from __future__ import annotations

import sqlite3
import uuid

from .artifacts import now
from .audit import record_event
from .config import Config
from .models import InterviewTurnCreate
from .models import RequirementsUpdate
from .requirements import check_completeness, ensure_requirements, update_requirements


QUESTION_BY_FIELD = {
    "target_users": "Who are the target users and operators of this system?",
    "core_workflows": "What are the core workflows the system must support first?",
    "data_model_expectations": "What important entities, records, or data relationships must the system track?",
    "integrations": "Which external tools, APIs, CLIs, repositories, or services must it integrate with?",
    "acceptance_criteria": "What concrete acceptance criteria define success for the first usable version?",
    "non_functional_requirements": "What reliability, security, performance, usability, or maintainability constraints matter?",
    "assumptions": "Which assumptions should be made explicit before architecture begins?",
}

FIELD_BY_QUESTION = {question: field for field, question in QUESTION_BY_FIELD.items()}


def ask_next_questions(
    conn: sqlite3.Connection,
    config: Config,
    project_id: str,
    *,
    actor: str = "pm",
    limit: int = 3,
) -> list[str]:
    ensure_requirements(conn, project_id)
    missing = check_completeness(conn, project_id)["missing"]
    questions = [QUESTION_BY_FIELD[field] for field in missing[:limit]]
    for question in questions:
        create_interview_turn(
            conn,
            config,
            InterviewTurnCreate(project_id=project_id, question=question, source="pm"),
            actor=actor,
        )
    return questions


def create_interview_turn(
    conn: sqlite3.Connection,
    config: Config,
    turn: InterviewTurnCreate,
    *,
    actor: str = "pm",
) -> str:
    turn.validate()
    ensure_requirements(conn, turn.project_id)
    turn_id = str(uuid.uuid4())
    answered_at = now() if turn.answer else None
    conn.execute(
        """
        INSERT INTO pm_interview_turns
            (id, project_id, question, answer, source, created_at, answered_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (turn_id, turn.project_id, turn.question, turn.answer, turn.source, now(), answered_at),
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
    conn: sqlite3.Connection,
    config: Config,
    turn_id: str,
    answer: str,
    *,
    actor: str = "operator",
) -> None:
    if not answer.strip():
        raise ValueError("answer is required")
    row = conn.execute("SELECT * FROM pm_interview_turns WHERE id = ?", (turn_id,)).fetchone()
    if row is None:
        raise ValueError(f"interview turn not found: {turn_id}")
    normalized_answer = answer.strip()
    conn.execute(
        "UPDATE pm_interview_turns SET answer = ?, answered_at = ? WHERE id = ?",
        (normalized_answer, now(), turn_id),
    )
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


def list_interview_turns(conn: sqlite3.Connection, project_id: str) -> list[sqlite3.Row]:
    ensure_requirements(conn, project_id)
    return list(
        conn.execute(
            "SELECT * FROM pm_interview_turns WHERE project_id = ? ORDER BY created_at",
            (project_id,),
        ).fetchall()
    )
