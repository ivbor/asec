"""Worker-team record and internal-task lifecycle facade.

This module owns the persistent lifecycle for worker teams and their internal
tasks: create teams, create task records from prepared specs, list and fetch team
state, start/complete team tasks, and complete teams.

Team-lead decomposition, team-task prompt plans, terminal result artifacts, and
blocker consolidation live in adjacent modules and are re-exported here for the
existing worker-domain API.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from ..runtime.constants import WORKER_TEAM_STATUSES, WORKER_TEAM_TASK_STATUSES
from .storage.repositories import worker_teams as team_repo
from .storage.repositories import worker_dispatcher as dispatcher_repo
from .team_decomposition import replan_worker_team_with_model
from .team_results import aggregate_worker_team_result, consolidate_worker_team_blockers, create_worker_team_parent_review
from .team_specs import (
    DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS,
    WorkerTeamTaskSpec,
)
from .team_task_plans import worker_team_task_plan
from .team_validation import validate_task_spec, validate_task_specs_dependencies
from .team_views import team_dict, team_task_dict
from .tool_contracts import MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS, MAX_WORKER_READ_FILE_REQUESTS


def create_worker_team(
    conn: sqlite3.Connection,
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
    conn: sqlite3.Connection,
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
    conn: sqlite3.Connection,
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
    conn: sqlite3.Connection,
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


def get_worker_team(conn: sqlite3.Connection, worker_team_id: str) -> dict[str, Any]:
    row = team_repo.get_worker_team(conn, worker_team_id)
    if row is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    return team_dict(row)


def list_worker_teams(
    conn: sqlite3.Connection,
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


def get_worker_team_parent_review_summary(conn: sqlite3.Connection, worker_team_id: str) -> dict[str, Any]:
    return worker_team_parent_review_summary(get_worker_team(conn, worker_team_id))


def list_worker_team_parent_review_summaries(
    conn: sqlite3.Connection,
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
    conn: sqlite3.Connection,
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


def get_worker_team_task(conn: sqlite3.Connection, worker_team_task_id: str) -> dict[str, Any]:
    row = team_repo.get_worker_team_task(conn, worker_team_task_id)
    if row is None:
        raise ValueError(f"worker team task not found: {worker_team_task_id}")
    return team_task_dict(row)


def next_pending_worker_team_task(conn: sqlite3.Connection, worker_team_id: str) -> dict[str, Any] | None:
    ready_tasks = list_ready_worker_team_tasks(conn, worker_team_id, limit=1)
    return ready_tasks[0] if ready_tasks else None


def list_ready_worker_team_tasks(
    conn: sqlite3.Connection,
    worker_team_id: str,
    *,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    rows = team_repo.list_all_worker_team_tasks(conn, worker_team_id)
    succeeded_titles = {row["title"] for row in rows if row["status"] == "succeeded"}
    succeeded_ids = {row["id"] for row in rows if row["status"] == "succeeded"}
    ready: list[dict[str, Any]] = []
    for row in rows:
        if row["status"] != "pending":
            continue
        dependencies = json.loads(row["dependencies"])
        if all(dependency in succeeded_titles or dependency in succeeded_ids for dependency in dependencies):
            ready.append(team_task_dict(row))
            if limit is not None and len(ready) >= limit:
                break
    return ready


def start_worker_team_task(
    conn: sqlite3.Connection,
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
    conn: sqlite3.Connection,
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
    conn: sqlite3.Connection,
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
    conn: sqlite3.Connection,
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
    conn: sqlite3.Connection,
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
    conn: sqlite3.Connection,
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
    retry_ids = [str(task_id) for task_id in review.get("retry_internal_task_ids", [])]
    if decision in {"continue_some", "retry_some"}:
        return retry_ids
    if decision == "retry_all":
        return [str(task["id"]) for task in review.get("internal_tasks", [])]
    return []


def _continue_worker_team_tasks(
    conn: sqlite3.Connection,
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
    used_titles = {str(task["title"]) for task in team_tasks}
    for task_id in retry_internal_task_ids:
        original = tasks_by_id[task_id]
        metadata = dict(original["metadata"]) if isinstance(original.get("metadata"), dict) else {}
        prior_max_read_file_requests = metadata.get("max_read_file_requests")
        if not isinstance(prior_max_read_file_requests, int) or isinstance(prior_max_read_file_requests, bool):
            prior_max_read_file_requests = MAX_WORKER_READ_FILE_REQUESTS
        metadata.update(
            {
                "continued_from_worker_team_task_id": task_id,
                "continuation_reason": review.get("reason"),
                "estimated_writes": metadata.get("estimated_writes", 0),
                "max_read_file_requests": max(
                    prior_max_read_file_requests,
                    MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS,
                ),
            }
        )
        title = _continuation_title(str(original["title"]), used_titles)
        used_titles.add(title)
        specs.append(
            WorkerTeamTaskSpec(
                title=title,
                goal=str(original["goal"]),
                owned_paths=list(original["owned_paths"]),
                acceptance_criteria=list(original["acceptance_criteria"]),
                test_expectations=list(original["test_expectations"]),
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
    return append_worker_team_tasks(conn, config, worker_team_id=worker_team_id, specs=specs, actor=actor)


def _continuation_title(base_title: str, used_titles: set[str]) -> str:
    candidate = f"{base_title} continuation"
    suffix = 2
    while candidate in used_titles:
        candidate = f"{base_title} continuation {suffix}"
        suffix += 1
    return candidate


def _record_parent_review_decision(
    conn: sqlite3.Connection,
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
        "retry_internal_task_ids": retry_internal_task_ids or [],
        "applied_at": now(),
        "actor": actor,
    }
    history.append(applied)
    metadata["parent_review_history"] = history
    metadata["last_parent_review_decision"] = applied
    metadata.pop("parent_review", None)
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
            "retry_internal_task_ids": retry_internal_task_ids or [],
        },
    )


def ensure_parent_task_needs_review_after_team_acceptance(
    conn: sqlite3.Connection,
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
    conn: sqlite3.Connection,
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
    conn: sqlite3.Connection,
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
