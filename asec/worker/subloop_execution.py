"""Worker-subloop execution and retry state machine.

This module owns the bounded local loop inside a worker-team task: create or
resume a subloop, execute a worker attempt, run local team-lead review, retry
with critique when requested, and return only when the subloop is terminal.
"""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from typing import Any

from ..model_clients.base import AsyncModelClient, ModelClient
from ..runtime.config import Config
from ..storage.db import transaction
from ..tools.storage.repositories import allowlist as allowlist_repo
from ..tracing import TraceContext, TraceEventCreate, record_trace_event
from .subloop_attempts import counted_worker_attempt_count, is_policy_only_attempt, list_worker_attempts, record_worker_attempt
from .subloop_lifecycle import (
    complete_worker_subloop,
    create_worker_subloop,
    get_worker_subloop,
    prepare_task_for_subloop_retry,
)
from .subloop_local_review import review_worker_subloop_attempt
from .subloop_results import WorkerSubloopAttemptExecutionResult, WorkerSubloopRunResult
from .subloop_retry import retry_plan
from .subloop_reviews import attempt_status_from_execution
from .worker_execution import execute_worker_task, execute_worker_task_async

def execute_worker_subloop_attempt(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    client: ModelClient,
    worker_subloop_id: str | None = None,
    plan: str | dict[str, Any] | list[Any] | None = None,
    actor: str = "worker",
    started_by: str = "orchestrator",
    metadata: dict[str, Any] | None = None,
    concurrent_owned_paths: list[str] | None = None,
    isolate_worktree: bool = False,
    worktree_base_ref: str = "HEAD",
    enforce_tool_loop: bool = True,
    max_tool_rounds: int = 3,
    trace_context: TraceContext | None = None,
) -> WorkerSubloopAttemptExecutionResult:
    if worker_subloop_id is None:
        with transaction(conn):
            worker_subloop_id = create_worker_subloop(
                conn,
                config,
                task_id=task_id,
                started_by=started_by,
                metadata={"mode": "subloop_execution", **(metadata or {})},
                actor=started_by,
            )
    else:
        subloop = get_worker_subloop(conn, worker_subloop_id)
        if subloop["task_id"] != task_id:
            raise ValueError("worker subloop does not belong to task")
        if subloop["status"] not in {"created", "running"}:
            raise ValueError(f"worker subloop is not executable from status: {subloop['status']}")

    execution = execute_worker_task(
        conn,
        config,
        task_id=task_id,
        client=client,
        plan=plan,
        actor=actor,
        started_by=started_by,
        metadata={"mode": "subloop_attempt", "worker_subloop_id": worker_subloop_id, **(metadata or {})},
        concurrent_owned_paths=concurrent_owned_paths,
        isolate_worktree=isolate_worktree,
        worktree_base_ref=worktree_base_ref,
        enforce_tool_loop=enforce_tool_loop,
        max_tool_rounds=max_tool_rounds,
        trace_context=trace_context,
    )
    attempt_status = attempt_status_from_execution(execution)
    with transaction(conn):
        attempt_id = record_worker_attempt(
            conn,
            config,
            worker_subloop_id=worker_subloop_id,
            worker_run_id=execution.worker_run_id,
            status=attempt_status,
            metadata={
                **(metadata or {}),
                "result_ref": execution.result_ref,
                "changed_files": execution.changed_files,
                "failure_count": len(execution.failures),
                "failures": execution.failures,
                "model_invocation_ids": execution.model_invocation_ids,
                "exit_code": execution.exit_code,
            },
            actor=started_by,
        )
    return WorkerSubloopAttemptExecutionResult(
        worker_subloop_id=worker_subloop_id,
        worker_attempt_id=attempt_id,
        worker_execution=execution,
        attempt_status=attempt_status,
    )


