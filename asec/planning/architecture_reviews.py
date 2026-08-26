from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from ..runtime.constants import ARCHITECTURE_REVIEW_VERDICTS
from asec.planning.models import ArchitectureReviewCreate
from .storage.repositories import architecture as architecture_repo


def create_architecture_review(
    conn: DatabaseConnection,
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
    architecture_repo.insert_architecture_review(
        conn,
        review_id=review_id,
        architecture_package_id=review.architecture_package_id,
        reviewer_role=review.reviewer_role,
        verdict=review.verdict,
        findings_json=json.dumps(review.findings),
        required_changes_json=json.dumps(review.required_changes),
        risks_json=json.dumps(review.risks),
        created_at=now(),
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


def list_architecture_reviews(conn: DatabaseConnection, architecture_package_id: str) -> list[sqlite3.Row]:
    _require_architecture_package(conn, architecture_package_id)
    return architecture_repo.list_architecture_reviews(conn, architecture_package_id)


def _require_architecture_package(conn: DatabaseConnection, architecture_package_id: str) -> None:
    if architecture_repo.get_architecture_package(conn, architecture_package_id) is None:
        raise ValueError(f"architecture package not found: {architecture_package_id}")
