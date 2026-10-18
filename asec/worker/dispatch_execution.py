"""Worker dispatch branch execution and parallel fanout.

This module is the dispatch execution hub after task selection and lock
acquisition. It runs one parent task through the worker-team subgraph, fans one
broad task into parallel worker-team branches when decomposition yields several
assignments, and records branch/group trace events around those graph runs.
"""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
import asyncio
import json
from typing import Callable

from asec.escalations import blocked_escalation_payload
from asec.monitoring.artifacts import now
from asec.monitoring.audit import record_event
from asec.control.tasks import get_task as get_control_task
from asec.model_clients.base import ModelClient
from asec.planning.parent_task_split import (
    create_parent_split_tasks_from_model_output,
    parent_split_budget,
    parent_split_depth,
)
from asec.planning.team_plans import mark_team_package_completed, record_engineering_team_plan_model_attempts
from asec.runtime.config import Config
from asec.storage.db import connect, transaction
from asec.tracing import TraceContext, TraceEventCreate, record_trace_event
from asec.worker.dispatch_results import DispatchTaskResult, dispatch_result_from_subloop_result
from asec.worker.dispatch_team_tasks import (
    prepare_engineering_team_assignments,
    prepare_worker_team_slice,
    record_worker_team_slice_result,
    team_task_status_from_subloop_status,
    uses_direct_single_worker_path,
)
from asec.worker.team_decomposition import record_decomposition_model_attempts
from asec.worker.direct_validation import (
    can_execute_direct_parent_validation,
    run_direct_parent_validation_subloop,
)
from asec.worker.storage.repositories import worker_dispatcher as dispatcher_repo
from asec.worker.storage.repositories import worker_teams as team_repo
from asec.worker.team_parent_review_metadata import record_parent_review_decision
from asec.worker.team_evidence import worker_team_memory_packet
from asec.worker.worker_subloops import run_worker_subloop_until_terminal_async
from asec.worker.worker_teams import worker_team_task_plan


ClientFactory = Callable[[], ModelClient]


async def execute_selected_tasks_async(
    config: Config,
    rows: list[sqlite3.Row],
    *,
    client_factory: ClientFactory,
    team_lead_client_factory: ClientFactory,
    plan: str | dict[str, object] | list[object] | None,
    actor: str,
    execute_metadata: dict[str, object] | None,
    concurrent_owned_paths: list[str],
    max_workers: int,
    isolate_worktrees: bool,
    worktree_base_ref: str,
    enforce_tool_loop: bool,
    max_tool_rounds: int,
    sprint_plan_id: str | None,
) -> list[DispatchTaskResult]:
    if not rows:
        return []
    if len(rows) == 1 and max_workers > 1 and not uses_direct_single_worker_path(rows[0]):
        return await execute_one_worker_team_parallel_async(
            config,
            rows[0]["id"],
            client_factory=client_factory,
            team_lead_client_factory=team_lead_client_factory,
            plan=plan,
            actor=actor,
            execute_metadata=execute_metadata,
            concurrent_owned_paths=concurrent_owned_paths,
            max_team_slices=max_workers,
            isolate_worktree=isolate_worktrees,
            worktree_base_ref=worktree_base_ref,
            enforce_tool_loop=enforce_tool_loop,
            max_tool_rounds=max_tool_rounds,
            sprint_plan_id=sprint_plan_id,
        )
    tasks = [
        execute_one_async(
            config,
            row["id"],
            client_factory=client_factory,
            team_lead_client_factory=team_lead_client_factory,
            plan=plan,
            actor=actor,
            execute_metadata=execute_metadata,
            concurrent_owned_paths=concurrent_owned_paths,
            isolate_worktree=isolate_worktrees,
            worktree_base_ref=worktree_base_ref,
            enforce_tool_loop=enforce_tool_loop,
            max_tool_rounds=max_tool_rounds,
            sprint_plan_id=sprint_plan_id,
        )
        for row in rows[:max_workers]
    ]
    results = await asyncio.gather(*tasks)
    order = {row["id"]: index for index, row in enumerate(rows)}
    return sorted(results, key=lambda result: order.get(result.task_id, 0))


