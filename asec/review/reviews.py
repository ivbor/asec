from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from ..runtime.constants import REVIEW_VERDICTS
from asec.review.models import ReviewCreate
from .storage.repositories import review_controls as review_repo


def create_review(
    conn: DatabaseConnection,
    review: ReviewCreate,
    *,
    config: Config | None = None,
    actor: str = "operator",
) -> str:
    review.validate()
    if review.verdict not in REVIEW_VERDICTS:
        raise ValueError(f"invalid review verdict: {review.verdict}")
    review_id = str(uuid.uuid4())
    review_repo.insert_review(
        conn,
        review_id=review_id,
        task_id=review.task_id,
        reviewer_role=review.reviewer_role,
        verdict=review.verdict,
        findings_json=json.dumps(review.findings),
        required_changes_json=json.dumps(review.required_changes),
        tests_reviewed_json=json.dumps(review.tests_reviewed),
        architecture_alignment=review.architecture_alignment,
        created_at=now(),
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
