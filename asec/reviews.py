from __future__ import annotations

import json
import sqlite3
import uuid

from .artifacts import now
from .audit import record_event
from .config import Config
from .constants import REVIEW_VERDICTS
from .models import ReviewCreate


def create_review(
    conn: sqlite3.Connection,
    review: ReviewCreate,
    *,
    config: Config | None = None,
    actor: str = "operator",
) -> str:
    review.validate()
    if review.verdict not in REVIEW_VERDICTS:
        raise ValueError(f"invalid review verdict: {review.verdict}")
    review_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO reviews
            (id, task_id, reviewer_role, verdict, findings, required_changes, tests_reviewed, architecture_alignment, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            review_id,
            review.task_id,
            review.reviewer_role,
            review.verdict,
            json.dumps(review.findings),
            json.dumps(review.required_changes),
            json.dumps(review.tests_reviewed),
            review.architecture_alignment,
            now(),
        ),
    )
    if config is not None:
        record_event(
            conn,
            config,
            actor=actor,
            event_type="review.created",
            target_type="review",
            target_id=review_id,
            metadata={"task_id": review.task_id, "verdict": review.verdict},
        )
    return review_id