async def execute_one_async(
    config: Config,
    task_id: str,
    *,
    client_factory: ClientFactory,
    team_lead_client_factory: ClientFactory,
    plan: str | dict[str, object] | list[object] | None,
    actor: str,
    execute_metadata: dict[str, object] | None,
    concurrent_owned_paths: list[str],
    isolate_worktree: bool,
    worktree_base_ref: str,
    enforce_tool_loop: bool,
    max_tool_rounds: int,
    sprint_plan_id: str | None,
) -> DispatchTaskResult:
    conn = connect(config)
    try:
        try:
            worker_team_id, team_task = await prepare_worker_team_slice(
                conn,
                config,
                task_id=task_id,
                plan=plan,
                team_lead_client=team_lead_client_factory(),
                actor=actor,
            )
            conn.commit()
        except Exception as exc:
            conn.rollback()
            model_invocation_ids = [
                *record_decomposition_model_attempts(conn, config, exc, actor=actor),
                *record_engineering_team_plan_model_attempts(conn, config, exc, actor=actor),
            ]
            _block_task_for_decomposition_validation_error(
                conn,
                config,
                task_id=task_id,
                exc=exc,
                actor=actor,
                model_invocation_ids=model_invocation_ids,
            )
            return DispatchTaskResult(
                task_id=task_id,
                worker_run_id=None,
                result_ref=None,
                model_invocation_ids=model_invocation_ids,
                error=f"{type(exc).__name__}: {exc}",
            )
    finally:
        conn.close()
    try:
        return await execute_worker_team_task_async(
            config,
            task_id,
            worker_team_id,
            team_task,
            client=client_factory(),
            team_lead_client=team_lead_client_factory(),
            plan=plan,
            actor=actor,
            execute_metadata=execute_metadata,
            concurrent_owned_paths=concurrent_owned_paths,
            isolate_worktree=isolate_worktree,
            worktree_base_ref=worktree_base_ref,
            enforce_tool_loop=enforce_tool_loop,
            max_tool_rounds=max_tool_rounds,
            sprint_plan_id=sprint_plan_id,
        )
    except Exception as exc:
        return DispatchTaskResult(
            task_id=task_id,
            worker_run_id=None,
            result_ref=None,
            worker_team_id=worker_team_id,
            worker_team_task_id=str(team_task["id"]),
            error=f"{type(exc).__name__}: {exc}",
        )


async def execute_one_worker_team_parallel_async(
    config: Config,
    task_id: str,
    *,
    client_factory: ClientFactory,
    team_lead_client_factory: ClientFactory,
    plan: str | dict[str, object] | list[object] | None,
    actor: str,
    execute_metadata: dict[str, object] | None,
    concurrent_owned_paths: list[str],
    max_team_slices: int,
    isolate_worktree: bool,
    worktree_base_ref: str,
    enforce_tool_loop: bool,
    max_tool_rounds: int,
    sprint_plan_id: str | None,
) -> list[DispatchTaskResult]:
    conn = connect(config)
    try:
        try:
            team_assignments = await prepare_engineering_team_assignments(
                conn,
                config,
                task_id=task_id,
                plan=plan,
                engineering_lead_client=team_lead_client_factory(),
                max_parallel_teams=max_team_slices,
                actor=actor,
            )
            project_id = task_project_id(conn, task_id)
            conn.commit()
        except Exception as exc:
            conn.rollback()
            model_invocation_ids = [
                *record_decomposition_model_attempts(conn, config, exc, actor=actor),
                *record_engineering_team_plan_model_attempts(conn, config, exc, actor=actor),
            ]
            _block_task_for_decomposition_validation_error(
                conn,
                config,
                task_id=task_id,
                exc=exc,
                actor=actor,
                model_invocation_ids=model_invocation_ids,
            )
            return [
                DispatchTaskResult(
                    task_id=task_id,
                    worker_run_id=None,
                    result_ref=None,
                    model_invocation_ids=model_invocation_ids,
                    error=f"{type(exc).__name__}: {exc}",
                )
            ]
    finally:
        conn.close()

    parallel_context = TraceContext.new_graph_run(project_id=project_id, task_id=task_id)
    record_parallel_event_with_new_connection(
        config,
        "parallel.group.started",
        context=parallel_context,
        actor=actor,
        source="worker_dispatcher.async_parallel_team_assignments",
        summary=f"Started async parallel worker-team fanout for {len(team_assignments)} team task(s)",
        status="started",
        metadata={"branch_count": len(team_assignments), "max_team_slices": max_team_slices, "execution_mode": "async"},
    )
    record_parallel_event_with_new_connection(
        config,
        "parallel.group.join.started",
        context=parallel_context,
        actor=actor,
        source="worker_dispatcher.async_parallel_team_assignments",
        summary="Waiting for async parallel worker-team branches",
        status="started",
        metadata={"branch_count": len(team_assignments), "execution_mode": "async"},
    )
    results = await asyncio.gather(
        *[
            execute_worker_team_task_async(
                config,
                task_id,
                worker_team_id,
                team_task,
                client=client_factory(),
                team_lead_client=team_lead_client_factory(),
                plan=plan,
                actor=actor,
                execute_metadata=execute_metadata,
                concurrent_owned_paths=concurrent_owned_paths,
                isolate_worktree=isolate_worktree,
                worktree_base_ref=worktree_base_ref,
                enforce_tool_loop=enforce_tool_loop,
                max_tool_rounds=max_tool_rounds,
                sprint_plan_id=sprint_plan_id,
                trace_context=parallel_context,
            )
            for worker_team_id, team_task in team_assignments
        ]
    )
    order = {team_task["id"]: index for index, (_, team_task) in enumerate(team_assignments)}
    sorted_results = sorted(results, key=lambda result: order.get(result.worker_team_task_id or "", 0))
    record_parallel_event_with_new_connection(
        config,
        "parallel.group.join.finished",
        context=parallel_context,
        actor=actor,
        source="worker_dispatcher.async_parallel_team_assignments",
        summary=f"Joined {len(sorted_results)} async parallel worker-team branch result(s)",
        status="finished",
        metadata={
            "branch_count": len(team_assignments),
            "result_count": len(sorted_results),
            "error_count": len([result for result in sorted_results if result.error]),
            "execution_mode": "async",
        },
    )
    return sorted_results


