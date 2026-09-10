"""Worker-team record and internal-task lifecycle facade.

This module owns the persistent lifecycle for worker teams and their internal
tasks: create teams, create task records from prepared specs, list and fetch team
state, start/complete team tasks, and complete teams.

Team-lead decomposition, team-task prompt plans, terminal result artifacts, and
blocker consolidation live in adjacent modules and are re-exported here for the
existing worker-domain API.
"""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now, read_artifact
from ..monitoring.audit import record_event
from ..monitoring.storage.repositories.artifacts import get_artifact
from ..runtime.config import Config
from ..runtime.constants import WORKER_TEAM_STATUSES, WORKER_TEAM_TASK_STATUSES
from .storage.repositories import worker_teams as team_repo
from .storage.repositories import worker_dispatcher as dispatcher_repo
from .storage.repositories import worker_execution as execution_repo
from .subloop_attempts import list_worker_attempts
from .team_decomposition import replan_worker_team_with_model
from .team_results import aggregate_worker_team_result, consolidate_worker_team_blockers, create_worker_team_parent_review
from .team_specs import (
    DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS,
    WorkerTeamTaskSpec,
)
from .team_task_plans import worker_team_task_plan
from .task_intent import task_intent_metadata
from .team_validation import validate_task_spec, validate_task_specs_dependencies
from .team_views import team_dict, team_task_dict
from .tool_contracts import MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS, MAX_WORKER_READ_FILE_REQUESTS


def create_worker_team(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    team_lead_role: str = "team_lead",
    max_internal_tasks: int = DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS,
    started_by: str = "orchestrator",
    metadata: dict[str, Any] | None = None,
    actor: str = "orchestrator",
) -> str:
    task = team_repo.get_task(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    if max_internal_tasks < 1:
        raise ValueError("max_internal_tasks must be at least 1")
    team_id = str(uuid.uuid4())
    timestamp = now()
    team_repo.insert_worker_team(
        conn,
        team_id=team_id,
        task_id=task_id,
        project_id=task["project_id"],
        team_lead_role=team_lead_role,
        max_internal_tasks=max_internal_tasks,
        started_by=started_by,
        started_at=timestamp,
        metadata_json=json.dumps(metadata or {}, sort_keys=True),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.created",
        target_type="worker_team",
        target_id=team_id,
        metadata={
            "task_id": task_id,
            "project_id": task["project_id"],
            "team_lead_role": team_lead_role,
            "max_internal_tasks": max_internal_tasks,
        },
    )
    return team_id


def create_worker_team_tasks(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    specs: list[WorkerTeamTaskSpec],
    actor: str = "team_lead",
) -> list[str]:
    team = team_repo.get_worker_team(conn, worker_team_id)
    if team is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    if not specs:
        raise ValueError("worker team requires at least one internal task")
    if len(specs) > team["max_internal_tasks"]:
        raise ValueError("worker team internal task limit exceeded")
    if team_repo.count_worker_team_tasks(conn, worker_team_id):
        raise ValueError("worker team tasks already exist")
    validate_task_specs_dependencies(specs)
    timestamp = now()
    ids: list[str] = []
    for sequence, spec in enumerate(specs, start=1):
        validate_task_spec(spec)
        team_task_id = str(uuid.uuid4())
        ids.append(team_task_id)
        team_repo.insert_worker_team_task(
            conn,
            team_task_id=team_task_id,
            worker_team_id=worker_team_id,
            task_id=team["task_id"],
            project_id=team["project_id"],
            sequence=sequence,
            title=spec.title,
            goal=spec.goal,
            owned_paths_json=json.dumps(spec.owned_paths),
            acceptance_criteria_json=json.dumps(spec.acceptance_criteria),
            test_expectations_json=json.dumps(spec.test_expectations),
            dependencies_json=json.dumps(spec.dependencies),
            assigned_role=spec.assigned_role,
            metadata_json=json.dumps(spec.metadata, sort_keys=True),
        )
    team_repo.set_worker_team_status(conn, worker_team_id=worker_team_id, status="planning")
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.decomposed",
        target_type="worker_team",
        target_id=worker_team_id,
        metadata={"task_count": len(ids), "created_at": timestamp},
    )
    return ids


def append_worker_team_tasks(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    specs: list[WorkerTeamTaskSpec],
    actor: str = "team_lead",
) -> list[str]:
    team = team_repo.get_worker_team(conn, worker_team_id)
    if team is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    if not specs:
        raise ValueError("worker team append requires at least one internal task")
    existing_prior_titles = {
        str(task["title"])
        for task in list_worker_team_tasks(conn, worker_team_id)
        if str(task["status"]) in {"succeeded", "skipped"}
    }
    validate_task_specs_dependencies(specs, existing_prior_titles=existing_prior_titles)
    next_sequence = team_repo.max_worker_team_task_sequence(conn, worker_team_id) + 1
    ids: list[str] = []
    for offset, spec in enumerate(specs):
        validate_task_spec(spec)
        team_task_id = str(uuid.uuid4())
        ids.append(team_task_id)
        team_repo.insert_worker_team_task(
            conn,
            team_task_id=team_task_id,
            worker_team_id=worker_team_id,
            task_id=team["task_id"],
            project_id=team["project_id"],
            sequence=next_sequence + offset,
            title=spec.title,
            goal=spec.goal,
            owned_paths_json=json.dumps(spec.owned_paths),
            acceptance_criteria_json=json.dumps(spec.acceptance_criteria),
            test_expectations_json=json.dumps(spec.test_expectations),
            dependencies_json=json.dumps(spec.dependencies),
            assigned_role=spec.assigned_role,
            metadata_json=json.dumps(spec.metadata, sort_keys=True),
        )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.replanned_tasks_appended",
        target_type="worker_team",
        target_id=worker_team_id,
        metadata={"task_count": len(ids), "worker_team_task_ids": ids},
    )
    return ids


def attach_worker_team_decomposition_metadata(
    conn: DatabaseConnection,
    *,
    worker_team_id: str,
    decomposition_source: str,
    model_invocation_id: str | None,
) -> None:
    row = team_repo.get_worker_team_metadata(conn, worker_team_id)
    if row is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    metadata = json.loads(row["metadata"])
    metadata["decomposition_source"] = decomposition_source
    if model_invocation_id is not None:
        metadata["decomposition_model_invocation_id"] = model_invocation_id
    team_repo.update_worker_team_metadata(
        conn,
        worker_team_id=worker_team_id,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )


def get_worker_team(conn: DatabaseConnection, worker_team_id: str) -> dict[str, Any]:
    row = team_repo.get_worker_team(conn, worker_team_id)
    if row is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    return team_dict(row)