async def execute_worker_subloop_attempt_async(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    client: ModelClient | AsyncModelClient,
    worker_subloop_id: str | None = None,
    plan: str | dict[str, Any] | list[Any] | None = None,
    actor: str = "worker",
    started_by: str = "orchestrator",
    metadata: dict[str, Any] | None = None,
    concurrent_owned_paths: list[str] | None = None,
    isolate_worktree: bool = False,
    worktree_base_ref: str = "HEAD",
    enforce_tool_loop: bool = False,
    max_tool_rounds: int = 3,
    trace_context: TraceContext | None = None,
) -> WorkerSubloopAttemptExecutionResult:
    if worker_subloop_id is None:
        with transaction(conn):
            worker_subloop_id = create_worker_subloop(
                conn,
                config,
                task_id=task_id,
                started_by=started_by,
                metadata={"mode": "async_subloop_execution", **(metadata or {})},
                actor=started_by,
            )
    else:
        subloop = get_worker_subloop(conn, worker_subloop_id)
        if subloop["task_id"] != task_id:
            raise ValueError("worker subloop does not belong to task")
        if subloop["status"] not in {"created", "running"}:
            raise ValueError(f"worker subloop is not executable from status: {subloop['status']}")

    attempt_context = trace_context or TraceContext.new_graph_run(task_id=task_id)
    record_trace_event(
        conn,
        TraceEventCreate(
            event_type="worker_subloop.attempt.started",
            actor=started_by,
            source="worker_subloop.async_attempt",
            summary=f"Async worker subloop attempt started: {worker_subloop_id}",
            context=attempt_context,
            target_type="worker_subloop",
            target_id=worker_subloop_id,
            status="started",
            metadata={"task_id": task_id, "execution_mode": "async"},
        ),
    )
    try:
        execution = await execute_worker_task_async(
            conn,
            config,
            task_id=task_id,
            client=client,
            plan=plan,
            actor=actor,
            started_by=started_by,
            metadata={"mode": "async_subloop_attempt", "worker_subloop_id": worker_subloop_id, **(metadata or {})},
            concurrent_owned_paths=concurrent_owned_paths,
            isolate_worktree=isolate_worktree,
            worktree_base_ref=worktree_base_ref,
            enforce_tool_loop=enforce_tool_loop,
            max_tool_rounds=max_tool_rounds,
            trace_context=attempt_context,
        )
        attempt_status = attempt_status_from_execution(execution)
        with transaction(conn):
            attempt_id = record_worker_attempt(
                conn,
                config,
                worker_subloop_id=worker_subloop_id,
                worker_run_id=execution.worker_run_id,
                status=attempt_status,
                metadata={
                    **(metadata or {}),
                    "result_ref": execution.result_ref,
                    "changed_files": execution.changed_files,
                    "failure_count": len(execution.failures),
                    "failures": execution.failures,
                    "model_invocation_ids": execution.model_invocation_ids,
                    "exit_code": execution.exit_code,
                    "execution_mode": "async",
                },
                actor=started_by,
            )
        record_trace_event(
            conn,
            TraceEventCreate(
                event_type="worker_subloop.attempt.finished",
                actor=started_by,
                source="worker_subloop.async_attempt",
                summary=f"Async worker subloop attempt finished: {worker_subloop_id}",
                context=attempt_context,
                target_type="worker_attempt",
                target_id=attempt_id,
                status=attempt_status,
                metadata={
                    "task_id": task_id,
                    "worker_run_id": execution.worker_run_id,
                    "worker_subloop_id": worker_subloop_id,
                    "execution_mode": "async",
                },
            ),
        )
    except Exception as exc:
        record_trace_event(
            conn,
            TraceEventCreate(
                event_type="worker_subloop.attempt.failed",
                actor=started_by,
                source="worker_subloop.async_attempt",
                summary=f"Async worker subloop attempt failed: {worker_subloop_id}",
                context=attempt_context,
                target_type="worker_subloop",
                target_id=worker_subloop_id,
                status="failed",
                metadata={"task_id": task_id, "error": f"{type(exc).__name__}: {exc}", "execution_mode": "async"},
            ),
        )
        raise
    return WorkerSubloopAttemptExecutionResult(
        worker_subloop_id=worker_subloop_id,
        worker_attempt_id=attempt_id,
        worker_execution=execution,
        attempt_status=attempt_status,
    )


def run_worker_subloop_until_terminal(
    conn: DatabaseConnection,
    config: Config,
    *,
    client: ModelClient,
    task_id: str | None = None,
    worker_subloop_id: str | None = None,
    plan: str | dict[str, Any] | list[Any] | None = None,
    sprint_plan_id: str | None = None,
    actor: str = "worker",
    started_by: str = "orchestrator",
    review_actor: str = "engineering_lead",
    metadata: dict[str, Any] | None = None,
    concurrent_owned_paths: list[str] | None = None,
    isolate_worktree: bool = False,
    worktree_base_ref: str = "HEAD",
    enforce_tool_loop: bool = True,
    max_tool_rounds: int = 3,
    team_lead_client: ModelClient | None = None,
    trace_context: TraceContext | None = None,
) -> WorkerSubloopRunResult:
    if worker_subloop_id is None and task_id is None:
        raise ValueError("worker subloop run requires task_id or worker_subloop_id")
    if worker_subloop_id is not None:
        subloop = get_worker_subloop(conn, worker_subloop_id)
        task_id = subloop["task_id"]

    attempt_results: list[WorkerSubloopAttemptExecutionResult] = []
    review_ids: list[str] = []
    while True:
        assert task_id is not None
        if worker_subloop_id is None:
            result = execute_worker_subloop_attempt(
                conn,
                config,
                task_id=task_id,
                client=client,
                plan=plan,
                actor=actor,
                started_by=started_by,
                metadata=metadata,
                concurrent_owned_paths=concurrent_owned_paths,
                isolate_worktree=isolate_worktree,
                worktree_base_ref=worktree_base_ref,
                enforce_tool_loop=enforce_tool_loop,
                max_tool_rounds=max_tool_rounds,
                trace_context=trace_context,
            )
            worker_subloop_id = result.worker_subloop_id
            attempt_results.append(result)

        subloop = get_worker_subloop(conn, worker_subloop_id)
        attempts = list_worker_attempts(conn, worker_subloop_id)
        if not attempts:
            result = execute_worker_subloop_attempt(
                conn,
                config,
                task_id=task_id,
                worker_subloop_id=worker_subloop_id,
                client=client,
                plan=plan,
                actor=actor,
                started_by=started_by,
                metadata=metadata,
                concurrent_owned_paths=concurrent_owned_paths,
                isolate_worktree=isolate_worktree,
                worktree_base_ref=worktree_base_ref,
                enforce_tool_loop=enforce_tool_loop,
                max_tool_rounds=max_tool_rounds,
                trace_context=trace_context,
            )
            attempt_results.append(result)
            continue

        latest = attempts[-1]
        if latest["status"] in {"submitted", "failed"} or (
            latest["status"] == "blocked" and latest["review_id"] is None
        ):
            review_ids.append(
                review_worker_subloop_attempt(
                    conn,
                    config,
                    attempt_id=latest["id"],
                    sprint_plan_id=sprint_plan_id,
                    actor=review_actor,
                    team_lead_client=team_lead_client,
                )
            )
            continue
        if latest["status"] == "retry_requested":
            if counted_worker_attempt_count(conn, worker_subloop_id) >= subloop["max_attempts"]:
                complete_worker_subloop(conn, config, worker_subloop_id=worker_subloop_id, status="failed", actor=started_by)
                return WorkerSubloopRunResult(worker_subloop_id, "failed", attempt_results, review_ids)
            result = retry_worker_subloop_attempt(
                conn,
                config,
                worker_subloop_id=worker_subloop_id,
                client=client,
                plan=plan,
                actor=actor,
                started_by=started_by,
                metadata=metadata,
                concurrent_owned_paths=concurrent_owned_paths,
                isolate_worktree=isolate_worktree,
                worktree_base_ref=worktree_base_ref,
                enforce_tool_loop=enforce_tool_loop,
                max_tool_rounds=max_tool_rounds,
                trace_context=trace_context,
            )
            attempt_results.append(result)
            continue
        if latest["status"] == "succeeded":
            complete_worker_subloop(conn, config, worker_subloop_id=worker_subloop_id, status="succeeded", actor=started_by)
            return WorkerSubloopRunResult(worker_subloop_id, "succeeded", attempt_results, review_ids)
        if latest["status"] == "blocked":
            complete_worker_subloop(conn, config, worker_subloop_id=worker_subloop_id, status="blocked", actor=started_by)
            return WorkerSubloopRunResult(worker_subloop_id, "blocked", attempt_results, review_ids)
        raise ValueError(f"worker subloop run cannot continue from attempt status: {latest['status']}")


async def run_worker_subloop_until_terminal_async(
    conn: DatabaseConnection,
    config: Config,
    *,
    client: ModelClient | AsyncModelClient,
    task_id: str | None = None,
    worker_subloop_id: str | None = None,
    plan: str | dict[str, Any] | list[Any] | None = None,
    sprint_plan_id: str | None = None,
    actor: str = "worker",
    started_by: str = "orchestrator",
    review_actor: str = "engineering_lead",
    metadata: dict[str, Any] | None = None,
    concurrent_owned_paths: list[str] | None = None,
    isolate_worktree: bool = False,
    worktree_base_ref: str = "HEAD",
    enforce_tool_loop: bool = False,
    max_tool_rounds: int = 3,
    team_lead_client: ModelClient | None = None,
    trace_context: TraceContext | None = None,
) -> WorkerSubloopRunResult:
    if worker_subloop_id is None and task_id is None:
        raise ValueError("worker subloop run requires task_id or worker_subloop_id")
    if worker_subloop_id is not None:
        subloop = get_worker_subloop(conn, worker_subloop_id)
        task_id = subloop["task_id"]

    attempt_results: list[WorkerSubloopAttemptExecutionResult] = []
    review_ids: list[str] = []
    while True:
        assert task_id is not None
        if worker_subloop_id is None:
            result = await execute_worker_subloop_attempt_async(
                conn,
                config,
                task_id=task_id,
                client=client,
                plan=plan,
                actor=actor,
                started_by=started_by,
                metadata=metadata,
                concurrent_owned_paths=concurrent_owned_paths,
                isolate_worktree=isolate_worktree,
                worktree_base_ref=worktree_base_ref,
                enforce_tool_loop=enforce_tool_loop,
                max_tool_rounds=max_tool_rounds,
                trace_context=trace_context,
            )
            worker_subloop_id = result.worker_subloop_id
            attempt_results.append(result)

        subloop = get_worker_subloop(conn, worker_subloop_id)
        attempts = list_worker_attempts(conn, worker_subloop_id)
        if not attempts:
            result = await execute_worker_subloop_attempt_async(
                conn,
                config,
                task_id=task_id,
                worker_subloop_id=worker_subloop_id,
                client=client,
                plan=plan,
                actor=actor,
                started_by=started_by,
                metadata=metadata,
                concurrent_owned_paths=concurrent_owned_paths,
                isolate_worktree=isolate_worktree,
                worktree_base_ref=worktree_base_ref,
                enforce_tool_loop=enforce_tool_loop,
                max_tool_rounds=max_tool_rounds,
                trace_context=trace_context,
            )
            attempt_results.append(result)
            continue

        latest = attempts[-1]
        if latest["status"] in {"submitted", "failed"} or (
            latest["status"] == "blocked" and latest["review_id"] is None
        ):
            review_ids.append(
                review_worker_subloop_attempt(
                    conn,
                    config,
                    attempt_id=latest["id"],
                    sprint_plan_id=sprint_plan_id,
                    actor=review_actor,
                    team_lead_client=team_lead_client,
                )
            )
            continue
        if latest["status"] == "retry_requested":
            if counted_worker_attempt_count(conn, worker_subloop_id) >= subloop["max_attempts"]:
                complete_worker_subloop(conn, config, worker_subloop_id=worker_subloop_id, status="failed", actor=started_by)
                return WorkerSubloopRunResult(worker_subloop_id, "failed", attempt_results, review_ids)
            result = await retry_worker_subloop_attempt_async(
                conn,
                config,
                worker_subloop_id=worker_subloop_id,
                client=client,
                plan=plan,
                actor=actor,
                started_by=started_by,
                metadata=metadata,
                concurrent_owned_paths=concurrent_owned_paths,
                isolate_worktree=isolate_worktree,
                worktree_base_ref=worktree_base_ref,
                enforce_tool_loop=enforce_tool_loop,
                max_tool_rounds=max_tool_rounds,
                trace_context=trace_context,
            )
            attempt_results.append(result)
            continue
        if latest["status"] == "succeeded":
            complete_worker_subloop(conn, config, worker_subloop_id=worker_subloop_id, status="succeeded", actor=started_by)
            return WorkerSubloopRunResult(worker_subloop_id, "succeeded", attempt_results, review_ids)
        if latest["status"] == "blocked":
            complete_worker_subloop(conn, config, worker_subloop_id=worker_subloop_id, status="blocked", actor=started_by)
            return WorkerSubloopRunResult(worker_subloop_id, "blocked", attempt_results, review_ids)
        raise ValueError(f"worker subloop run cannot continue from attempt status: {latest['status']}")


def retry_worker_subloop_attempt(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_subloop_id: str,
    client: ModelClient,
    plan: str | dict[str, Any] | list[Any] | None = None,
    actor: str = "worker",
    started_by: str = "orchestrator",
    metadata: dict[str, Any] | None = None,
    concurrent_owned_paths: list[str] | None = None,
    isolate_worktree: bool = False,
    worktree_base_ref: str = "HEAD",
    enforce_tool_loop: bool = True,
    max_tool_rounds: int = 3,
    trace_context: TraceContext | None = None,
) -> WorkerSubloopAttemptExecutionResult:
    subloop = get_worker_subloop(conn, worker_subloop_id)
    if subloop["status"] not in {"created", "running"}:
        raise ValueError(f"worker subloop is not retryable from status: {subloop['status']}")
    attempts = list_worker_attempts(conn, worker_subloop_id)
    if not attempts:
        raise ValueError("worker subloop retry requires a previous attempt")
    previous_attempt = attempts[-1]
    if previous_attempt["status"] != "retry_requested" and not _resolved_policy_blocker_attempt(conn, previous_attempt):
        raise ValueError(f"worker subloop retry requires latest attempt status retry_requested, got {previous_attempt['status']}")
    if counted_worker_attempt_count(conn, worker_subloop_id) >= subloop["max_attempts"]:
        raise ValueError("worker subloop attempt limit reached")
    prepare_task_for_subloop_retry(conn, config, task_id=subloop["task_id"], actor=started_by)
    retry_plan_for_attempt = retry_plan(plan, previous_attempt)
    retry_metadata = {
        "retry_of_attempt_id": previous_attempt["id"],
        "retry_of_worker_run_id": previous_attempt["worker_run_id"],
        **(metadata or {}),
    }
    return execute_worker_subloop_attempt(
        conn,
        config,
        task_id=subloop["task_id"],
        client=client,
        worker_subloop_id=worker_subloop_id,
        plan=retry_plan_for_attempt,
        actor=actor,
        started_by=started_by,
        metadata=retry_metadata,
        concurrent_owned_paths=concurrent_owned_paths,
        isolate_worktree=isolate_worktree,
        worktree_base_ref=worktree_base_ref,
        enforce_tool_loop=enforce_tool_loop,
        max_tool_rounds=max_tool_rounds,
        trace_context=trace_context,
    )


async def retry_worker_subloop_attempt_async(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_subloop_id: str,
    client: ModelClient | AsyncModelClient,
    plan: str | dict[str, Any] | list[Any] | None = None,
    actor: str = "worker",
    started_by: str = "orchestrator",
    metadata: dict[str, Any] | None = None,
    concurrent_owned_paths: list[str] | None = None,
    isolate_worktree: bool = False,
    worktree_base_ref: str = "HEAD",
    enforce_tool_loop: bool = False,
    max_tool_rounds: int = 3,
    trace_context: TraceContext | None = None,
) -> WorkerSubloopAttemptExecutionResult:
    subloop = get_worker_subloop(conn, worker_subloop_id)
    if subloop["status"] not in {"created", "running"}:
        raise ValueError(f"worker subloop is not retryable from status: {subloop['status']}")
    attempts = list_worker_attempts(conn, worker_subloop_id)
    if not attempts:
        raise ValueError("worker subloop retry requires a previous attempt")
    previous_attempt = attempts[-1]
    if previous_attempt["status"] != "retry_requested" and not _resolved_policy_blocker_attempt(conn, previous_attempt):
        raise ValueError(f"worker subloop retry requires latest attempt status retry_requested, got {previous_attempt['status']}")
    if counted_worker_attempt_count(conn, worker_subloop_id) >= subloop["max_attempts"]:
        raise ValueError("worker subloop attempt limit reached")
    prepare_task_for_subloop_retry(conn, config, task_id=subloop["task_id"], actor=started_by)
    retry_plan_for_attempt = retry_plan(plan, previous_attempt)
    retry_metadata = {
        "retry_of_attempt_id": previous_attempt["id"],
        "retry_of_worker_run_id": previous_attempt["worker_run_id"],
        **(metadata or {}),
    }
    return await execute_worker_subloop_attempt_async(
        conn,
        config,
        task_id=subloop["task_id"],
        client=client,
        worker_subloop_id=worker_subloop_id,
        plan=retry_plan_for_attempt,
        actor=actor,
        started_by=started_by,
        metadata=retry_metadata,
        concurrent_owned_paths=concurrent_owned_paths,
        isolate_worktree=isolate_worktree,
        worktree_base_ref=worktree_base_ref,
        enforce_tool_loop=enforce_tool_loop,
        max_tool_rounds=max_tool_rounds,
        trace_context=trace_context,
    )


def _resolved_policy_blocker_attempt(conn: DatabaseConnection, attempt: dict[str, Any]) -> bool:
    if attempt["status"] != "blocked" or not is_policy_only_attempt(attempt):
        return False
    metadata = attempt.get("metadata") if isinstance(attempt.get("metadata"), dict) else {}
    failures = metadata.get("failures") if isinstance(metadata, dict) else []
    request_ids = [_allowlist_request_id(str(failure)) for failure in failures]
    request_ids = [request_id for request_id in request_ids if request_id]
    if not request_ids:
        return False
    return all(_allowlist_request_is_resolved(conn, request_id) for request_id in request_ids)


def _allowlist_request_id(failure: str) -> str | None:
    marker = "allowlist_request_id="
    if marker not in failure:
        return None
    return failure.split(marker, 1)[1].strip().split()[0].strip(".,;")


def _allowlist_request_is_resolved(conn: DatabaseConnection, request_id: str) -> bool:
    row = allowlist_repo.get_test_command_allowlist_request(conn, request_id)
    return row is not None and row["status"] in {"approved", "rejected"}