async def execute_worker_team_task_async(
    config: Config,
    task_id: str,
    worker_team_id: str,
    team_task: dict[str, object],
    client: ModelClient,
    team_lead_client: ModelClient,
    plan: str | dict[str, object] | list[object] | None,
    actor: str,
    execute_metadata: dict[str, object] | None,
    concurrent_owned_paths: list[str],
    isolate_worktree: bool,
    worktree_base_ref: str,
    enforce_tool_loop: bool,
    max_tool_rounds: int,
    sprint_plan_id: str | None,
    trace_context: TraceContext | None = None,
) -> DispatchTaskResult:
    conn = connect(config)
    branch_context = (trace_context or TraceContext.new_graph_run(task_id=task_id)).with_worker_team(
        worker_team_id=worker_team_id,
        worker_team_task_id=str(team_task["id"]),
    )
    try:
        try:
            record_parallel_event_with_new_connection(
                config,
                "parallel.branch.started",
                context=branch_context,
                actor=actor,
                source="worker_dispatcher.async_worker_team_branch",
                summary=f"Started async worker-team branch {team_task['id']}",
                status="started",
                target_type="worker_team_task",
                target_id=str(team_task["id"]),
                metadata={"worker_team_id": worker_team_id, "worker_team_task_id": str(team_task["id"]), "execution_mode": "async"},
            )
            _record_worker_team_task_node_started(
                conn,
                config,
                branch_context,
                actor=actor,
                node_name="prepare_team_task",
                worker_team_id=worker_team_id,
                worker_team_task_id=str(team_task["id"]),
            )
            scoped_plan = worker_team_task_plan(
                team_task,
                plan,
                team_memory=worker_team_memory_packet(
                    conn,
                    config,
                    worker_team_id=worker_team_id,
                    current_team_task=team_task,
                ),
            )
            _record_worker_team_task_node_started(
                conn,
                config,
                branch_context,
                actor=actor,
                node_name="execute_worker_subloop",
                worker_team_id=worker_team_id,
                worker_team_task_id=str(team_task["id"]),
            )
            if can_execute_direct_parent_validation(team_task):
                result = await run_direct_parent_validation_subloop(
                    conn,
                    config,
                    task_id=task_id,
                    team_task=team_task,
                    plan=scoped_plan,
                    sprint_plan_id=sprint_plan_id,
                    actor=actor,
                    started_by=actor,
                    review_actor="team_lead",
                )
            else:
                result = await run_worker_subloop_until_terminal_async(
                    conn,
                    config,
                    task_id=task_id,
                    worker_subloop_id=team_task.get("worker_subloop_id") if team_task.get("status") == "running" else None,
                    client=client,
                    team_lead_client=team_lead_client,
                    plan=scoped_plan,
                    sprint_plan_id=sprint_plan_id,
                    actor=actor,
                    started_by=actor,
                    review_actor="team_lead",
                    metadata={
                        **(execute_metadata or {"mode": "async_parallel_dispatch"}),
                        "worker_team_id": worker_team_id,
                        "worker_team_task_id": str(team_task["id"]),
                        "worker_team_task_metadata": team_task.get("metadata") if isinstance(team_task.get("metadata"), dict) else {},
                        "validation_scope": (team_task.get("metadata") if isinstance(team_task.get("metadata"), dict) else {}).get(
                            "validation_scope", "slice"
                        ),
                    },
                    concurrent_owned_paths=concurrent_owned_paths,
                    isolate_worktree=isolate_worktree,
                    worktree_base_ref=worktree_base_ref,
                    enforce_tool_loop=enforce_tool_loop,
                    max_tool_rounds=max_tool_rounds,
                    trace_context=branch_context,
                )
            _record_worker_team_task_node_started(
                conn,
                config,
                branch_context,
                actor=actor,
                node_name="record_team_result",
                worker_team_id=worker_team_id,
                worker_team_task_id=str(team_task["id"]),
            )
            await record_worker_team_slice_result(
                conn,
                config,
                task_id=task_id,
                worker_team_id=worker_team_id,
                worker_team_task_id=str(team_task["id"]),
                result=result,
                actor=actor,
            )
            task_result = dispatch_result_from_subloop_result(
                conn,
                task_id,
                result,
                worker_team_id=worker_team_id,
                worker_team_task_id=str(team_task["id"]),
            )
            package_id = _engineering_team_package_id(team_task)
            if package_id:
                mark_team_package_completed(
                    conn,
                    config,
                    package_id=package_id,
                    status=team_task_status_from_subloop_status(task_result.worker_subloop_status or "failed"),
                    result_ref=task_result.result_ref,
                    blocker=", ".join(task_result.failures) if task_result.failures else None,
                    actor="engineering_lead",
                )
            conn.commit()
            record_parallel_event_with_new_connection(
                config,
                "parallel.branch.finished",
                context=branch_context,
                actor=actor,
                source="worker_dispatcher.async_worker_team_branch",
                summary=f"Finished async worker-team branch {team_task['id']}",
                status="finished",
                target_type="worker_team_task",
                target_id=str(team_task["id"]),
                metadata={
                    "worker_team_id": worker_team_id,
                    "worker_team_task_id": str(team_task["id"]),
                    "worker_subloop_status": task_result.worker_subloop_status,
                    "execution_mode": "async",
                },
            )
        except Exception as exc:
            conn.rollback()
            record_parallel_event_with_new_connection(
                config,
                "parallel.branch.failed",
                context=branch_context,
                actor=actor,
                source="worker_dispatcher.async_worker_team_branch",
                summary=f"Failed async worker-team branch {team_task['id']}",
                status="failed",
                target_type="worker_team_task",
                target_id=str(team_task["id"]),
                metadata={
                    "worker_team_id": worker_team_id,
                    "worker_team_task_id": str(team_task["id"]),
                    "error": f"{type(exc).__name__}: {exc}",
                    "execution_mode": "async",
                },
            )
            return DispatchTaskResult(
                task_id=task_id,
                worker_run_id=None,
                result_ref=None,
                worker_team_id=worker_team_id,
                worker_team_task_id=str(team_task["id"]),
                error=f"{type(exc).__name__}: {exc}",
            )
        return task_result
    finally:
        conn.close()


