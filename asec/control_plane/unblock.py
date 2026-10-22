from __future__ import annotations

from asec.storage.types import DatabaseConnection

import asyncio
import json
import sqlite3
from typing import Any

from asec.policies import async_unblock_policy_outcome
from asec.control.ownership import is_owned_path
from asec.runtime.config import Config
from asec.worker.async_dispatch_jobs import (
    abandon_async_dispatch_job,
    get_async_dispatch_job,
    recover_running_async_dispatch_job,
    retry_failed_async_dispatch_job,
)
from asec.worker.storage.repositories import worker_dispatcher as dispatcher_repo
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.worker_teams import (
    append_worker_team_tasks,
    get_worker_team,
    get_worker_team_task,
)
from asec.worker.storage.repositories import worker_teams as worker_team_repo
from asec.planning.storage.repositories import team_plans as team_plan_repo
from asec.monitoring.artifacts import now
from asec.monitoring.audit import record_event

from .autonomy import apply_safe_review_decision
from .reviews import apply_worker_team_review_decision


def retry_async_dispatch(
    conn: DatabaseConnection,
    config: Config,
    *,
    job_id: str,
    actor: str = "operator",
) -> dict[str, Any]:
    retry_job_id = retry_failed_async_dispatch_job(conn, config, job_id, actor=actor)
    retry_job = get_async_dispatch_job(conn, retry_job_id)
    action = "retry_async_dispatch_job"
    reason = f"retry failed async dispatch job {job_id}"
    return {
        "applied": True,
        "action": action,
        "job_id": retry_job_id,
        "retry_of": job_id,
        "status": retry_job["status"],
        "policy_outcome": async_unblock_policy_outcome(action=action, reason=reason).to_dict(),
    }


def abandon_async_dispatch(
    conn: DatabaseConnection,
    config: Config,
    *,
    job_id: str,
    reason: str,
    actor: str = "operator",
) -> dict[str, Any]:
    abandon_async_dispatch_job(conn, config, job_id, reason=reason, actor=actor)
    abandoned_job = get_async_dispatch_job(conn, job_id)
    action = "abandon_async_dispatch_job"
    return {
        "applied": True,
        "action": action,
        "job_id": job_id,
        "status": abandoned_job["status"],
        "reason": reason,
        "policy_outcome": async_unblock_policy_outcome(action=action, reason=reason).to_dict(),
    }


def recover_async_dispatch(
    conn: DatabaseConnection,
    config: Config,
    *,
    job_id: str,
    reason: str,
    actor: str = "operator",
) -> dict[str, Any]:
    recovery_job_id = recover_running_async_dispatch_job(conn, config, job_id, reason=reason, actor=actor)
    recovery_job = get_async_dispatch_job(conn, recovery_job_id)
    action = "recover_async_dispatch_job"
    return {
        "applied": True,
        "action": action,
        "job_id": recovery_job_id,
        "recovery_of": job_id,
        "status": recovery_job["status"],
        "reason": reason,
        "policy_outcome": async_unblock_policy_outcome(action=action, reason=reason).to_dict(),
    }


def apply_safe_worker_review(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    actor: str = "autonomy",
) -> dict[str, Any]:
    result = apply_safe_review_decision(conn, config, worker_run_id=worker_run_id, actor=actor)
    return {"action": "apply_safe_worker_review", **result}


def apply_worker_team_review(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    decision: str | None = None,
    actor: str = "operator",
) -> dict[str, Any]:
    result = asyncio.run(apply_worker_team_review_decision(
        conn,
        config,
        worker_team_id=worker_team_id,
        decision=decision,
        actor=actor,
    ))
    return {"action": "apply_worker_team_review", **result}


def replan_parent(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    actor: str = "operator",
) -> dict[str, Any]:
    """Supersede the failed plan so the next dispatch creates a replacement DAG."""
    team = get_worker_team(conn, worker_team_id)
    task_id = str(team["task_id"])
    active_plan = team_plan_repo.get_active_team_plan(conn, task_id)
    if active_plan is not None:
        team_plan_repo.update_team_plan_status(conn, plan_id=str(active_plan["id"]), status="superseded")
    dispatcher_repo.set_task_status(conn, task_id=task_id, status="ready", updated_at=now())
    record_event(
        conn, config, actor=actor, event_type="task.parent_replan_requested", target_type="task", target_id=task_id,
        metadata={"worker_team_id": worker_team_id, "superseded_plan_id": active_plan["id"] if active_plan else None},
    )
    return {"applied": True, "action": "replan_parent", "task_id": task_id, "worker_team_id": worker_team_id,
            "superseded_plan_id": active_plan["id"] if active_plan else None, "task_status": "ready"}


