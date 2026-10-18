"""Terminal result handling for worker-team internal task dispatch.

This module records one worker-team task's subloop result, updates the parent
team when all internal tasks are terminal, aggregates blockers/failures, and
returns the parent task to ready when more internal work remains.
"""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3

from ..monitoring.artifacts import now, read_artifact
from ..monitoring.audit import record_event
from ..monitoring.storage.repositories.artifacts import get_artifact
from ..policies import blocker_type_from_text
from ..runtime.config import Config
from .dispatch_team_recovery import reconcile_terminal_running_team_tasks, team_task_status_from_subloop_status
from .storage.repositories import worker_dispatcher as dispatcher_repo
from .storage.repositories import worker_teams as team_repo
from .subloop_results import WorkerSubloopRunResult
from .worker_teams import (
    aggregate_worker_team_result,
    append_worker_team_tasks,
    complete_worker_team,
    complete_worker_team_task,
    consolidate_worker_team_blockers,
    ensure_parent_task_needs_review_after_team_acceptance,
    list_worker_team_tasks,
)
from .team_specs import WorkerTeamTaskSpec


async def handle_worker_team_without_ready_tasks(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
) -> bool:
    reconcile_terminal_running_team_tasks(conn, config, worker_team_id=worker_team_id)
    team_tasks = list_worker_team_tasks(conn, worker_team_id)
    statuses = {_effective_terminal_status(task) for task in team_tasks}
    if not team_tasks:
        complete_worker_team(conn, config, worker_team_id=worker_team_id, status="failed", actor="team_lead")
        return True
    if "running" in statuses:
        raise ValueError("worker team has a running internal task but no ready pending task")
    if "blocked" in statuses and _append_integration_surface_repair_if_needed(
        conn,
        config,
        worker_team_id=worker_team_id,
        team_tasks=team_tasks,
    ):
        return True
    if "blocked" in statuses:
        consolidate_worker_team_blockers(conn, config, worker_team_id=worker_team_id, status="blocked", actor="team_lead")
        aggregate_worker_team_result(conn, config, worker_team_id=worker_team_id, status="blocked", actor="team_lead")
        complete_worker_team(conn, config, worker_team_id=worker_team_id, status="blocked", actor="team_lead")
        return True
    if "failed" in statuses:
        consolidate_worker_team_blockers(conn, config, worker_team_id=worker_team_id, status="failed", actor="team_lead")
        aggregate_worker_team_result(conn, config, worker_team_id=worker_team_id, status="failed", actor="team_lead")
        complete_worker_team(conn, config, worker_team_id=worker_team_id, status="failed", actor="team_lead")
        return True
    if statuses == {"succeeded"}:
        aggregate_worker_team_result(conn, config, worker_team_id=worker_team_id, status="succeeded", actor="team_lead")
        complete_worker_team(conn, config, worker_team_id=worker_team_id, status="succeeded", actor="team_lead")
        team = team_repo.get_worker_team(conn, worker_team_id)
        if team is not None:
            ensure_parent_task_needs_review_after_team_acceptance(
                conn,
                config,
                task_id=str(team["task_id"]),
                worker_team_id=worker_team_id,
                actor="team_lead",
            )
        return True
    return False


async def record_worker_team_slice_result(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    worker_team_id: str,
    worker_team_task_id: str,
    result: WorkerSubloopRunResult,
    actor: str,
) -> None:
    latest_execution = result.attempt_results[-1].worker_execution if result.attempt_results else None
    result_ref = latest_execution.result_ref if latest_execution is not None else None
    terminal = team_task_status_from_subloop_status(result.status)
    blocker = _team_task_blocker(conn, config, latest_execution)
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=worker_team_task_id,
        status=terminal,
        worker_subloop_id=result.worker_subloop_id,
        result_ref=result_ref,
        blocker=blocker,
        actor="team_lead",
    )
    team_tasks = list_worker_team_tasks(conn, worker_team_id)
    current_team_task = next((task for task in team_tasks if task["id"] == worker_team_task_id), None)
    if terminal == "succeeded" and _is_parent_validation_task(current_team_task):
        for pending_task in [task for task in team_tasks if task["status"] == "pending"]:
            complete_worker_team_task(
                conn,
                config,
                worker_team_task_id=pending_task["id"],
                status="skipped",
                blocker="superseded by passing parent validation",
                actor="team_lead",
            )
        team_tasks = list_worker_team_tasks(conn, worker_team_id)
    pending = [task for task in team_tasks if task["status"] == "pending"]
    running = [task for task in team_tasks if task["status"] == "running"]
    if terminal == "succeeded" and pending:
        return_parent_task_to_ready(conn, config, task_id=task_id, actor=actor)
        return
    if running:
        return
    statuses = {_effective_terminal_status(task) for task in team_tasks}
    if statuses == {"succeeded"}:
        if _append_parent_validation_if_needed(
            conn,
            config,
            worker_team_id=worker_team_id,
            team_tasks=team_tasks,
        ):
            return_parent_task_to_ready(conn, config, task_id=task_id, actor=actor)
            return
        team_status = "succeeded"
    elif "blocked" in statuses:
        team_status = "blocked"
    elif "failed" in statuses:
        team_status = "failed"
    else:
        return
    if team_status in {"blocked", "failed"}:
        consolidate_worker_team_blockers(
            conn,
            config,
            worker_team_id=worker_team_id,
            status=team_status,
            actor="team_lead",
        )
    aggregate_worker_team_result(conn, config, worker_team_id=worker_team_id, status=team_status, actor="team_lead")
    complete_worker_team(conn, config, worker_team_id=worker_team_id, status=team_status, actor="team_lead")
    if team_status == "succeeded":
        ensure_parent_task_needs_review_after_team_acceptance(
            conn,
            config,
            task_id=task_id,
            worker_team_id=worker_team_id,
            actor="team_lead",
        )


def _team_task_blocker(
    conn: DatabaseConnection,
    config: Config,
    execution: object | None,
) -> str | None:
    """Persist structured blocker types alongside legacy failure text."""
    if execution is None:
        return None
    failures = list(getattr(execution, "failures", []) or [])
    result_ref = getattr(execution, "result_ref", None)
    blocker_type = None
    failure_text = "; ".join(str(failure) for failure in failures if str(failure).strip())
    evidence_blocker_type = blocker_type_from_text(failure_text)
    if evidence_blocker_type == "validation_contract_error":
        blocker_type = evidence_blocker_type
    if result_ref and blocker_type != "validation_contract_error":
        artifact = get_artifact(conn, str(result_ref))
        if artifact is not None:
            try:
                payload = json.loads(read_artifact(config, artifact["content_ref"]))
            except (OSError, TypeError, ValueError, KeyError):
                payload = {}
            blocker_report = payload.get("blocker_report") if isinstance(payload, dict) else None
            if isinstance(blocker_report, dict) and blocker_report.get("blocker_type"):
                blocker_type = str(blocker_report["blocker_type"])
    parts = []
    if blocker_type:
        parts.append(f"blocker_type:{blocker_type}")
    parts.extend(str(failure) for failure in failures if str(failure).strip())
    return "; ".join(parts) or None


def _append_integration_surface_repair_if_needed(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    team_tasks: list[dict[str, object]],
) -> bool:
    if any(_is_integration_surface_repair(task) for task in team_tasks):
        return False
    pending_implementation = [
        task
        for task in team_tasks
        if task["status"] == "pending" and not _is_parent_validation_task(task)
    ]
    blocked_implementation = [
        task
        for task in team_tasks
        if task["status"] in {"blocked", "failed"} and not _is_parent_validation_task(task)
    ]
    if not pending_implementation or not blocked_implementation:
        return False
    blocked_titles = {str(task["title"]) for task in blocked_implementation}
    if all(any(dependency in blocked_titles for dependency in task.get("dependencies", [])) for task in pending_implementation):
        return False
    team = team_repo.get_worker_team(conn, worker_team_id)
    if team is None:
        return False
    parent = team_repo.get_task(conn, str(team["task_id"]))
    if parent is None:
        return False
    acceptance = _json_list(parent["acceptance_criteria"])
    owned_paths = _json_list(parent["owned_paths"]) or _dedupe_paths(
        path
        for task in team_tasks
        for path in (task.get("owned_paths") if isinstance(task.get("owned_paths"), list) else [])
    )
    tests = _json_list(parent["test_expectations"])
    failure_summary = _integration_failure_summary(blocked_implementation, pending_implementation)
    append_worker_team_tasks(
        conn,
        config,
        worker_team_id=worker_team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Integration Surface Repair",
                goal=(
                    "Repair the remaining parent acceptance surface across the target package. "
                    "Do not stay inside one narrow slice: implement missing public methods, CLI entrypoints, "
                    "and output contracts named by the recorded failures and pending slices. "
                    f"Recorded evidence: {failure_summary}"
                ),
                owned_paths=owned_paths,
                acceptance_criteria=acceptance
                or [
                    "All parent acceptance tests pass.",
                    "Missing public API and CLI surfaces are implemented end to end.",
                ],
                test_expectations=tests or ["Run the parent acceptance test command after integration repair."],
                metadata={
                    "validation_scope": "deferred_parent",
                    "estimated_writes": max(2, len(owned_paths) or 2),
                    "implementation_pressure": True,
                    "integration_surface_repair": True,
                    "superseded_blocked_internal_task_ids": [str(task["id"]) for task in blocked_implementation],
                    "superseded_pending_internal_task_ids": [str(task["id"]) for task in pending_implementation],
                },
            )
        ],
        actor="team_lead",
    )
    for task in blocked_implementation + pending_implementation:
        complete_worker_team_task(
            conn,
            config,
            worker_team_task_id=str(task["id"]),
            status="skipped",
            blocker="superseded by integration surface repair",
            actor="team_lead",
        )
    return True