def _engineering_team_package_id(team_task: object) -> str | None:
    if not isinstance(team_task, dict):
        return None
    metadata = team_task.get("metadata")
    if not isinstance(metadata, dict):
        return None
    package_id = metadata.get("engineering_team_package_id")
    return str(package_id) if package_id else None


def task_project_id(conn: DatabaseConnection, task_id: str) -> str:
    row = dispatcher_repo.get_task_project(conn, task_id)
    if row is None:
        raise ValueError(f"task not found: {task_id}")
    return row["project_id"]


def _record_worker_team_task_node_started(
    conn: DatabaseConnection,
    config: Config,
    context: TraceContext,
    *,
    actor: str,
    node_name: str,
    worker_team_id: str,
    worker_team_task_id: str,
) -> None:
    record_parallel_event(
        conn,
        config,
        "node.started",
        context=context,
        actor=actor,
        source=f"worker_team_task.{node_name}",
        summary=f"Node started: {node_name}",
        status="started",
        target_type="worker_team_task",
        target_id=worker_team_task_id,
        metadata={
            "worker_team_id": worker_team_id,
            "worker_team_task_id": worker_team_task_id,
            "execution_mode": "async",
        },
    )


def _block_task_for_decomposition_validation_error(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    exc: Exception,
    actor: str,
    model_invocation_ids: list[str] | None = None,
) -> list[str]:
    error = f"{type(exc).__name__}: {exc}"
    parent_split_required = "requires_further_parent_split" in error
    decomposition_validation_error = (
        "team lead decomposition failed validation" in error
        or "team lead package decomposition failed validation" in error
        or "team lead replan failed validation" in error
        or "engineering team plan failed validation" in error
    )
    if not decomposition_validation_error and not parent_split_required:
        return []
    with transaction(conn):
        split_child_task_ids: list[str] = []
        split_error = None
        parent_task = get_control_task(conn, task_id)
        split_budget = parent_split_budget(conn, parent_task) if parent_split_required else None
        split_depth = parent_split_depth(conn, task_id) if parent_split_required else None
        model_output = getattr(exc, "model_output", None)
        if parent_split_required and isinstance(model_output, str):
            try:
                split_child_task_ids = create_parent_split_tasks_from_model_output(
                    conn,
                    config,
                    parent_task=parent_task,
                    model_output=model_output,
                    actor=actor,
                )
            except ValueError as split_exc:
                split_error = str(split_exc)
            if not split_child_task_ids and split_error is None:
                split_error = "parent split requested but no valid suggested_parent_tasks were provided"
        recommended_action = (
            "split_parent_task_before_worker_dispatch"
            if parent_split_required and split_child_task_ids
            else "increase_parent_split_budget_or_request_architect_rescope"
            if parent_split_required and split_error and "recursion budget exhausted" in split_error
            else "repair_parent_split_contract"
            if parent_split_required
            else "repair_team_decomposition_contract"
            if "team lead" in error
            else "repair_engineering_team_plan_contract"
            if "engineering team plan" in error
            else "reformulate_task_or_adjust_team_decomposition"
        )
        escalation = blocked_escalation_payload(
            reason_code=(
                "parent_split_recursion_budget_exhausted"
                if parent_split_required and split_error and "recursion budget exhausted" in split_error
                else "parent_split_contract_invalid"
                if parent_split_required and split_error
                else "parent_split_required"
                if parent_split_required
                else "engineering_team_plan_contract_invalid"
                if "engineering team plan" in error
                else "team_decomposition_contract_invalid"
            ),
            reason=split_error or error,
            owner="architect" if parent_split_required or "engineering team plan" in error else "team_lead",
            recommended_action=recommended_action,
            repair_path=_decomposition_repair_path(
                parent_split_required=parent_split_required,
                split_error=split_error,
                error=error,
            ),
            retry_conditions=_decomposition_retry_conditions(
                parent_split_required=parent_split_required,
                split_error=split_error,
                error=error,
            ),
            evidence={
                "error": error,
                "split_error": split_error,
                "split_budget": split_budget,
                "split_depth": split_depth,
                "split_child_task_ids": split_child_task_ids,
                "model_invocation_ids": model_invocation_ids or [],
                "validation_retry_attempted": _decomposition_validation_retry_attempted(exc),
            },
            created_by=actor,
        )
        _block_worker_team_for_exhausted_replan_validation(
            conn,
            config,
            exc=exc,
            escalation=escalation,
            actor=actor,
        )
        dispatcher_repo.set_task_status(conn, task_id=task_id, status="blocked", updated_at=now())
        record_event(
            conn,
            config,
            actor=actor,
            event_type=(
                "task.blocked_by_parent_split_required"
                if parent_split_required
                else "task.blocked_by_decomposition_validation"
            ),
            target_type="task",
            target_id=task_id,
            metadata={
                "error": error,
                "split_child_task_ids": split_child_task_ids,
                "split_error": split_error,
                "split_budget": split_budget,
                "split_depth": split_depth,
                "model_invocation_ids": model_invocation_ids or [],
                "validation_retry_attempted": _decomposition_validation_retry_attempted(exc),
                "recommended_action": recommended_action,
                "repair_path": escalation["repair_path"],
                "retry_conditions": escalation["retry_conditions"],
                "escalation": escalation,
            },
        )
    return split_child_task_ids