def list_worker_teams(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    task_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    if status is not None and status not in WORKER_TEAM_STATUSES:
        raise ValueError(f"invalid worker team status: {status}")
    clauses: list[str] = []
    params: list[str] = []
    for column, value in [("project_id", project_id), ("task_id", task_id), ("status", status)]:
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    rows = team_repo.list_worker_teams(conn, clauses=clauses, params=params)
    return [team_dict(row) for row in rows]


def worker_team_parent_review_summary(team: dict[str, Any]) -> dict[str, Any]:
    metadata = team["metadata"]
    parent_review = metadata.get("parent_review")
    last_decision = metadata.get("last_parent_review_decision")
    current_review = parent_review if isinstance(parent_review, dict) else None
    if current_review is None and isinstance(last_decision, dict):
        review_from_decision = last_decision.get("review")
        current_review = review_from_decision if isinstance(review_from_decision, dict) else None
    return {
        "worker_team_id": team["id"],
        "task_id": team["task_id"],
        "project_id": team["project_id"],
        "team_status": team["status"],
        "pending_review": isinstance(parent_review, dict),
        "recommended_action": current_review.get("recommended_action") if current_review else None,
        "reason": current_review.get("reason") if current_review else None,
        "retry_internal_task_ids": current_review.get("retry_internal_task_ids", []) if current_review else [],
        "accepted_internal_task_ids": current_review.get("accepted_internal_task_ids", []) if current_review else [],
        "last_decision": last_decision.get("decision") if isinstance(last_decision, dict) else None,
        "last_decision_at": last_decision.get("applied_at") if isinstance(last_decision, dict) else None,
        "current_review": parent_review,
        "last_parent_review_decision": last_decision,
    }


def get_worker_team_parent_review_summary(conn: DatabaseConnection, worker_team_id: str) -> dict[str, Any]:
    return worker_team_parent_review_summary(get_worker_team(conn, worker_team_id))


def list_worker_team_parent_review_summaries(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    task_id: str | None = None,
    status: str | None = None,
    decision: str | None = None,
    pending_only: bool = False,
) -> list[dict[str, Any]]:
    summaries = [
        worker_team_parent_review_summary(team)
        for team in list_worker_teams(conn, project_id=project_id, task_id=task_id, status=status)
    ]
    if pending_only:
        summaries = [summary for summary in summaries if summary["pending_review"]]
    if decision is not None:
        summaries = [
            summary
            for summary in summaries
            if summary["recommended_action"] == decision or summary["last_decision"] == decision
        ]
    return [
        summary
        for summary in summaries
        if summary["pending_review"] or summary["last_decision"] is not None
    ]


def list_worker_team_tasks(
    conn: DatabaseConnection,
    worker_team_id: str,
    *,
    status: str | None = None,
) -> list[dict[str, Any]]:
    if status is not None and status not in WORKER_TEAM_TASK_STATUSES:
        raise ValueError(f"invalid worker team task status: {status}")
    clauses = ["worker_team_id = ?"]
    params = [worker_team_id]
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    rows = team_repo.list_worker_team_tasks(conn, worker_team_id=worker_team_id, clauses=clauses, params=params)
    return [team_task_dict(row) for row in rows]


def get_worker_team_task(conn: DatabaseConnection, worker_team_task_id: str) -> dict[str, Any]:
    row = team_repo.get_worker_team_task(conn, worker_team_task_id)
    if row is None:
        raise ValueError(f"worker team task not found: {worker_team_task_id}")
    return team_task_dict(row)


def next_pending_worker_team_task(conn: DatabaseConnection, worker_team_id: str) -> dict[str, Any] | None:
    ready_tasks = list_ready_worker_team_tasks(conn, worker_team_id, limit=1)
    return ready_tasks[0] if ready_tasks else None


def list_ready_worker_team_tasks(
    conn: DatabaseConnection,
    worker_team_id: str,
    *,
    config: Config | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    rows = team_repo.list_all_worker_team_tasks(conn, worker_team_id)
    completed_titles = {
        row["title"]
        for row in rows
        if row["status"] == "succeeded"
        or (row["status"] == "skipped" and str(row["blocker"] or "").startswith("superseded by team-lead replan"))
    }
    completed_ids = {
        row["id"]
        for row in rows
        if row["status"] == "succeeded"
        or (row["status"] == "skipped" and str(row["blocker"] or "").startswith("superseded by team-lead replan"))
    }
    ready: list[dict[str, Any]] = []
    parent_tests_already_passed = config is not None and any(
        _succeeded_deferred_slice_passed_parent_tests(conn, config, row) for row in rows
    )
    for row in rows:
        if row["status"] != "pending":
            continue
        if parent_tests_already_passed and _row_validation_scope(row) == "parent":
            ready.append(team_task_dict(row))
            continue
        dependencies = json.loads(row["dependencies"])
        if all(dependency in completed_titles or dependency in completed_ids for dependency in dependencies):
            ready.append(team_task_dict(row))
    ready = _prioritize_replanned_repair_tasks(rows, ready)
    ready = _prioritize_parent_validation_if_parent_tests_passed(conn, config, rows, ready)
    if limit is not None:
        ready = ready[:limit]
    return ready


def _prioritize_replanned_repair_tasks(rows: list[Any], ready: list[dict[str, Any]]) -> list[dict[str, Any]]:
    superseded_ids = {
        row["id"]
        for row in rows
        if row["status"] == "skipped" and str(row["blocker"] or "").startswith("superseded by team-lead replan")
    }
    if not superseded_ids:
        return ready
    superseded_titles = {row["title"] for row in rows if row["id"] in superseded_ids}
    repair_ids = {
        row["id"]
        for row in rows
        if row["status"] == "pending" and superseded_ids.intersection(_replan_retry_internal_task_ids(row))
    }
    ready_repair_ids = {task["id"] for task in ready if task["id"] in repair_ids}
    if not ready_repair_ids:
        return ready
    blocked_downstream_ids = {
        task["id"]
        for task in ready
        if task["id"] not in ready_repair_ids
        and any(dependency in superseded_titles or dependency in superseded_ids for dependency in task.get("dependencies", []))
    }
    repair_tasks = [task for task in ready if task["id"] in ready_repair_ids]
    other_tasks = [task for task in ready if task["id"] not in ready_repair_ids and task["id"] not in blocked_downstream_ids]
    return repair_tasks + other_tasks


def _replan_retry_internal_task_ids(row: Any) -> set[str]:
    try:
        metadata = json.loads(row["metadata"])
    except (KeyError, TypeError, json.JSONDecodeError):
        return set()
    if not metadata.get("replanned"):
        return set()
    retry_ids = metadata.get("replan_retry_internal_task_ids")
    if not isinstance(retry_ids, list):
        return set()
    return {str(task_id) for task_id in retry_ids}


def _prioritize_parent_validation_if_parent_tests_passed(
    conn: DatabaseConnection,
    config: Config | None,
    rows: list[Any],
    ready: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if config is None or len(ready) < 2:
        return ready
    validation_tasks = [task for task in ready if task.get("metadata", {}).get("validation_scope") == "parent"]
    if not validation_tasks:
        return ready
    if not any(_succeeded_deferred_slice_passed_parent_tests(conn, config, row) for row in rows):
        return ready
    validation_ids = {task["id"] for task in validation_tasks}
    return validation_tasks + [task for task in ready if task["id"] not in validation_ids]


def _succeeded_deferred_slice_passed_parent_tests(conn: DatabaseConnection, config: Config, row: Any) -> bool:
    if row["status"] != "succeeded":
        return False
    if _row_validation_scope(row) != "deferred_parent":
        return False
    result_ref = row["result_ref"]
    if not result_ref:
        return False
    artifact = get_artifact(conn, str(result_ref))
    if artifact is None:
        return False
    try:
        payload = json.loads(read_artifact(config, artifact["content_ref"]))
    except (OSError, TypeError, ValueError, KeyError):
        return False
    if not isinstance(payload, dict):
        return False
    changed_files = payload.get("changed_files")
    tests_run = payload.get("tests_run")
    acceptance_coverage = payload.get("acceptance_criteria_coverage")
    return (
        payload.get("test_status") == "passed"
        and isinstance(changed_files, list)
        and any(isinstance(path, str) and path for path in changed_files)
        and isinstance(tests_run, list)
        and any(isinstance(command, str) and command.strip() for command in tests_run)
        and _covers_parent_acceptance(conn, row, acceptance_coverage)
    )


def _row_validation_scope(row: Any) -> str:
    try:
        metadata = json.loads(row["metadata"] or "{}")
    except (TypeError, json.JSONDecodeError, KeyError, IndexError):
        metadata = {}
    return str(metadata.get("validation_scope") or "slice")


def _covers_parent_acceptance(conn: DatabaseConnection, row: Any, acceptance_coverage: object) -> bool:
    if not isinstance(acceptance_coverage, list):
        return False
    parent = team_repo.get_task(conn, str(row["task_id"]))
    if parent is None:
        return False
    try:
        parent_acceptance = json.loads(parent["acceptance_criteria"] or "[]")
    except (TypeError, json.JSONDecodeError, KeyError, IndexError):
        parent_acceptance = []
    if len(acceptance_coverage) < len(parent_acceptance):
        return False
    return not any("unsatisfied" in str(item).lower() for item in acceptance_coverage)


def start_worker_team_task(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_task_id: str,
    actor: str = "team_lead",
) -> None:
    _set_worker_team_task_status(conn, config, worker_team_task_id=worker_team_task_id, status="running", actor=actor)
    task = team_repo.get_worker_team_task_owner(conn, worker_team_task_id)
    if task is not None:
        team_repo.set_worker_team_status(conn, worker_team_id=task["worker_team_id"], status="running")


def complete_worker_team_task(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_task_id: str,
    status: str,
    worker_subloop_id: str | None = None,
    result_ref: str | None = None,
    blocker: str | None = None,
    actor: str = "team_lead",
) -> None:
    if status not in WORKER_TEAM_TASK_STATUSES - {"pending", "running"}:
        raise ValueError(f"invalid terminal worker team task status: {status}")
    timestamp = now()
    team_repo.complete_worker_team_task(
        conn,
        worker_team_task_id=worker_team_task_id,
        status=status,
        worker_subloop_id=worker_subloop_id,
        result_ref=result_ref,
        blocker=blocker,
        completed_at=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team_task.completed",
        target_type="worker_team_task",
        target_id=worker_team_task_id,
        metadata={
            "status": status,
            "worker_subloop_id": worker_subloop_id,
            "result_ref": result_ref,
            "blocker": blocker,
        },
    )


def complete_worker_team(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    status: str,
    actor: str = "team_lead",
) -> None:
    if status not in WORKER_TEAM_STATUSES - {"created", "planning", "running"}:
        raise ValueError(f"invalid terminal worker team status: {status}")
    timestamp = now()
    team_repo.complete_worker_team(conn, worker_team_id=worker_team_id, status=status, completed_at=timestamp)
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.completed",
        target_type="worker_team",
        target_id=worker_team_id,
        metadata={"status": status},
    )


def apply_worker_team_parent_review(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    decision: str | None = None,
    actor: str = "operator",
) -> dict[str, Any]:
    team = get_worker_team(conn, worker_team_id)
    review = create_worker_team_parent_review(conn, config, worker_team_id=worker_team_id, actor=actor)
    selected_decision = decision or str(review["recommended_action"])
    if selected_decision not in {"accept", "continue_some", "retry_some", "retry_all"}:
        raise ValueError(f"invalid worker team parent review decision: {selected_decision}")
    if selected_decision == "accept":
        if team["status"] != "succeeded":
            complete_worker_team(conn, config, worker_team_id=worker_team_id, status="succeeded", actor=actor)
        _record_parent_review_decision(
            conn,
            config,
            worker_team_id=worker_team_id,
            decision=selected_decision,
            review=review,
            actor=actor,
        )
        ensure_parent_task_needs_review_after_team_acceptance(
            conn,
            config,
            task_id=str(team["task_id"]),
            actor=actor,
        )
        return review
    retry_ids = _review_retry_task_ids(review, selected_decision)
    team_tasks = list_worker_team_tasks(conn, worker_team_id)
    valid_task_ids = {str(task["id"]) for task in team_tasks}
    unknown_task_ids = [task_id for task_id in retry_ids if task_id not in valid_task_ids]
    if unknown_task_ids:
        raise ValueError(f"parent review references unknown worker team tasks: {unknown_task_ids}")
    if not retry_ids:
        raise ValueError(f"{selected_decision} requires at least one retry internal task")
    team_repo.reopen_worker_team(conn, worker_team_id=worker_team_id, status="planning")
    dispatcher_repo.set_task_ready(conn, task_id=str(team["task_id"]), updated_at=now())
    if selected_decision == "continue_some":
        new_task_ids = _continue_worker_team_tasks(
            conn,
            config,
            worker_team_id=worker_team_id,
            retry_internal_task_ids=retry_ids,
            review=review,
            actor=actor,
        )
        _record_parent_review_decision(
            conn,
            config,
            worker_team_id=worker_team_id,
            decision=selected_decision,
            review=review,
            actor=actor,
            retry_internal_task_ids=retry_ids,
        )
        record_event(
            conn,
            config,
            actor=actor,
            event_type="worker_team.parent_review.continue_applied",
            target_type="worker_team",
            target_id=worker_team_id,
            metadata={
                "task_id": team["task_id"],
                "decision": selected_decision,
                "continued_internal_task_ids": retry_ids,
                "new_internal_task_ids": new_task_ids,
                "parent_task_status": "ready",
            },
        )
        return review
    _record_parent_review_decision(
        conn,
        config,
        worker_team_id=worker_team_id,
        decision=selected_decision,
        review=review,
        actor=actor,
        retry_internal_task_ids=retry_ids,
    )
    _record_pending_replan(conn, worker_team_id=worker_team_id, retry_internal_task_ids=retry_ids, review=review, actor=actor)
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.parent_review.retry_applied",
        target_type="worker_team",
        target_id=worker_team_id,
        metadata={
            "task_id": team["task_id"],
            "decision": selected_decision,
            "retry_internal_task_ids": retry_ids,
            "parent_task_status": "ready",
        },
    )
    return review


def replan_worker_team_if_requested(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    team_lead_client: Any,
    actor: str = "team_lead",
) -> list[str]:
    team = get_worker_team(conn, worker_team_id)
    pending_replan = team["metadata"].get("pending_replan")
    if not isinstance(pending_replan, dict):
        return []
    retry_ids = [str(task_id) for task_id in pending_replan.get("retry_internal_task_ids", [])]
    if not retry_ids:
        _clear_pending_replan(conn, worker_team_id=worker_team_id, replan_status="skipped_empty")
        return []
    team_tasks = list_worker_team_tasks(conn, worker_team_id)
    review = pending_replan.get("review") if isinstance(pending_replan.get("review"), dict) else {}
    # A second model decomposition after a failed replan only multiplied
    # internal tasks in practice. Reuse the failed slices after the first
    # model replan and keep the retry inside the worker-team subloop.
    if team["metadata"].get("replan_history"):
        new_task_ids = _continue_worker_team_tasks(
            conn,
            config,
            worker_team_id=worker_team_id,
            retry_internal_task_ids=retry_ids,
            review=review,
            actor=actor,
        )
        _clear_pending_replan(
            conn,
            worker_team_id=worker_team_id,
            replan_status="continued_same_slice",
            replacement_task_ids=new_task_ids,
        )
        record_event(
            conn,
            config,
            actor=actor,
            event_type="worker_team.replan_reused_slice",
            target_type="worker_team",
            target_id=worker_team_id,
            metadata={"retry_internal_task_ids": retry_ids, "replacement_task_ids": new_task_ids},
        )
        return new_task_ids
    specs, invocation_id = replan_worker_team_with_model(
        conn,
        config,
        worker_team=team,
        team_tasks=team_tasks,
        retry_internal_task_ids=retry_ids,
        review=review,
        client=team_lead_client,
        max_internal_tasks=team["max_internal_tasks"],
        actor=actor,
    )
    timestamp = now()
    for task_id in retry_ids:
        team_repo.skip_worker_team_task_for_replan(
            conn,
            worker_team_task_id=task_id,
            blocker="superseded by team-lead replan",
            completed_at=timestamp,
        )
    new_task_ids = append_worker_team_tasks(conn, config, worker_team_id=worker_team_id, specs=specs, actor=actor)
    _clear_pending_replan(
        conn,
        worker_team_id=worker_team_id,
        replan_status="completed",
        model_invocation_id=invocation_id,
        replacement_task_ids=new_task_ids,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.replanned",
        target_type="worker_team",
        target_id=worker_team_id,
        metadata={
            "retry_internal_task_ids": retry_ids,
            "replacement_task_ids": new_task_ids,
            "model_invocation_id": invocation_id,
        },
    )
    return new_task_ids


def _set_worker_team_task_status(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_task_id: str,
    status: str,
    actor: str,
) -> None:
    if status not in WORKER_TEAM_TASK_STATUSES:
        raise ValueError(f"invalid worker team task status: {status}")
    timestamp = now()
    team_repo.set_worker_team_task_started_status(
        conn,
        worker_team_task_id=worker_team_task_id,
        status=status,
        started_at=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team_task.status_changed",
        target_type="worker_team_task",
        target_id=worker_team_task_id,
        metadata={"status": status},
    )


def _review_retry_task_ids(review: dict[str, Any], decision: str) -> list[str]:
    # The review payload already contains the current retryable slices. The
    # full internal task list includes historical, skipped, and pending
    # slices, so using it for retry_all would recreate work that was never
    # stalled and grow the team on every parent tick.
    retry_ids = [str(task_id) for task_id in review.get("retry_internal_task_ids", [])]
    if decision in {"continue_some", "retry_some", "retry_all"}:
        return retry_ids
    return []


def _continue_worker_team_tasks(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    retry_internal_task_ids: list[str],
    review: dict[str, Any],
    actor: str,
) -> list[str]:
    team_tasks = list_worker_team_tasks(conn, worker_team_id)
    tasks_by_id = {str(task["id"]): task for task in team_tasks}
    timestamp = now()
    specs: list[WorkerTeamTaskSpec] = []
    reused_task_ids: list[str] = []
    used_titles = {str(task["title"]) for task in team_tasks}
    for task_id in retry_internal_task_ids:
        original = tasks_by_id[task_id]
        metadata = dict(original["metadata"]) if isinstance(original.get("metadata"), dict) else {}
        prior_changed_files = _prior_changed_files(conn, config, original, tasks_by_id)
        prior_attempts = _task_attempts(conn, original, tasks_by_id)
        verification_only = _needs_verification_continuation(original, prior_changed_files, prior_attempts)
        retry_policy = (review.get("retry_policies") or {}).get(str(task_id), {})
        retry_mode = retry_policy.get("mode")
        if retry_mode == "implementation_repair":
            # A classifier-selected implementation repair is an explicit
            # override of the generic "changed files need verification"
            # heuristic. The worker must get another opportunity to edit the
            # broken implementation before a validation-only continuation.
            verification_only = False
            metadata["verification_only"] = False
            metadata["implementation_pressure"] = True
            estimated_writes = metadata.get("estimated_writes", 1)
            if not isinstance(estimated_writes, int) or isinstance(estimated_writes, bool) or estimated_writes <= 0:
                estimated_writes = 1
            metadata["estimated_writes"] = estimated_writes
            metadata["task_intent"] = task_intent_metadata(
                task_kind="implementation",
                deliverable_types=["code_change"],
                estimated_writes=estimated_writes,
                requires_code_change=True,
                allows_no_change=False,
                requires_discovery=False,
                scope_kind="implementation_slice",
            )
            if metadata.get("repair_task_for_worker_team_task_id"):
                # Keep one stable repair task per failing slice. Resetting it
                # preserves the audit lineage without appending descendants.
                team_repo.reset_worker_team_task_for_retry(conn, worker_team_task_id=task_id)
                reused_task_ids.append(task_id)
                record_event(
                    conn,
                    config,
                    actor=actor,
                    event_type="worker_team.repair_task.reused",
                    target_type="worker_team_task",
                    target_id=task_id,
                    metadata={"retry_mode": retry_mode, "repair_failure": metadata.get("repair_failure")},
                )
                continue
        elif retry_mode == "validation_only":
            verification_only = True
        if metadata.get("continued_from_worker_team_task_id"):
            team_repo.reset_worker_team_task_for_retry(conn, worker_team_task_id=task_id)
            reused_task_ids.append(task_id)
            record_event(
                conn,
                config,
                actor=actor,
                event_type="worker_team.continuation_task.reused",
                target_type="worker_team_task",
                target_id=task_id,
                metadata={"retry_mode": retry_mode, "reason": review.get("reason")},
            )
            continue
        prior_max_read_file_requests = metadata.get("max_read_file_requests")
        if not isinstance(prior_max_read_file_requests, int) or isinstance(prior_max_read_file_requests, bool):
            prior_max_read_file_requests = MAX_WORKER_READ_FILE_REQUESTS
        metadata.update({
            "continued_from_worker_team_task_id": task_id,
            "continuation_reason": review.get("reason"),
            "retry_policy": retry_policy,
            "retry_mode": retry_mode,
            "estimated_writes": 0 if verification_only else metadata.get("estimated_writes", 0),
            "max_read_file_requests": max(
                prior_max_read_file_requests,
                MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS,
            ),
        })
        if prior_changed_files:
            metadata["prior_changed_files"] = prior_changed_files
        if verification_only:
            metadata.update({
                "verification_only": True,
                "implementation_pressure": False,
                "prior_changed_files": prior_changed_files,
                "task_intent": task_intent_metadata(
                    task_kind="verification",
                    deliverable_types=["analysis_report"],
                    estimated_writes=0,
                    requires_code_change=False,
                    allows_no_change=True,
                    requires_discovery=False,
                    scope_kind="verification_slice",
                ),
            })
        title = _continuation_title(str(original["title"]), used_titles)
        used_titles.add(title)
        goal = str(original["goal"])
        acceptance_criteria = list(original["acceptance_criteria"])
        test_expectations = list(original["test_expectations"])
        if retry_mode == "implementation_repair":
            failure_summary = str(original.get("blocker") or retry_policy.get("reason") or "implementation failure")
            failure_summary = " ".join(failure_summary.split())[:1000]
            goal = (
                "Repair the implementation failure in this slice. Apply the smallest code change that fixes the "
                "recorded failure; do not only rerun validation. Failure evidence: "
                f"{failure_summary}"
            )
            acceptance_criteria = [
                "Implement the smallest code change that fixes the recorded failure.",
                "Run focused validation for the repaired code path.",
                "Report the changed files and the validation result.",
            ]
            test_expectations = test_expectations or [
                "Run the narrowest relevant test command after implementing the repair."
            ]
            metadata["repair_failure"] = failure_summary
            metadata["repair_task_for_worker_team_task_id"] = task_id
        elif verification_only:
            goal = (
                "Verify the existing changes from the previous attempt without editing files again. "
                f"Previously changed files: {', '.join(prior_changed_files)}. "
                "Run the narrowest relevant checks and report concrete evidence."
            )
            acceptance_criteria = [
                "Do not modify files unless a verification failure proves the prior change is incomplete.",
                f"Verify the recorded changes in: {', '.join(prior_changed_files)}.",
                "Submit an analysis_report with the commands run, results, and any remaining blocker.",
            ]
            test_expectations = test_expectations or [
                "Run the focused test or validation command for the previously changed files."
            ]
        specs.append(
            WorkerTeamTaskSpec(
                title=title,
                goal=goal,
                owned_paths=list(original["owned_paths"]),
                acceptance_criteria=acceptance_criteria,
                test_expectations=test_expectations,
                dependencies=list(original["dependencies"]),
                assigned_role=str(original["assigned_role"]),
                metadata=metadata,
            )
        )
        team_repo.skip_worker_team_task_for_replan(
            conn,
            worker_team_task_id=task_id,
            blocker="continued by same-slice worker-team parent review",
            completed_at=timestamp,
        )
    appended_task_ids = append_worker_team_tasks(
        conn,
        config,
        worker_team_id=worker_team_id,
        specs=specs,
        actor=actor,
    ) if specs else []
    return reused_task_ids + appended_task_ids


def _prior_changed_files(
    conn: DatabaseConnection,
    config: Config,
    task: dict[str, Any],
    tasks_by_id: dict[str, dict[str, Any]],
) -> list[str]:
    """Collect changed-file evidence across the complete continuation lineage."""
    changed_files: set[str] = set()
    for lineage_task in _task_lineage(task, tasks_by_id):
        metadata = lineage_task.get("metadata") if isinstance(lineage_task.get("metadata"), dict) else {}
        values = metadata.get("prior_changed_files") if isinstance(metadata, dict) else []
        if isinstance(values, list):
            changed_files.update(str(path) for path in values if str(path).strip())
        subloop_id = lineage_task.get("worker_subloop_id")
        if subloop_id:
            for attempt in list_worker_attempts(conn, str(subloop_id)):
                attempt_metadata = attempt.get("metadata") if isinstance(attempt.get("metadata"), dict) else {}
                attempt_files = attempt_metadata.get("changed_files") if isinstance(attempt_metadata, dict) else []
                if isinstance(attempt_files, list):
                    changed_files.update(str(path) for path in attempt_files if str(path).strip())
        result_ref = lineage_task.get("result_ref")
        if result_ref:
            artifact = execution_repo.get_artifact(conn, str(result_ref))
            if artifact is not None:
                try:
                    payload = json.loads(read_artifact(config, artifact["content_ref"]))
                except (OSError, json.JSONDecodeError):
                    payload = {}
                result_files = payload.get("changed_files") if isinstance(payload, dict) else []
                if isinstance(result_files, list):
                    changed_files.update(str(path) for path in result_files if str(path).strip())
    return sorted(changed_files)


def _task_attempts(
    conn: DatabaseConnection,
    task: dict[str, Any],
    tasks_by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    attempts: list[dict[str, Any]] = []
    for lineage_task in _task_lineage(task, tasks_by_id):
        subloop_id = lineage_task.get("worker_subloop_id")
        if subloop_id:
            attempts.extend(list_worker_attempts(conn, str(subloop_id)))
    return attempts


def _task_lineage(task: dict[str, Any], tasks_by_id: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    lineage: list[dict[str, Any]] = []
    current = task
    seen: set[str] = set()
    while current:
        current_id = str(current.get("id"))
        if current_id in seen:
            break
        seen.add(current_id)
        lineage.append(current)
        metadata = current.get("metadata") if isinstance(current.get("metadata"), dict) else {}
        parent_id = metadata.get("continued_from_worker_team_task_id")
        current = tasks_by_id.get(str(parent_id)) if parent_id else None
    return lineage


def _needs_verification_continuation(
    task: dict[str, Any],
    prior_changed_files: list[str],
    attempts: list[dict[str, Any]],
) -> bool:
    """Retry verification when implementation evidence exists but acceptance did not."""
    if not prior_changed_files:
        return False
    metadata = task.get("metadata") if isinstance(task.get("metadata"), dict) else {}
    if metadata.get("verification_only"):
        return False
    intent = metadata.get("task_intent") if isinstance(metadata.get("task_intent"), dict) else {}
    deliverables = intent.get("deliverable_types", []) if isinstance(intent, dict) else []
    implementation_intent = bool(metadata.get("verification_only")) or bool(intent.get("requires_code_change")) or str(intent.get("task_kind") or "").lower() in {
        "implementation",
        "refactor",
        "bugfix",
        "docs_change",
        "test_change",
        "tooling_change",
    }
    if not implementation_intent and not {"code_change", "test_change", "docs_change", "tooling_change"}.intersection(
        str(item).lower() for item in deliverables
    ):
        return False
    latest_critique = str(task.get("blocker") or "")
    for attempt in attempts:
        latest_critique = str(attempt.get("critique") or latest_critique)
    text = latest_critique.lower()
    return any(marker in text for marker in (
        "test",
        "verification",
        "evidence",
        "validation",
        "result_contract",
        "changed_files",
    ))


def _continuation_title(base_title: str, used_titles: set[str]) -> str:
    candidate = f"{base_title} continuation"
    suffix = 2
    while candidate in used_titles:
        candidate = f"{base_title} continuation {suffix}"
        suffix += 1
    return candidate


def _record_parent_review_decision(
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
    if decision == "accept":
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


def ensure_parent_task_needs_review_after_team_acceptance(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    actor: str,
) -> None:
    task = dispatcher_repo.get_task_status(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    if task["status"] not in {"ready", "running"}:
        return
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


def _record_pending_replan(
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


def _clear_pending_replan(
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