def _append_parent_validation_if_needed(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    team_tasks: list[dict[str, object]],
) -> bool:
    if any(_is_parent_validation_task(task) for task in team_tasks):
        return False
    marker_tasks = [
        task
        for task in team_tasks
        if isinstance(task.get("metadata"), dict)
        and task["status"] == "succeeded"
        and task["metadata"].get("parent_validation_needed") is True
    ]
    if not marker_tasks:
        return False
    team = team_repo.get_worker_team(conn, worker_team_id)
    if team is None:
        return False
    parent = team_repo.get_task(conn, str(team["task_id"]))
    if parent is None:
        return False
    acceptance = _json_list(parent["acceptance_criteria"])
    owned_paths = _json_list(parent["owned_paths"]) or _dedupe_paths(
        path
        for task in team_tasks
        for path in (task.get("owned_paths") if isinstance(task.get("owned_paths"), list) else [])
    )
    tests = _json_list(parent["test_expectations"])
    dependency_titles = _parent_validation_dependencies(marker_tasks, team_tasks)
    append_worker_team_tasks(
        conn,
        config,
        worker_team_id=worker_team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Run Parent Acceptance Validation",
                goal="Run the parent task acceptance validation after all implementation slices have completed.",
                owned_paths=owned_paths,
                acceptance_criteria=acceptance,
                test_expectations=tests,
                dependencies=dependency_titles,
                metadata={
                    "validation_scope": "parent",
                    "estimated_writes": 0,
                    "verification_only": True,
                    "parent_validation_appended": True,
                    "validation_contract": {
                        "schema_version": 1,
                        "primary_validation": tests,
                        "parent_acceptance_owned": acceptance,
                        "parent_validation": tests,
                        "parent_validation_role": "final_integration",
                        "requires_focused_validation": False,
                    },
                },
            )
        ],
        actor="team_lead",
    )
    return True


def _parent_validation_dependencies(
    marker_tasks: list[dict[str, object]],
    team_tasks: list[dict[str, object]],
) -> list[str]:
    titles = {
        str(task.get("title") or "")
        for task in team_tasks
        if task["status"] == "succeeded" and str(task.get("title") or "").strip()
    }
    dependencies: list[str] = []
    for task in marker_tasks:
        metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
        for title in _json_list(metadata.get("parent_validation_dependencies")):
            if title in titles and title not in dependencies:
                dependencies.append(title)
    return dependencies or sorted(titles)


def _is_integration_surface_repair(task: dict[str, object]) -> bool:
    metadata = task.get("metadata")
    return isinstance(metadata, dict) and metadata.get("integration_surface_repair") is True


def _integration_failure_summary(
    blocked_tasks: list[dict[str, object]],
    pending_tasks: list[dict[str, object]],
    *,
    limit: int = 900,
) -> str:
    blocked = "; ".join(
        f"{task.get('title')}: {' '.join(str(task.get('blocker') or '').split())[:360]}"
        for task in blocked_tasks
    )
    pending = ", ".join(str(task.get("title") or "") for task in pending_tasks if str(task.get("title") or "").strip())
    summary = f"blocked slices: {blocked}; pending slices: {pending}"
    if len(summary) <= limit:
        return summary
    return f"{summary[:limit - 3].rstrip()}..."


def _json_list(value: object) -> list[str]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return []
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _dedupe_paths(paths: object) -> list[str]:
    seen: set[str] = set()
    values: list[str] = []
    for path in paths:
        text = str(path).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        values.append(text)
    return values


def _is_parent_validation_task(task: dict[str, object] | None) -> bool:
    if not isinstance(task, dict):
        return False
    metadata = task.get("metadata")
    return isinstance(metadata, dict) and metadata.get("validation_scope") == "parent"


def _effective_terminal_status(task: dict[str, object]) -> str:
    if task["status"] == "skipped" and str(task.get("blocker") or "").startswith(
        (
            "continued by same-slice worker-team parent review",
            "superseded by team-lead replan",
            "superseded by passing parent validation",
            "superseded by integration surface repair",
        )
    ):
        return "succeeded"
    return str(task["status"])


def return_parent_task_to_ready(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    actor: str,
) -> None:
    task = dispatcher_repo.get_task_status(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    if task["status"] != "ready":
        dispatcher_repo.set_task_ready(conn, task_id=task_id, updated_at=now())
        record_event(
            conn,
            config,
            actor=actor,
            event_type="task.transitioned",
            target_type="task",
            target_id=task_id,
            metadata={"from": task["status"], "to": "ready", "reason": "worker_team_internal_task_completed"},
        )
