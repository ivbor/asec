"""Local team-lead review flow for worker-subloop attempts."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from dataclasses import replace

from ..model_clients.base import ModelClient
from ..policies import worker_subloop_review_policy_outcome
from ..review.engineering_lead import triage_worker_result
from ..runtime.config import Config
from ..storage.db import transaction
from .storage.repositories import worker_subloops as subloop_repo
from .models import WorkerReviewCreate
from .subloop_attempts import update_worker_attempt_review
from .subloop_path_expansion_reviews import review_pending_path_expansions
from .subloop_reviews import attempt_status_from_review, critique_from_review, local_review_from_triage
from .worker_reviews import worker_review_for_run
from .workers import create_worker_review


async def review_worker_subloop_attempt(
    conn: DatabaseConnection,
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
    existing_review = worker_review_for_run(conn, attempt["worker_run_id"])
    if existing_review is not None:
        policy_outcome = existing_review.get("policy_outcome") or {}
        review = replace(
            WorkerReviewCreate(
                worker_run_id=attempt["worker_run_id"],
                verdict=existing_review["verdict"],
                findings=existing_review.get("findings", []),
                required_changes=existing_review.get("required_changes", []),
                tests_reviewed=existing_review.get("tests_reviewed", []),
                architecture_alignment=existing_review.get("architecture_alignment"),
                reviewer_role=existing_review.get("reviewer_role", actor),
                policy_outcome=policy_outcome,
            ),
            reviewer_role=actor,
        )
        with transaction(conn):
            update_worker_attempt_review(
                conn,
                config,
                attempt_id=attempt_id,
                status=attempt_status_from_review(review),
                review_id=existing_review["review_id"],
                critique=critique_from_review(review),
                policy_outcome=policy_outcome,
                actor=actor,
            )
        return existing_review["review_id"]
    path_expansion_review = await review_pending_path_expansions(
        conn,
        config,
        worker_run_id=attempt["worker_run_id"],
        actor=actor,
        team_lead_client=team_lead_client,
    )
    if path_expansion_review is not None:
        policy_outcome = worker_subloop_review_policy_outcome(
            verdict=path_expansion_review.verdict,
            reason="path expansion local review",
        )
        with transaction(conn):
            review_id = create_worker_review(
                conn,
                config,
                replace(path_expansion_review, policy_outcome=policy_outcome.to_dict()),
                actor=actor,
            )
            update_worker_attempt_review(
                conn,
                config,
                attempt_id=attempt_id,
                status=attempt_status_from_review(path_expansion_review),
                review_id=review_id,
                critique=critique_from_review(path_expansion_review),
                policy_outcome=policy_outcome.to_dict(),
                actor=actor,
            )
        return review_id
    triage = triage_worker_result(conn, config, worker_run_id=attempt["worker_run_id"], sprint_plan_id=sprint_plan_id)
    review = replace(local_review_from_triage(attempt["worker_run_id"], triage), reviewer_role=actor)
    policy_outcome = worker_subloop_review_policy_outcome(
        recommended_action=str(triage["recommended_action"]),
        verdict=review.verdict,
        reason=str(triage["reason"]),
    )
    with transaction(conn):
        review_id = create_worker_review(
            conn,
            config,
            replace(review, policy_outcome=policy_outcome.to_dict()),
            actor=actor,
        )
        update_worker_attempt_review(
            conn,
            config,
            attempt_id=attempt_id,
            status=attempt_status_from_review(review),
            review_id=review_id,
            critique=critique_from_review(review),
            policy_outcome=policy_outcome.to_dict(),
            actor=actor,
        )
    return review_id