def _decomposition_validation_retry_attempted(exc: BaseException) -> bool:
    attempts = getattr(exc, "attempts", None)
    return isinstance(attempts, list) and len(attempts) > 1


def _block_worker_team_for_exhausted_replan_validation(
    conn: DatabaseConnection,
    config: Config,
    *,
    exc: BaseException,
    escalation: dict[str, object],
    actor: str,
) -> None:
    if getattr(exc, "operation", None) != "worker_team_replan":
        return
    worker_team_id = getattr(exc, "worker_team_id", None)
    if not isinstance(worker_team_id, str) or not worker_team_id:
        return
    row = team_repo.get_worker_team_metadata(conn, worker_team_id)
    if row is None:
        return
    try:
        metadata = json.loads(row["metadata"] or "{}")
    except (TypeError, json.JSONDecodeError, KeyError, IndexError):
        metadata = {}
    pending = metadata.pop("pending_replan", None)
    history = list(metadata.get("replan_history", []))
    retry_internal_task_ids = getattr(exc, "retry_internal_task_ids", [])
    if not isinstance(retry_internal_task_ids, list):
        retry_internal_task_ids = []
    history.append(
        {
            "status": "blocked_replan_validation_after_feedback",
            "pending_replan": pending,
            "model_invocation_ids": list(escalation.get("evidence", {}).get("model_invocation_ids", []))
            if isinstance(escalation.get("evidence"), dict)
            else [],
            "replacement_task_ids": [],
            "completed_at": now(),
        }
    )
    repair_package = _replan_validation_repair_package(
        worker_team_id=worker_team_id,
        retry_internal_task_ids=retry_internal_task_ids,
        pending_replan=pending,
        escalation=escalation,
    )
    team_escalation = {
        **escalation,
        "recommended_action": "manual_repair_worker_team_replan_contract",
        "retry_internal_task_ids": retry_internal_task_ids,
        "repair_task_package": repair_package,
    }
    metadata["replan_history"] = history
    metadata["contract_repair_escalation"] = team_escalation
    metadata["terminal_escalation"] = team_escalation
    team_repo.update_worker_team_metadata(
        conn,
        worker_team_id=worker_team_id,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )
    team_repo.complete_worker_team(conn, worker_team_id=worker_team_id, status="blocked", completed_at=now())
    team = team_repo.get_worker_team(conn, worker_team_id)
    task_id = team["task_id"] if team is not None else None
    decision_review = _terminal_replan_validation_review(
        task_id=str(task_id) if task_id else None,
        retry_internal_task_ids=retry_internal_task_ids,
        pending_replan=pending,
        escalation=team_escalation,
    )
    record_parent_review_decision(
        conn,
        config,
        worker_team_id=worker_team_id,
        decision="blocked_replan_validation_after_feedback",
        review=decision_review,
        actor=actor,
        retry_internal_task_ids=retry_internal_task_ids,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.replan.blocked_validation_after_feedback",
        target_type="worker_team",
        target_id=worker_team_id,
        metadata=team_escalation,
    )


