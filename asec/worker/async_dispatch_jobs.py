"""Persisted lifecycle records for async worker dispatch jobs."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
import asyncio
from dataclasses import dataclass, field
from collections.abc import Awaitable, Callable
from typing import Any

from asec.monitoring.artifacts import now
from asec.monitoring.audit import record_event
from asec.runtime.config import Config
from asec.storage.db import connect, transaction
from asec.tools.locks import list_locks, release_locks

from .storage.repositories import worker_dispatcher as dispatcher_repo
from .worker_dispatcher import ClientFactory


@dataclass(frozen=True)
class AsyncDispatchJobCreate:
    project_id: str | None = None
    sprint_plan_id: str | None = None
    dispatch_options: dict[str, Any] = field(default_factory=dict)
    requested_by: str = "orchestrator"
    metadata: dict[str, Any] = field(default_factory=dict)
    a2a_task_id: str | None = None
    a2a_lease_seconds: int = 3600


@dataclass(frozen=True)
class AsyncDispatchJobExecutionResult:
    job_id: str
    status: str
    dispatch_result: Any | None = None
    error: str | None = None


@dataclass(frozen=True)
class AsyncDispatchScheduleResult:
    scheduled_job_ids: list[str]
    skipped_job_ids: list[str] = field(default_factory=list)
    tasks: list[asyncio.Task[None]] = field(default_factory=list, repr=False, compare=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "scheduled_job_ids": self.scheduled_job_ids,
            "skipped_job_ids": self.skipped_job_ids,
        }


JobRunner = Callable[[Config, str, ClientFactory, ClientFactory, str], Awaitable[None]]


def create_async_dispatch_job(
    conn: DatabaseConnection,
    config: Config,
    create: AsyncDispatchJobCreate,
    *,
    actor: str = "orchestrator",
) -> str:
    job_id = str(uuid.uuid4())
    with transaction(conn):
        metadata = dict(create.metadata)
        if create.a2a_task_id is not None:
            lease = _claim_a2a_task_for_async_job(
                conn,
                config,
                task_id=create.a2a_task_id,
                job_id=job_id,
                actor=actor,
                lease_seconds=create.a2a_lease_seconds,
            )
            metadata["a2a"] = _a2a_job_metadata(create.a2a_task_id, job_id, lease)
        dispatcher_repo.insert_async_dispatch_job(
            conn,
            job_id=job_id,
            project_id=create.project_id,
            sprint_plan_id=create.sprint_plan_id,
            dispatch_options_json=json.dumps(create.dispatch_options, sort_keys=True),
            requested_by=create.requested_by,
            created_at=now(),
            metadata_json=json.dumps(metadata, sort_keys=True),
        )
        record_event(
            conn,
            config,
            actor=actor,
            event_type="async_dispatch_job.queued",
            target_type="async_dispatch_job",
            target_id=job_id,
            metadata={
                "project_id": create.project_id,
                "sprint_plan_id": create.sprint_plan_id,
                "requested_by": create.requested_by,
                "a2a_task_id": create.a2a_task_id,
            },
        )
    return job_id


async def execute_async_dispatch_job(
    conn: DatabaseConnection,
    config: Config,
    job_id: str,
    *,
    client_factory: ClientFactory,
    team_lead_client_factory: ClientFactory,
    actor: str = "orchestrator",
) -> AsyncDispatchJobExecutionResult:
    from .worker_dispatcher import dispatch_parallel_workers_async

    job = get_async_dispatch_job(conn, job_id)
    if job["status"] != "queued":
        raise ValueError(f"async dispatch job must be queued before execution: {job_id}")
    options = job["dispatch_options"]
    mark_async_dispatch_job_started(
        conn,
        config,
        job_id,
        actor=actor,
        metadata={"project_id": job["project_id"], "sprint_plan_id": job["sprint_plan_id"]},
    )
    try:
        dispatch_result = await dispatch_parallel_workers_async(
            conn,
            config,
            client_factory=client_factory,
            team_lead_client_factory=team_lead_client_factory,
            task_ids=options.get("task_ids"),
            project_id=job["project_id"],
            sprint_plan_id=job["sprint_plan_id"],
            max_workers=int(options.get("max_workers", 2)),
            actor=actor,
            execute_metadata=options.get("execute_metadata"),
            isolate_worktrees=bool(options.get("isolate_worktrees", True)),
            enforce_tool_loop=bool(options.get("enforce_tool_loop", True)),
            max_tool_rounds=int(options.get("max_tool_rounds", 3)),
            dispatch_lock_owner_id=job_id,
        )
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        mark_async_dispatch_job_failed(conn, config, job_id, error=error, actor=actor)
        raise
    mark_async_dispatch_job_completed(
        conn,
        config,
        job_id,
        sprint_worker_run_id=dispatch_result.sprint_worker_run_id,
        actor=actor,
        metadata={"task_result_count": len(dispatch_result.task_results)},
    )
    complete_a2a_task_for_async_dispatch_job(conn, config, job_id, actor=actor)
    return AsyncDispatchJobExecutionResult(job_id=job_id, status="completed", dispatch_result=dispatch_result)


async def execute_next_queued_async_dispatch_job(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None = None,
    client_factory: ClientFactory,
    team_lead_client_factory: ClientFactory,
    actor: str = "orchestrator",
) -> AsyncDispatchJobExecutionResult | None:
    jobs = list_async_dispatch_jobs(conn, project_id=project_id, status="queued")
    if not jobs:
        return None
    return await execute_async_dispatch_job(
        conn,
        config,
        jobs[0]["id"],
        client_factory=client_factory,
        team_lead_client_factory=team_lead_client_factory,
        actor=actor,
    )


async def schedule_queued_async_dispatch_jobs(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None = None,
    client_factory: ClientFactory,
    team_lead_client_factory: ClientFactory,
    actor: str = "orchestrator",
    limit: int = 1,
    job_runner: JobRunner | None = None,
) -> AsyncDispatchScheduleResult:
    if limit < 1:
        raise ValueError("async dispatch schedule limit must be at least 1")
    jobs = list_async_dispatch_jobs(conn, project_id=project_id, status="queued")
    selected = jobs[:limit]
    runner = job_runner or _run_async_dispatch_job_with_own_connection
    tasks: list[asyncio.Task[None]] = []
    for job in selected:
        tasks.append(asyncio.create_task(runner(config, job["id"], client_factory, team_lead_client_factory, actor)))
    return AsyncDispatchScheduleResult(
        scheduled_job_ids=[job["id"] for job in selected],
        skipped_job_ids=[job["id"] for job in jobs[limit:]],
        tasks=tasks,
    )


async def _run_async_dispatch_job_with_own_connection(
    config: Config,
    job_id: str,
    client_factory: ClientFactory,
    team_lead_client_factory: ClientFactory,
    actor: str,
) -> None:
    conn = connect(config)
    try:
        await execute_async_dispatch_job(
            conn,
            config,
            job_id,
            client_factory=client_factory,
            team_lead_client_factory=team_lead_client_factory,
            actor=actor,
        )
        conn.commit()
    except Exception:
        conn.commit()
    finally:
        conn.close()


def get_async_dispatch_job(conn: DatabaseConnection, job_id: str) -> dict[str, Any]:
    row = dispatcher_repo.get_async_dispatch_job(conn, job_id)
    if row is None:
        raise ValueError(f"async dispatch job not found: {job_id}")
    return _job_dict(row)


def list_async_dispatch_jobs(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[str] = []
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    return [_job_dict(row) for row in dispatcher_repo.list_async_dispatch_jobs(conn, clauses=clauses, params=params)]


def count_async_dispatch_jobs(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    status: str | None = None,
) -> int:
    clauses: list[str] = []
    params: list[str] = []
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    return dispatcher_repo.count_async_dispatch_jobs(conn, clauses=clauses, params=params)


def retry_failed_async_dispatch_job(
    conn: DatabaseConnection,
    config: Config,
    job_id: str,
    *,
    actor: str = "orchestrator",
) -> str:
    failed_job = get_async_dispatch_job(conn, job_id)
    for existing in list_async_dispatch_jobs(conn):
        if existing["metadata"].get("retry_of") == job_id:
            return str(existing["id"])
    if failed_job["status"] != "failed":
        raise ValueError(f"async dispatch job retry requires failed status: {job_id}")
    retry_job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(
            project_id=failed_job["project_id"],
            sprint_plan_id=failed_job["sprint_plan_id"],
            dispatch_options=failed_job["dispatch_options"],
            requested_by=actor,
            metadata={
                "retry_of": job_id,
                "retry_reason": failed_job["error"],
                "source": "async_dispatch_job.retry",
            },
        ),
        actor=actor,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="async_dispatch_job.retry_queued",
        target_type="async_dispatch_job",
        target_id=retry_job_id,
        metadata={"retry_of": job_id},
    )
    return retry_job_id


def abandon_async_dispatch_job(
    conn: DatabaseConnection,
    config: Config,
    job_id: str,
    *,
    reason: str,
    actor: str = "orchestrator",
) -> None:
    job = get_async_dispatch_job(conn, job_id)
    if job["status"] == "abandoned":
        return
    if job["status"] not in {"queued", "running", "failed"}:
        raise ValueError(f"async dispatch job abandon requires queued, running, or failed status: {job_id}")
    metadata = {
        "abandoned_from_status": job["status"],
        "reason": reason,
        "source": "async_dispatch_job.abandon",
    }
    if job["error"]:
        metadata["original_error"] = job["error"]
    dispatcher_repo.mark_async_dispatch_job_abandoned(
        conn,
        job_id=job_id,
        error=f"abandoned: {reason}",
        completed_at=now(),
        metadata_json=json.dumps(metadata, sort_keys=True),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="async_dispatch_job.abandoned",
        target_type="async_dispatch_job",
        target_id=job_id,
        metadata=metadata,
    )


def recover_running_async_dispatch_job(
    conn: DatabaseConnection,
    config: Config,
    job_id: str,
    *,
    reason: str,
    actor: str = "orchestrator",
) -> str:
    for existing in list_async_dispatch_jobs(conn):
        if existing["metadata"].get("recovery_of") == job_id:
            _release_recoverable_dispatch_locks(conn, job_id=job_id, actor=actor)
            return str(existing["id"])
    running_job = get_async_dispatch_job(conn, job_id)
    if running_job["status"] != "running":
        raise ValueError(f"async dispatch job recovery requires running status: {job_id}")
    abandon_async_dispatch_job(conn, config, job_id, reason=reason, actor=actor)
    _release_recoverable_dispatch_locks(conn, job_id=job_id, actor=actor)
    recovery_job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(
            project_id=running_job["project_id"],
            sprint_plan_id=running_job["sprint_plan_id"],
            dispatch_options=running_job["dispatch_options"],
            requested_by=actor,
            metadata={
                "recovery_of": job_id,
                "recovery_reason": reason,
                "source": "async_dispatch_job.recover",
            },
        ),
        actor=actor,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="async_dispatch_job.recovery_queued",
        target_type="async_dispatch_job",
        target_id=recovery_job_id,
        metadata={"recovery_of": job_id},
    )
    return recovery_job_id


def _release_recoverable_dispatch_locks(
    conn: DatabaseConnection,
    *,
    job_id: str,
    actor: str,
) -> None:
    """Release locks whose owner is unambiguously the abandoned job."""
    suffix = f":async-parallel-dispatch:{job_id}"
    locks_by_owner: dict[str, list[str]] = {}
    for row in list_locks(conn):
        owner = str(row["owner"])
        if owner.endswith(suffix):
            locks_by_owner.setdefault(owner, []).append(str(row["key"]))
    for owner, keys in locks_by_owner.items():
        release_locks(conn, keys, owner, actor=actor, source="async_dispatch_job.recover")


def mark_async_dispatch_job_started(
    conn: DatabaseConnection,
    config: Config,
    job_id: str,
    *,
    actor: str = "orchestrator",
    metadata: dict[str, Any] | None = None,
) -> None:
    persisted_metadata = _transition_metadata(conn, job_id, metadata)
    dispatcher_repo.mark_async_dispatch_job_started(
        conn,
        job_id=job_id,
        started_at=now(),
        metadata_json=json.dumps(persisted_metadata, sort_keys=True),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="async_dispatch_job.started",
        target_type="async_dispatch_job",
        target_id=job_id,
        metadata=persisted_metadata,
    )
    _commit_best_effort(conn)


def mark_async_dispatch_job_completed(
    conn: DatabaseConnection,
    config: Config,
    job_id: str,
    *,
    sprint_worker_run_id: str,
    actor: str = "orchestrator",
    metadata: dict[str, Any] | None = None,
) -> None:
    persisted_metadata = _transition_metadata(conn, job_id, metadata)
    dispatcher_repo.mark_async_dispatch_job_completed(
        conn,
        job_id=job_id,
        sprint_worker_run_id=sprint_worker_run_id,
        completed_at=now(),
        metadata_json=json.dumps(persisted_metadata, sort_keys=True),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="async_dispatch_job.completed",
        target_type="async_dispatch_job",
        target_id=job_id,
        metadata={"sprint_worker_run_id": sprint_worker_run_id, **persisted_metadata},
    )
    _commit_best_effort(conn)


def mark_async_dispatch_job_failed(
    conn: DatabaseConnection,
    config: Config,
    job_id: str,
    *,
    error: str,
    actor: str = "orchestrator",
    metadata: dict[str, Any] | None = None,
) -> None:
    persisted_metadata = _transition_metadata(conn, job_id, metadata)
    dispatcher_repo.mark_async_dispatch_job_failed(
        conn,
        job_id=job_id,
        error=error,
        completed_at=now(),
        metadata_json=json.dumps(persisted_metadata, sort_keys=True),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="async_dispatch_job.failed",
        target_type="async_dispatch_job",
        target_id=job_id,
        metadata={"error": error, **persisted_metadata},
    )
    _commit_best_effort(conn)


def _commit_best_effort(conn: DatabaseConnection) -> None:
    try:
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        raise


def complete_a2a_task_for_async_dispatch_job(
    conn: DatabaseConnection,
    config: Config,
    job_id: str,
    *,
    actor: str = "orchestrator",
    message_text: str | None = None,
) -> dict[str, Any] | None:
    job = get_async_dispatch_job(conn, job_id)
    a2a = job["metadata"].get("a2a")
    if not isinstance(a2a, dict):
        return None
    task_id = a2a.get("task_id")
    lease_token = a2a.get("lease_token")
    if not isinstance(task_id, str) or not isinstance(lease_token, str):
        raise ValueError(f"async dispatch job has incomplete A2A ownership metadata: {job_id}")
    task = _a2a_service(conn, config, actor=actor).complete_claimed_task(
        task_id,
        lease_token=lease_token,
        message_text=message_text or f"Async dispatch job {job_id} completed.",
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="async_dispatch_job.a2a_task_completed",
        target_type="async_dispatch_job",
        target_id=job_id,
        metadata={"a2a_task_id": task_id},
    )
    return task


def _job_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["dispatch_options"] = json.loads(data["dispatch_options"])
    data["metadata"] = json.loads(data["metadata"])
    return data


def _claim_a2a_task_for_async_job(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    job_id: str,
    actor: str,
    lease_seconds: int,
) -> dict[str, Any]:
    return _a2a_service(conn, config, actor=actor).claim_task(
        task_id,
        owner=f"async_dispatch_job:{job_id}",
        lease_seconds=lease_seconds,
    )


def _a2a_service(conn: DatabaseConnection, config: Config, *, actor: str):
    from asec.application import AsecApplication, runtime_ports_from_context
    from asec.application.a2a import A2aTaskService
    from asec.runtime.app import AppContext

    app_context = AppContext(config)
    return A2aTaskService(AsecApplication(runtime_ports_from_context(app_context, conn, actor=actor)))


def _a2a_job_metadata(task_id: str, job_id: str, claim: dict[str, Any]) -> dict[str, Any]:
    lease = claim.get("lease") if isinstance(claim.get("lease"), dict) else {}
    return {
        "task_id": task_id,
        "lease_owner": f"async_dispatch_job:{job_id}",
        "lease_token": lease.get("token"),
        "lease_acquired_at": lease.get("acquiredAt"),
        "lease_expires_at": lease.get("expiresAt"),
    }


def _transition_metadata(conn: DatabaseConnection, job_id: str, metadata: dict[str, Any] | None) -> dict[str, Any]:
    incoming = dict(metadata or {})
    current = get_async_dispatch_job(conn, job_id)["metadata"]
    if isinstance(current.get("a2a"), dict):
        return {**current, **incoming, "a2a": current["a2a"]}
    return incoming
