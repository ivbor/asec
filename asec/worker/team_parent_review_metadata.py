from __future__ import annotations

import json
from typing import Any

from asec.storage.types import DatabaseConnection

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from .storage.repositories import worker_dispatcher as dispatcher_repo
from .storage.repositories import worker_teams as team_repo


TERMINAL_PARENT_REVIEW_BLOCK_DECISIONS = {
    "blocked_stale_retry_loop",
    "blocked_state_change_required",
    "blocked_replan_validation_after_feedback",
}


def record_parent_review_decision(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    decision: str,
    review: dict[str, Any],
    actor: str,
    retry_internal_task_ids: list[str] | None = None,
) -> None:
    row = team_repo.get_worker_team_metadata(conn, worker_team_id)
    if row is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    metadata = json.loads(row["metadata"])
    history = list(metadata.get("parent_review_history", []))
    applied = {
        "decision": decision,
        "review": review,
        "policy_outcome": review.get("policy_outcome"),
        "retry_internal_task_ids": retry_internal_task_ids or [],
        "applied_at": now(),
        "actor": actor,
    }
    history.append(applied)
    metadata["parent_review_history"] = history
    metadata["last_parent_review_decision"] = applied
    metadata.pop("parent_review", None)
    if decision in {"accept", *TERMINAL_PARENT_REVIEW_BLOCK_DECISIONS}:
        metadata.pop("pending_replan", None)
    team_repo.update_worker_team_metadata(
        conn,
        worker_team_id=worker_team_id,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.parent_review.decision_applied",
        target_type="worker_team",
        target_id=worker_team_id,
        metadata={
            "decision": decision,
            "recommended_action": review.get("recommended_action"),
            "policy_outcome": review.get("policy_outcome"),
            "retry_internal_task_ids": retry_internal_task_ids or [],
        },
    )
    if decision in TERMINAL_PARENT_REVIEW_BLOCK_DECISIONS:
        task_id = review.get("task_id")
        if isinstance(task_id, str) and task_id:
            ensure_parent_task_blocked_after_terminal_team_block(
                conn,
                config,
                task_id=task_id,
                actor=actor,
                reason=decision,
            )


def ensure_parent_task_needs_review_after_team_acceptance(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    worker_team_id: str | None = None,
    actor: str,
) -> bool:
    if worker_team_id is not None and _has_open_parent_validation_task(conn, worker_team_id):
        return False
    task = dispatcher_repo.get_task_status(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    if task["status"] not in {"ready", "running"}:
        return False
    dispatcher_repo.set_task_status(conn, task_id=task_id, status="needs_review", updated_at=now())
    record_event(
        conn,
        config,
        actor=actor,
        event_type="task.transitioned",
        target_type="task",
        target_id=task_id,
        metadata={"from": task["status"], "to": "needs_review", "reason": "worker_team_parent_review_accepted"},
    )
    return True


def ensure_parent_task_blocked_after_terminal_team_block(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    actor: str,
    reason: str,
) -> bool:
    task = dispatcher_repo.get_task_status(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    if task["status"] not in {"ready", "running"}:
        return False
    dispatcher_repo.set_task_status(conn, task_id=task_id, status="blocked", updated_at=now())
    record_event(
        conn,
        config,
        actor=actor,
        event_type="task.transitioned",
        target_type="task",
        target_id=task_id,
        metadata={"from": task["status"], "to": "blocked", "reason": reason},
    )
    return True


def _has_open_parent_validation_task(conn: DatabaseConnection, worker_team_id: str) -> bool:
    for row in team_repo.list_all_worker_team_tasks(conn, worker_team_id):
        if row["status"] not in {"pending", "running"}:
            continue
        try:
            metadata = json.loads(row["metadata"] or "{}")
        except (TypeError, json.JSONDecodeError, KeyError, IndexError):
            metadata = {}
        if metadata.get("validation_scope") == "parent":
            return True
    return False


def record_pending_replan(
    conn: DatabaseConnection,
    *,
    worker_team_id: str,
    retry_internal_task_ids: list[str],
    review: dict[str, Any],
    actor: str,
) -> None:
    row = team_repo.get_worker_team_metadata(conn, worker_team_id)
    if row is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    metadata = json.loads(row["metadata"])
    metadata["pending_replan"] = {
        "retry_internal_task_ids": retry_internal_task_ids,
        "review": review,
        "requested_at": now(),
        "requested_by": actor,
    }
    team_repo.update_worker_team_metadata(
        conn,
        worker_team_id=worker_team_id,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )


def clear_pending_replan(
    conn: DatabaseConnection,
    *,
    worker_team_id: str,
    replan_status: str,
    model_invocation_id: str | None = None,
    replacement_task_ids: list[str] | None = None,
) -> None:
    row = team_repo.get_worker_team_metadata(conn, worker_team_id)
    if row is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    metadata = json.loads(row["metadata"])
    pending = metadata.pop("pending_replan", None)
    history = list(metadata.get("replan_history", []))
    history.append(
        {
            "status": replan_status,
            "pending_replan": pending,
            "model_invocation_id": model_invocation_id,
            "replacement_task_ids": replacement_task_ids or [],
            "completed_at": now(),
        }
    )
    metadata["replan_history"] = history
    team_repo.update_worker_team_metadata(
        conn,
        worker_team_id=worker_team_id,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )
