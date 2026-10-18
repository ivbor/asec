"""Worker-subloop execution and retry state machine.

This module owns the bounded local loop inside a worker-team task: create or
resume a subloop, execute a worker attempt, run local team-lead review, retry
with critique when requested, and return only when the subloop is terminal.
"""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from typing import Any

from ..model_clients.base import ModelClient
from ..runtime.config import Config
from ..storage.db import transaction
from ..tools.storage.repositories import allowlist as allowlist_repo
from ..tracing import TraceContext, TraceEventCreate, record_trace_event
from .subloop_attempts import (
    counted_worker_attempt_count,
    is_policy_only_attempt,
    list_worker_attempts,
    record_worker_attempt,
    update_worker_attempt_review,
)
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
from .worker_execution import execute_worker_task_async

async def execute_worker_subloop_attempt_async(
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
    _commit_best_effort(conn)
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
        _commit_best_effort(conn)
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
        _commit_best_effort(conn)
        raise
    return WorkerSubloopAttemptExecutionResult(
        worker_subloop_id=worker_subloop_id,
        worker_attempt_id=attempt_id,
        worker_execution=execution,
        attempt_status=attempt_status,
    )


def _commit_best_effort(conn: DatabaseConnection) -> None:
    try:
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        raise


async def run_worker_subloop_until_terminal_async(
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
                await review_worker_subloop_attempt(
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
            if _should_accept_repeated_proof_shape_retry(attempts):
                update_worker_attempt_review(
                    conn,
                    config,
                    attempt_id=latest["id"],
                    status="succeeded",
                    critique=(
                        "Accepted by parent-synthesized proof: repeated no-change deferred-parent retries "
                        "only failed the worker result reporting/proof-shape contract. Recorded prior changed files "
                        "and validation evidence remain available for parent review; do not spend another worker "
                        "attempt on rephrasing the same proof."
                    ),
                    policy_outcome={
                        "kind": "proof_shape_synthesized",
                        "owner": "parent_review",
                        "retryable": False,
                        "reason": "repeated result-contract proof-shape failure with no implementation delta",
                    },
                    actor=review_actor,
                )
                complete_worker_subloop(
                    conn,
                    config,
                    worker_subloop_id=worker_subloop_id,
                    status="succeeded",
                    actor=started_by,
                )
                return WorkerSubloopRunResult(worker_subloop_id, "succeeded", attempt_results, review_ids)
            if _should_block_repeated_no_change_deferred_parent_retry(attempts):
                update_worker_attempt_review(
                    conn,
                    config,
                    attempt_id=latest["id"],
                    status="blocked",
                    critique=(
                        "Repeated deferred-parent validation failures produced no changed files. "
                        "Stop retrying this worker subloop; request a narrower implementation repair or team replan "
                        "with the failing validation evidence."
                    ),
                    policy_outcome={
                        "kind": "retryable_block",
                        "owner": "worker_team",
                        "retryable": True,
                        "reason": "repeated no-change deferred-parent validation failure",
                    },
                    actor=review_actor,
                )
                complete_worker_subloop(
                    conn,
                    config,
                    worker_subloop_id=worker_subloop_id,
                    status="blocked",
                    actor=started_by,
                )
                return WorkerSubloopRunResult(worker_subloop_id, "blocked", attempt_results, review_ids)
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


def _should_block_repeated_no_change_deferred_parent_retry(attempts: list[dict[str, Any]]) -> bool:
    consecutive = 0
    for attempt in reversed(attempts):
        if is_policy_only_attempt(attempt):
            continue
        if attempt.get("status") != "retry_requested":
            break
        metadata = attempt.get("metadata") if isinstance(attempt.get("metadata"), dict) else {}
        if not _is_no_change_failed_deferred_parent_attempt(metadata):
            break
        if _attempt_requires_implementation(metadata):
            return True
        consecutive += 1
        if consecutive >= 2:
            return True
    return False


def _should_accept_repeated_proof_shape_retry(attempts: list[dict[str, Any]]) -> bool:
    consecutive = 0
    saw_prior_changed_files = False
    for attempt in reversed(attempts):
        if is_policy_only_attempt(attempt):
            continue
        if attempt.get("status") != "retry_requested":
            break
        metadata = attempt.get("metadata") if isinstance(attempt.get("metadata"), dict) else {}
        if not _is_no_change_failed_deferred_parent_attempt(metadata):
            break
        if _attempt_requires_implementation(metadata):
            return False
        failures = _string_list(metadata.get("failures"))
        if not failures or not all(_is_proof_shape_result_contract_failure(failure) for failure in failures):
            return False
        if _string_list(metadata.get("prior_changed_files")):
            saw_prior_changed_files = True
        consecutive += 1
        if consecutive >= 2 and saw_prior_changed_files:
            return True
    return False


def _is_proof_shape_result_contract_failure(failure: str) -> bool:
    text = failure.lower()
    if "result_contract_error" not in text:
        return False
    implementation_markers = (
        "command_failed",
        "assertionerror",
        "importerror",
        "modulenotfounderror",
        "typeerror",
        "attributeerror",
        "failed specs/",
        "test failed",
        "tool request",
    )
    if any(marker in text for marker in implementation_markers):
        return False
    proof_markers = (
        "claimed acceptance coverage outside assigned task criteria",
        "deliverable",
        "analysis_report",
        "prose",
        "evidence",
        "changed_files",
        "without recorded changed files",
    )
    return any(marker in text for marker in proof_markers)


def _is_no_change_failed_deferred_parent_attempt(metadata: dict[str, Any]) -> bool:
    if metadata.get("changed_files") != []:
        return False
    if _attempt_validation_scope(metadata) != "deferred_parent":
        return False
    if _attempt_requires_implementation(metadata):
        return True
    return int(metadata.get("failure_count") or 0) > 0 and bool(_string_list(metadata.get("failures")))


def _attempt_validation_scope(metadata: dict[str, Any]) -> str:
    scope = metadata.get("validation_scope")
    if isinstance(scope, str) and scope.strip():
        return scope
    team_task_metadata = metadata.get("worker_team_task_metadata")
    if isinstance(team_task_metadata, dict):
        scope = team_task_metadata.get("validation_scope")
        if isinstance(scope, str) and scope.strip():
            return scope
    return "slice"


def _attempt_requires_implementation(metadata: dict[str, Any]) -> bool:
    if bool(metadata.get("implementation_pressure")):
        return True
    team_task_metadata = metadata.get("worker_team_task_metadata")
    if isinstance(team_task_metadata, dict):
        if bool(team_task_metadata.get("implementation_pressure")):
            return True
        task_intent = team_task_metadata.get("task_intent")
        if isinstance(task_intent, dict):
            return bool(task_intent.get("requires_code_change") or task_intent.get("requires_implementation"))
    return False


async def retry_worker_subloop_attempt_async(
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
    previous_metadata = previous_attempt.get("metadata") if isinstance(previous_attempt.get("metadata"), dict) else {}
    previous_changed_files = (
        _string_list(previous_metadata.get("changed_files")) or _string_list(previous_metadata.get("prior_changed_files"))
    )[:8]
    previous_failures = _string_list(previous_metadata.get("failures"))[:3]
    if previous_changed_files:
        retry_metadata.setdefault("prior_changed_files", previous_changed_files)
    if previous_changed_files and previous_failures:
        retry_metadata.setdefault("implementation_pressure", True)
        retry_metadata.setdefault("repair_failure", _shorten_failure(previous_failures[0]))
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


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _shorten_failure(value: str, limit: int = 900) -> str:
    text = " ".join(value.split())
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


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
