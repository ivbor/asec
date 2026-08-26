from __future__ import annotations

from .helpers import add_missing_columns


def apply(conn) -> None:
    add_missing_columns(
        conn,
        "projects",
        {"project_kind": "TEXT NOT NULL DEFAULT 'implementation'"},
    )


def normalize_product_validation_questions(conn) -> None:
    replacements = {
        "Who are the target users and operators of this system?": "Who are the target users and operators of the target repository's software?",
        "What are the core workflows the system must support first?": "What core workflows must the target repository's software support first?",
        "What important entities, records, or data relationships must the system track?": "What important entities, records, or data relationships must the target repository track?",
    }
    for old_question, new_question in replacements.items():
        conn.execute(
            """
            UPDATE pm_interview_turns
            SET question = ?
            WHERE project_id IN (SELECT id FROM projects WHERE project_kind = 'product_validation')
              AND answer IS NULL
              AND question = ?
            """,
            (new_question, old_question),
        )


def invalidate_stale_validation_questions(conn) -> None:
    stale_questions = (
        "Who are the target users and operators of the target repository's software?",
        "What core workflows must the target repository's software support first?",
        "What important entities, records, or data relationships must the target repository track?",
    )
    placeholders = ", ".join("?" for _ in stale_questions)
    conn.execute(
        f"""
        DELETE FROM pm_interview_turns
        WHERE project_id IN (SELECT id FROM projects WHERE project_kind = 'product_validation')
          AND answer IS NULL
          AND question IN ({placeholders})
        """,
        stale_questions,
    )
