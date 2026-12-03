"""Worker-run review linking and lookup services."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..policies import make_policy_outcome
from ..review.models import ReviewCreate
from ..review.reviews import create_review
from ..runtime.config import Config
from .models import WorkerReviewCreate
from .storage.repositories import workers as worker_repo
from .worker_views import worker_review_dict


def create_worker_review(
    conn: DatabaseConnection,
    config: Config,
    review: WorkerReviewCreate,
    *,
    actor: str = "engineering_lead",
) -> str:
    review.validate()
    worker_run = worker_repo.get_worker_run(conn, review.worker_run_id)
    if worker_run is None:
        raise ValueError(f"worker run not found: {review.worker_run_id}")
    if worker_run["status"] != "submitted_for_review":
        raise ValueError("worker review requires worker run status submitted_for_review")
    existing = worker_repo.get_worker_review_link(conn, review.worker_run_id)
    if existing is not None:
        raise ValueError("worker run has already been reviewed")
    review_id = create_review(
        conn,
        ReviewCreate(
            task_id=worker_run["task_id"],
            reviewer_role=review.reviewer_role,
            verdict=review.verdict,
            findings=review.findings,
            required_changes=review.required_changes,
            tests_reviewed=review.tests_reviewed,
            architecture_alignment=review.architecture_alignment,
        ),
        config=config,
        actor=actor,
    )
    link_id = str(uuid.uuid4())
    timestamp = now()
    policy_outcome = review.policy_outcome or _review_policy_outcome(review.verdict).to_dict()
    worker_repo.insert_worker_review_link(
        conn,
        link_id=link_id,
        worker_run_id=review.worker_run_id,
        review_id=review_id,
        policy_outcome_json=json.dumps(policy_outcome),
        created_at=timestamp,
    )
    worker_repo.mark_worker_run_reviewed(conn, review.worker_run_id)
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_review.created",
        target_type="worker_run",
        target_id=review.worker_run_id,
        metadata={
            "task_id": worker_run["task_id"],
            "project_id": worker_run["project_id"],
            "review_id": review_id,
            "verdict": review.verdict,
            "reviewer_role": review.reviewer_role,
            "policy_outcome": policy_outcome,
        },
    )
    return review_id


def list_worker_reviews(
    conn: DatabaseConnection,
    *,
    worker_run_id: str | None = None,
    task_id: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[str] = []
    if worker_run_id is not None:
        clauses.append("worker_reviews.worker_run_id = ?")
        params.append(worker_run_id)
    if task_id is not None:
        clauses.append("reviews.task_id = ?")
        params.append(task_id)
    rows = worker_repo.list_worker_reviews(conn, clauses=clauses, params=params)
    return [worker_review_dict(row) for row in rows]


def worker_review_for_run(conn: DatabaseConnection, worker_run_id: str) -> dict[str, Any] | None:
    rows = list_worker_reviews(conn, worker_run_id=worker_run_id)
    return rows[0] if rows else None


def _review_policy_outcome(verdict: str):
    kind, retryable = {
        "approve": ("accept", False),
        "request_changes": ("request_changes", True),
        "needs_human": ("request_changes", True),
        "block": ("hard_block", False),
    }.get(verdict, ("needs_operator", False))
    return make_policy_outcome(
        kind,
        owner="worker" if verdict != "block" else "engineering_lead",
        retryable=retryable,
        reason="worker review verdict",
    )