def _replan_validation_repair_package(
    *,
    worker_team_id: str,
    retry_internal_task_ids: list[str],
    pending_replan: object,
    escalation: dict[str, object],
) -> dict[str, object]:
    review = pending_replan.get("review") if isinstance(pending_replan, dict) else {}
    failure_triages = review.get("failure_triages") if isinstance(review, dict) else {}
    retry_triages = {
        task_id: failure_triages.get(task_id)
        for task_id in retry_internal_task_ids
        if isinstance(failure_triages, dict) and isinstance(failure_triages.get(task_id), dict)
    }
    return {
        "title": "Repair worker-team replan contract",
        "goal": (
            "Produce a valid replacement replan for the blocked worker-team retry slice, "
            "using the recorded parent review and failure triage as the source of truth."
        ),
        "owner": "team_lead",
        "worker_team_id": worker_team_id,
        "retry_internal_task_ids": retry_internal_task_ids,
        "acceptance_criteria": [
            "replacement tasks pass worker-team decomposition schema validation",
            "replacement tasks cover every required parent acceptance item owned by the retry slice",
            "replacement dependencies reference only succeeded prior tasks or tasks in the replacement set",
            "replacement owned_paths include every path required by the recorded repair triage",
        ],
        "validation": [
            "run worker-team replan schema validation",
            "run dependency graph ordering validation",
            "run parent acceptance ownership validation for the retry slice",
        ],
        "failure_triages": retry_triages,
        "source_escalation_reason_code": escalation.get("reason_code"),
    }


