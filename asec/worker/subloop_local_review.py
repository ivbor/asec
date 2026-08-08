"""Local team-lead review flow for worker-subloop attempts."""

from __future__ import annotations

import sqlite3
from dataclasses import replace

from ..model_clients.base import ModelClient
from ..review.engineering_lead import triage_worker_result
from ..runtime.config import Config
from ..storage.db import transaction
from .storage.repositories import worker_subloops as subloop_repo
from .subloop_attempts import update_worker_attempt_review
from .subloop_path_expansion_reviews import review_pending_path_expansions
from .subloop_reviews import attempt_status_from_review, critique_from_review, local_review_from_triage
from .workers import create_worker_review


def review_worker_subloop_attempt(
    conn: sqlite3.Connection,
    config: Config,
    *,
    attempt_id: str,
    sprint_plan_id: str | None = None,
    actor: str = "engineering_lead",
    team_lead_client: ModelClient | None = None,
) -> str:
    attempt = subloop_repo.get_worker_attempt(conn, attempt_id)
    if attempt is None:
        raise ValueError(f"worker attempt not found: {attempt_id}")
    if attempt["status"] not in {"submitted", "blocked", "failed"}:
        raise ValueError(f"worker attempt is not ready for local review from status: {attempt['status']}")
    path_expansion_review = review_pending_path_expansions(
        conn,
        config,
        worker_run_id=attempt["worker_run_id"],
        actor=actor,
        team_lead_client=team_lead_client,
    )
    if path_expansion_review is not None:
        with transaction(conn):
            review_id = create_worker_review(conn, config, path_expansion_review, actor=actor)
            update_worker_attempt_review(
                conn,
                config,
                attempt_id=attempt_id,
                status=attempt_status_from_review(path_expansion_review),
                review_id=review_id,
                critique=critique_from_review(path_expansion_review),
                actor=actor,
            )
        return review_id
    triage = triage_worker_result(conn, config, worker_run_id=attempt["worker_run_id"], sprint_plan_id=sprint_plan_id)
    review = replace(local_review_from_triage(attempt["worker_run_id"], triage), reviewer_role=actor)
    with transaction(conn):
        review_id = create_worker_review(conn, config, review, actor=actor)
        update_worker_attempt_review(
            conn,
            config,
            attempt_id=attempt_id,
            status=attempt_status_from_review(review),
            review_id=review_id,
            critique=critique_from_review(review),
            actor=actor,
        )
    return review_id
