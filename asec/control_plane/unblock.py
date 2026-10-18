from __future__ import annotations

from asec.storage.types import DatabaseConnection

import asyncio
import sqlite3
from typing import Any

from asec.policies import async_unblock_policy_outcome
from asec.runtime.config import Config
from asec.worker.async_dispatch_jobs import (
    abandon_async_dispatch_job,
    get_async_dispatch_job,
    recover_running_async_dispatch_job,
    retry_failed_async_dispatch_job,
)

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