def _terminal_replan_validation_review(
    *,
    task_id: str | None,
    retry_internal_task_ids: list[str],
    pending_replan: object,
    escalation: dict[str, object],
) -> dict[str, object]:
    review = pending_replan.get("review") if isinstance(pending_replan, dict) else {}
    base = dict(review) if isinstance(review, dict) else {}
    base.update(
        {
            "task_id": task_id,
            "recommended_action": "manual_repair_worker_team_replan_contract",
            "policy_outcome": {
                "kind": "terminal_repair_block",
                "owner": "team_lead",
                "reason": escalation.get("reason"),
                "retryable": True,
            },
            "retry_internal_task_ids": retry_internal_task_ids,
            "terminal_escalation": escalation,
        }
    )
    return base


def _decomposition_repair_path(
    *,
    parent_split_required: bool,
    split_error: str | None,
    error: str,
) -> list[str]:
    if parent_split_required and split_error and "recursion budget exhausted" in split_error:
        return [
            "architect reviews the parent task complexity and current split depth",
            "increase the parent split recursion budget only if deeper decomposition remains coherent",
            "otherwise rescope the parent task or rewrite acceptance criteria into smaller parent tasks",
            "rerun worker dispatch after the repaired parent split contract is available",
        ]
    if parent_split_required and split_error:
        return [
            "architect repairs suggested_parent_tasks in the failed split output",
            "ensure every child has goal, owned_paths inside the parent, acceptance criteria, validation, and non-overlapping sibling paths",
            "rerun worker dispatch to create validated child parent tasks",
        ]
    if parent_split_required:
        return [
            "run the suggested parent split as child parent tasks",
            "verify every child has acceptance criteria and validation expectations",
            "dispatch workers only after child tasks are created",
        ]
    if "engineering team plan" in error:
        return [
            "engineering lead repairs the team package plan so every package owns a bounded slice of the parent contract",
            "ensure package paths stay inside parent owned_paths and cover acceptance without overlap",
            "retry the engineering team plan model or provide a manual package plan",
        ]
    return [
        "team lead repairs the worker decomposition output",
        "ensure each internal task has bounded owned_paths, acceptance criteria, validation, dependencies, and effort estimates",
        "retry decomposition with the same parent task after the contract is valid",
    ]


def _decomposition_retry_conditions(
    *,
    parent_split_required: bool,
    split_error: str | None,
    error: str,
) -> list[str]:
    if parent_split_required and split_error and "recursion budget exhausted" in split_error:
        return [
            "parent split budget has been increased or the parent task has been manually respecified",
            "architect confirms the next split is still meaningful and executable",
        ]
    if parent_split_required:
        return [
            "suggested parent tasks pass parent contract validation",
            "child task dependencies and owned paths are concrete",
        ]
    if "engineering team plan" in error:
        return [
            "engineering team packages pass plan validation",
            "package acceptance and path ownership map back to the parent contract",
        ]
    return [
        "worker-team decomposition passes schema and contract validation",
        "each replacement internal task is executable by a worker and includes validation",
    ]


def record_parallel_event_with_new_connection(
    config: Config,
    event_type: str,
    *,
    context: TraceContext,
    actor: str,
    source: str,
    summary: str,
    status: str,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, object] | None = None,
) -> None:
    conn = connect(config)
    try:
        record_parallel_event(
            conn,
            config,
            event_type,
            context=context,
            actor=actor,
            source=source,
            summary=summary,
            status=status,
            target_type=target_type,
            target_id=target_id,
            metadata=metadata,
        )
        conn.commit()
    finally:
        conn.close()


def record_parallel_event(
    conn: DatabaseConnection,
    _config: Config,
    event_type: str,
    *,
    context: TraceContext,
    actor: str,
    source: str,
    summary: str,
    status: str,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, object] | None = None,
) -> None:
    record_trace_event(
        conn,
        TraceEventCreate(
            event_type=event_type,
            actor=actor,
            source=source,
            summary=summary,
            context=context,
            target_type=target_type,
            target_id=target_id,
            status=status,
            metadata=metadata or {},
        ),
    )
    _commit_best_effort(conn)


def _commit_best_effort(conn: DatabaseConnection) -> None:
    try:
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        raise
