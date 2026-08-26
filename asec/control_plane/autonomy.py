from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
from typing import Any

from asec.policies import policy_kind, safe_review_policy_outcome
from asec.runtime.config import Config
from asec.worker.workers import get_worker_run

from .reviews import apply_worker_run_decision


def apply_safe_review_decision(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    actor: str = "autonomy",
) -> dict[str, Any]:
    """Apply conservative review decisions that do not need human judgment."""
    worker_run = get_worker_run(conn, worker_run_id)
    if worker_run["status"] in {"accepted", "changes_requested", "rejected"}:
        return {
            "applied": False,
            "idempotent": True,
            "worker_run_id": worker_run_id,
            "worker_run_status": worker_run["status"],
            "reason": "worker run decision was already applied",
        }
    review = conn.execute(
        """
        SELECT r.verdict, wr.policy_outcome
        FROM worker_reviews wr
        JOIN reviews r ON r.id = wr.review_id
        WHERE wr.worker_run_id = ?
        ORDER BY r.created_at DESC
        LIMIT 1
        """,
        (worker_run_id,),
    ).fetchone()
    if review is None:
        reason = "worker run has no review"
        return {
            "applied": False,
            "worker_run_id": worker_run_id,
            "reason": reason,
            "policy_outcome": safe_review_policy_outcome(verdict=None, applied=False, reason=reason).to_dict(),
        }
    verdict = review["verdict"]
    review_policy_outcome = _review_policy_outcome(review)
    review_policy_kind = policy_kind(review_policy_outcome)
    if review_policy_kind == "accept":
        reason = "safe policy accepted approved worker result"
        result = apply_worker_run_decision(
            conn,
            config,
            worker_run_id=worker_run_id,
            decision="accept",
            reason=reason,
            actor=actor,
        )
        return {
            **result,
            "policy_outcome": safe_review_policy_outcome(verdict=verdict, applied=True, reason=reason).to_dict(),
            "review_policy_outcome": review_policy_outcome,
        }
    if review_policy_kind in {"request_changes", "retryable_block", "hard_block", "needs_pm", "needs_capability"}:
        reason = f"safe policy requested changes for review policy outcome: {review_policy_kind}"
        result = apply_worker_run_decision(
            conn,
            config,
            worker_run_id=worker_run_id,
            decision="request_changes",
            reason=reason,
            actor=actor,
        )
        return {
            **result,
            "policy_outcome": safe_review_policy_outcome(verdict=verdict, applied=True, reason=reason).to_dict(),
            "review_policy_outcome": review_policy_outcome,
        }
    reason = f"review policy outcome is not covered by safe policy: {review_policy_kind or verdict}"
    return {
        "applied": False,
        "worker_run_id": worker_run_id,
        "reason": reason,
        "policy_outcome": safe_review_policy_outcome(verdict=verdict, applied=False, reason=reason).to_dict(),
        "review_policy_outcome": review_policy_outcome,
    }


def _review_policy_outcome(review: sqlite3.Row) -> dict[str, Any]:
    try:
        outcome = json.loads(review["policy_outcome"] or "{}")
    except (TypeError, ValueError):
        return {}
    return outcome if isinstance(outcome, dict) else {}
