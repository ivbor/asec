from __future__ import annotations

import json
import sqlite3
import uuid

from .artifacts import now
from .audit import record_event
from .config import Config
from .constants import ARCHITECTURE_REVIEW_VERDICTS
from .models import ArchitectureReviewCreate


def create_architecture_review(
    conn: sqlite3.Connection,
    config: Config,
    review: ArchitectureReviewCreate,
    *,
    actor: str = "operator",
) -> str:
    review.validate()
    _require_architecture_package(conn, review.architecture_package_id)
    if review.verdict not in ARCHITECTURE_REVIEW_VERDICTS:
        raise ValueError(f"invalid architecture review verdict: {review.verdict}")
    review_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO architecture_reviews
            (id, architecture_package_id, reviewer_role, verdict, findings,
             required_changes, risks, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            review_id,
            review.architecture_package_id,
            review.reviewer_role,
            review.verdict,
            json.dumps(review.findings),
            json.dumps(review.required_changes),
            json.dumps(review.risks),
            now(),
        ),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="architecture_review.created",
        target_type="architecture_review",
        target_id=review_id,
        metadata={"architecture_package_id": review.architecture_package_id, "verdict": review.verdict},
    )
    return review_id


def list_architecture_reviews(conn: sqlite3.Connection, architecture_package_id: str) -> list[sqlite3.Row]:
    _require_architecture_package(conn, architecture_package_id)
    return list(
        conn.execute(
            "SELECT * FROM architecture_reviews WHERE architecture_package_id = ? ORDER BY created_at",
            (architecture_package_id,),
        ).fetchall()
    )


def _require_architecture_package(conn: sqlite3.Connection, architecture_package_id: str) -> None:
    if conn.execute("SELECT id FROM architecture_packages WHERE id = ?", (architecture_package_id,)).fetchone() is None:
        raise ValueError(f"architecture package not found: {architecture_package_id}")
