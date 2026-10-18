from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from typing import Any

from asec.runtime.config import Config
from asec.worker.models import WorkerDecisionCreate
from asec.worker.worker_teams import apply_worker_team_parent_review, get_worker_team
from asec.worker.workers import decide_worker_run, get_worker_run


def apply_worker_run_decision(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    decision: str,
    reason: str,
    actor: str = "operator",
) -> dict[str, Any]:
    approval_id = decide_worker_run(
        conn,
        config,
        WorkerDecisionCreate(
            worker_run_id=worker_run_id,
            decision=decision,
            actor=actor,
            reason=reason,
        ),
    )
    worker_run = get_worker_run(conn, worker_run_id)
    return {
        "applied": True,
        "approval_id": approval_id,
        "decision": decision,
        "worker_run_id": worker_run_id,
        "worker_run_status": worker_run["status"],
        "task_id": worker_run["task_id"],
    }


async def apply_worker_team_review_decision(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    decision: str | None = None,
    actor: str = "operator",
) -> dict[str, Any]:
    team = get_worker_team(conn, worker_team_id)
    last_decision = team["metadata"].get("last_parent_review_decision")
    if not team["metadata"].get("parent_review") and isinstance(last_decision, dict):
        previous_decision = last_decision.get("decision")
        if decision is None or decision == previous_decision:
            return {
                "applied": False,
                "idempotent": True,
                "decision": previous_decision,
                "recommended_action": previous_decision,
                "task_id": team["task_id"],
                "worker_team_id": worker_team_id,
                "reason": "worker team review decision was already applied",
            }
    review = await apply_worker_team_parent_review(
        conn,
        config,
        worker_team_id=worker_team_id,
        decision=decision,
        actor=actor,
    )
    selected_decision = decision or str(review["recommended_action"])
    return {
        "applied": True,
        "decision": selected_decision,
        "recommended_action": review.get("recommended_action"),
        "policy_outcome": review.get("policy_outcome"),
        "retry_internal_task_ids": list(review.get("retry_internal_task_ids", [])),
        "task_id": review.get("task_id"),
        "worker_team_id": worker_team_id,
    }