def pivot_worker_team_slice(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    worker_team_task_id: str,
    replacement: WorkerTeamTaskSpec,
    reason: str,
    actor: str = "operator",
) -> dict[str, Any]:
    """Replace one terminal slice while preserving the rest of its team DAG.

    A pivot is deliberately not a retry: the caller supplies a new contract.
    The superseded slice stays in the lineage so its dependents remain blocked
    until the replacement succeeds.
    """
    if not reason.strip():
        raise ValueError("pivot reason is required")
    team = get_worker_team(conn, worker_team_id)
    if team["status"] not in {"blocked", "failed"}:
        raise ValueError("pivot_slice requires a terminal blocked or failed worker team")
    original = get_worker_team_task(conn, worker_team_task_id)
    if original["worker_team_id"] != worker_team_id:
        raise ValueError("worker team task does not belong to worker team")
    if original["status"] not in {"blocked", "failed"}:
        raise ValueError("pivot_slice requires a blocked or failed worker team task")
    if replacement.title == original["title"]:
        raise ValueError("pivot replacement title must differ from the superseded slice title")
    added_paths = [path for path in replacement.owned_paths if not is_owned_path(".", path, original["owned_paths"])]
    if added_paths:
        scope = team["metadata"].get("scope_expansion")
        approved = (
            isinstance(scope, dict)
            and scope.get("status") == "approved"
            and scope.get("worker_team_task_id") == worker_team_task_id
            and all(path in scope.get("requested_paths", []) for path in added_paths)
        )
        if not approved:
            raise ValueError("pivot replacement adds paths without approved slice scope expansion")

    metadata = dict(replacement.metadata)
    metadata.update(
        {
            "pivoted_from_worker_team_task_id": worker_team_task_id,
            "pivot_reason": reason,
            "pivoted_by": actor,
        }
    )
    replacement = WorkerTeamTaskSpec(
        title=replacement.title,
        goal=replacement.goal,
        owned_paths=replacement.owned_paths,
        acceptance_criteria=replacement.acceptance_criteria,
        test_expectations=replacement.test_expectations,
        dependencies=replacement.dependencies,
        assigned_role=replacement.assigned_role,
        metadata=metadata,
    )
    worker_team_repo.skip_worker_team_task_for_replan(
        conn,
        worker_team_task_id=worker_team_task_id,
        blocker=f"pivoted by operator: {reason}",
        completed_at=now(),
    )
    [replacement_task_id] = append_worker_team_tasks(
        conn, config, worker_team_id=worker_team_id, specs=[replacement], actor=actor
    )
    team_metadata = dict(team.get("metadata") or {})
    team_metadata.pop("operator_escalation", None)
    team_metadata.pop("parent_review", None)
    team_metadata.pop("pending_replan", None)
    team_metadata["last_slice_pivot"] = {
        "pivoted_worker_team_task_id": worker_team_task_id,
        "replacement_worker_team_task_id": replacement_task_id,
        "reason": reason,
        "actor": actor,
        "at": now(),
    }
    worker_team_repo.update_worker_team_metadata(
        conn, worker_team_id=worker_team_id, metadata_json=json.dumps(team_metadata, sort_keys=True)
    )
    worker_team_repo.reopen_worker_team(conn, worker_team_id=worker_team_id, status="planning")
    dispatcher_repo.set_task_status(conn, task_id=str(team["task_id"]), status="ready", updated_at=now())
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.slice_pivoted",
        target_type="worker_team_task",
        target_id=worker_team_task_id,
        metadata={
            "worker_team_id": worker_team_id,
            "replacement_worker_team_task_id": replacement_task_id,
            "reason": reason,
        },
    )
    return {
        "applied": True,
        "action": "pivot_slice",
        "worker_team_id": worker_team_id,
        "pivoted_worker_team_task_id": worker_team_task_id,
        "replacement_worker_team_task_id": replacement_task_id,
        "task_status": "ready",
    }


def retry_worker_team_slice(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    worker_team_task_id: str,
    reason: str,
    actor: str = "operator",
) -> dict[str, Any]:
    """Requeue one unchanged terminal slice without replacing its contract."""
    if not reason.strip():
        raise ValueError("retry reason is required")
    team = get_worker_team(conn, worker_team_id)
    if team["status"] not in {"blocked", "failed"}:
        raise ValueError("retry_slice requires a terminal blocked or failed worker team")
    task = get_worker_team_task(conn, worker_team_task_id)
    if task["worker_team_id"] != worker_team_id:
        raise ValueError("worker team task does not belong to worker team")
    if task["status"] not in {"blocked", "failed"}:
        raise ValueError("retry_slice requires a blocked or failed worker team task")
    metadata = dict(task.get("metadata") or {})
    metadata["last_operator_retry"] = {"reason": reason, "actor": actor, "at": now()}
    worker_team_repo.update_worker_team_task_metadata(
        conn, worker_team_task_id=worker_team_task_id, metadata_json=json.dumps(metadata, sort_keys=True)
    )
    worker_team_repo.reset_worker_team_task_for_retry(conn, worker_team_task_id=worker_team_task_id)
    team_metadata = dict(team.get("metadata") or {})
    team_metadata.pop("operator_escalation", None)
    team_metadata.pop("parent_review", None)
    team_metadata.pop("pending_replan", None)
    worker_team_repo.update_worker_team_metadata(
        conn, worker_team_id=worker_team_id, metadata_json=json.dumps(team_metadata, sort_keys=True)
    )
    worker_team_repo.reopen_worker_team(conn, worker_team_id=worker_team_id, status="planning")
    dispatcher_repo.set_task_status(conn, task_id=str(team["task_id"]), status="ready", updated_at=now())
    record_event(
        conn, config, actor=actor, event_type="worker_team.slice_retried", target_type="worker_team_task",
        target_id=worker_team_task_id, metadata={"worker_team_id": worker_team_id, "reason": reason},
    )
    return {"applied": True, "action": "retry_slice", "worker_team_id": worker_team_id,
            "worker_team_task_id": worker_team_task_id, "task_status": "ready"}
