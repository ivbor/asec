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

from asec.escalations import blocked_escalation_payload, operational_blocked_escalation
from ..monitoring.artifacts import now, read_artifact
from ..monitoring.audit import record_event
from ..monitoring.storage.repositories.artifacts import get_artifact
from ..runtime.config import Config
from ..runtime.constants import WORKER_TEAM_STATUSES, WORKER_TEAM_TASK_STATUSES
from .storage.repositories import worker_teams as team_repo
from .parent_contract_ledger import missing_replan_contract_reason
from .storage.repositories import worker_dispatcher as dispatcher_repo
from .team_decomposition import replan_worker_team_with_model
from .team_continuations import (
    continuation_plan_for_retry_tasks,
    needs_verification_continuation as _needs_verification_continuation,
    pending_parent_validation_retry_can_continue_without_model as _pending_parent_validation_retry_can_continue_without_model,
    prior_changed_files_for_task as _prior_changed_files,
)
from .team_results import aggregate_worker_team_result, consolidate_worker_team_blockers, create_worker_team_parent_review
from .team_specs import (
    DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS,
    WorkerTeamTaskSpec,
)
from .team_task_plans import worker_team_task_plan
from .team_parent_review_metadata import (
    clear_pending_replan as _clear_pending_replan,
    ensure_parent_task_needs_review_after_team_acceptance,
    record_parent_review_decision as _record_parent_review_decision,
    record_pending_replan as _record_pending_replan,
)
from .team_validation import validate_task_spec, validate_task_specs_dependencies
from .team_views import team_dict, team_task_dict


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
        if _row_counts_as_completed_for_dependencies(row, rows)
    }
    completed_ids = {
        row["id"]
        for row in rows
        if _row_counts_as_completed_for_dependencies(row, rows)
    }
    ready: list[dict[str, Any]] = []
    for row in rows:
        if row["status"] != "pending":
            continue
        if _row_validation_scope(row) == "parent" and not _parent_validation_prerequisites_completed(rows):
            continue
        dependencies = json.loads(row["dependencies"])
        if all(dependency in completed_titles or dependency in completed_ids for dependency in dependencies):
            ready.append(team_task_dict(row))
    ready = _prioritize_replanned_repair_tasks(rows, ready)
    ready = _prioritize_parent_validation_if_parent_tests_passed(conn, config, rows, ready)
    if limit is not None:
        ready = ready[:limit]
    return ready


def _row_counts_as_completed_for_dependencies(row: Any, rows: list[Any]) -> bool:
    if row["status"] == "succeeded":
        return True
    if row["status"] != "skipped":
        return False
    blocker = str(row["blocker"] or "")
    if blocker.startswith("superseded by passing parent validation"):
        return True
    if blocker.startswith("superseded by integration surface repair"):
        return True
    if blocker.startswith("superseded by team-lead replan"):
        return True
    if blocker.startswith(("continued by same-slice worker-team parent review", "pivoted by operator")):
        return _has_succeeded_replacement(rows, str(row["id"]), seen=set())
    return False


def _has_succeeded_replacement(rows: list[Any], superseded_id: str, *, seen: set[str]) -> bool:
    if superseded_id in seen:
        return False
    seen.add(superseded_id)
    for row in rows:
        parent_ids = _replacement_parent_ids(row)
        if superseded_id not in parent_ids:
            continue
        if row["status"] == "succeeded":
            return True
        if row["status"] == "skipped" and str(row["blocker"] or "").startswith(
            ("continued by same-slice worker-team parent review", "superseded by team-lead replan", "pivoted by operator")
        ):
            if _has_succeeded_replacement(rows, str(row["id"]), seen=seen):
                return True
    return False


def _replacement_parent_ids(row: Any) -> set[str]:
    parent_ids: set[str] = set()
    continued_from = _continued_from_worker_team_task_id(row)
    if continued_from:
        parent_ids.add(continued_from)
    pivoted_from = _pivoted_from_worker_team_task_id(row)
    if pivoted_from:
        parent_ids.add(pivoted_from)
    parent_ids.update(_replan_retry_internal_task_ids(row))
    return parent_ids


def _prioritize_replanned_repair_tasks(rows: list[Any], ready: list[dict[str, Any]]) -> list[dict[str, Any]]:
    superseded_ids = {
        row["id"]
        for row in rows
        if row["status"] == "skipped"
        and str(row["blocker"] or "").startswith(
            (
                "superseded by team-lead replan",
                "continued by same-slice worker-team parent review",
                "pivoted by operator",
            )
        )
    }
    if not superseded_ids:
        return ready
    superseded_titles = {row["title"] for row in rows if row["id"] in superseded_ids}
    repair_ids = {
        row["id"]
        for row in rows
        if row["status"] == "pending"
        and (
            superseded_ids.intersection(_replacement_parent_ids(row))
        )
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


def _continued_from_worker_team_task_id(row: Any) -> str | None:
    try:
        metadata = json.loads(row["metadata"])
    except (KeyError, TypeError, json.JSONDecodeError):
        return None
    value = metadata.get("continued_from_worker_team_task_id")
    return str(value) if value else None


def _pivoted_from_worker_team_task_id(row: Any) -> str | None:
    try:
        metadata = json.loads(row["metadata"])
    except (KeyError, TypeError, json.JSONDecodeError):
        return None
    value = metadata.get("pivoted_from_worker_team_task_id")
    return str(value) if value else None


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
    if not _parent_validation_prerequisites_completed(rows):
        return ready
    if not any(_succeeded_deferred_slice_passed_parent_tests(conn, config, row) for row in rows):
        return ready
    validation_ids = {task["id"] for task in validation_tasks}
    return validation_tasks + [task for task in ready if task["id"] not in validation_ids]


def _parent_validation_prerequisites_completed(rows: list[Any]) -> bool:
    return all(
        _row_validation_scope(row) == "parent"
        or _row_counts_as_completed_for_dependencies(row, rows)
        for row in rows
    )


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
    current = team_repo.get_worker_team_task(conn, worker_team_task_id)
    team_repo.complete_worker_team_task(
        conn,
        worker_team_task_id=worker_team_task_id,
        status=status,
        worker_subloop_id=worker_subloop_id,
        result_ref=result_ref,
        blocker=blocker,
        completed_at=timestamp,
    )
    escalation = None
    if status in {"blocked", "failed"} and blocker and current is not None:
        try:
            metadata = json.loads(current["metadata"] or "{}")
        except (TypeError, json.JSONDecodeError, KeyError, IndexError):
            metadata = {}
        if not isinstance(metadata.get("escalation"), dict):
            escalation = operational_blocked_escalation(
                reason=blocker,
                created_by=actor,
                evidence={
                    "worker_team_task_id": worker_team_task_id,
                    "worker_team_id": current["worker_team_id"],
                    "task_id": current["task_id"],
                    "status": status,
                    "worker_subloop_id": worker_subloop_id,
                    "result_ref": result_ref,
                },
            )
            metadata["escalation"] = escalation
            failure_triage = escalation.get("failure_triage")
            if isinstance(failure_triage, dict):
                metadata["failure_triage"] = failure_triage
            team_repo.update_worker_team_task_metadata(
                conn,
                worker_team_task_id=worker_team_task_id,
                metadata_json=json.dumps(metadata, sort_keys=True),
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
            "escalation": escalation,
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


async def apply_worker_team_parent_review(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    decision: str | None = None,
    actor: str = "operator",
) -> dict[str, Any]:
    team = get_worker_team(conn, worker_team_id)
    review = await create_worker_team_parent_review(conn, config, worker_team_id=worker_team_id, actor=actor)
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
            worker_team_id=worker_team_id,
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
    if (
        _retry_ids_include_existing_continuation(team_tasks, retry_ids)
        and _review_requires_state_change_before_retry(review, retry_ids)
    ):
        _block_worker_team_for_required_repair(
            conn,
            config,
            worker_team_id=worker_team_id,
            retry_internal_task_ids=retry_ids,
            review=review,
            actor=actor,
            event_type="worker_team.parent_review.state_change_repair_blocked",
        )
        return review
    if (
        selected_decision in {"continue_some", "retry_some"}
        and _retry_ids_include_existing_continuation(team_tasks, retry_ids)
        and not _review_can_reuse_existing_continuation(review, retry_ids)
    ):
        _record_parent_review_decision(
            conn,
            config,
            worker_team_id=worker_team_id,
            decision="blocked_stale_retry_loop",
            review=review,
            actor=actor,
            retry_internal_task_ids=retry_ids,
        )
        record_event(
            conn,
            config,
            actor=actor,
            event_type="worker_team.parent_review.continuation_loop_blocked",
            target_type="worker_team",
            target_id=worker_team_id,
            metadata={
                "task_id": team["task_id"],
                "decision": "blocked_stale_retry_loop",
                "retry_internal_task_ids": retry_ids,
            },
        )
        return review
    team_repo.reopen_worker_team(conn, worker_team_id=worker_team_id, status="planning")
    dispatcher_repo.set_task_status(conn, task_id=str(team["task_id"]), status="running", updated_at=now())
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
                "parent_task_status": "running",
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
            "parent_task_status": "running",
        },
    )
    return review


async def replan_worker_team_if_requested(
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
    if _review_requires_state_change_before_retry(review, retry_ids) and team["metadata"].get("replan_history"):
        _block_worker_team_for_required_repair(
            conn,
            config,
            worker_team_id=worker_team_id,
            retry_internal_task_ids=retry_ids,
            review=review,
            actor=actor,
            event_type="worker_team.replan.state_change_repair_blocked",
        )
        _clear_pending_replan(
            conn,
            worker_team_id=worker_team_id,
            replan_status="blocked_state_change_required",
        )
        return []
    if _pending_parent_validation_retry_can_continue_without_model(
        team_tasks=team_tasks,
        retry_internal_task_ids=retry_ids,
        review=review,
    ):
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
            replan_status="continued_parent_validation_retry",
            replacement_task_ids=new_task_ids,
        )
        record_event(
            conn,
            config,
            actor=actor,
            event_type="worker_team.replan_parent_validation_continued",
            target_type="worker_team",
            target_id=worker_team_id,
            metadata={"retry_internal_task_ids": retry_ids, "replacement_task_ids": new_task_ids},
        )
        return new_task_ids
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
    missing_contract_reason = missing_replan_contract_reason(review, retry_ids, team_tasks)
    if missing_contract_reason:
        _block_pending_replan_for_missing_contract(
            conn,
            config,
            worker_team_id=worker_team_id,
            retry_internal_task_ids=retry_ids,
            reason=missing_contract_reason,
            actor=actor,
        )
        return []
    specs, invocation_id = await replan_worker_team_with_model(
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


def _block_pending_replan_for_missing_contract(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    retry_internal_task_ids: list[str],
    reason: str,
    actor: str,
) -> None:
    _clear_pending_replan(
        conn,
        worker_team_id=worker_team_id,
        replan_status="blocked_missing_contract_metadata",
    )
    row = team_repo.get_worker_team_metadata(conn, worker_team_id)
    if row is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    metadata = json.loads(row["metadata"])
    escalation = blocked_escalation_payload(
        reason_code="missing_legacy_validation_contract",
        reason=reason,
        owner="architect",
        recommended_action="repair_legacy_validation_contract_metadata",
        repair_path=[
            "recover parent acceptance ownership for each retry internal task",
            "write metadata.validation_contract.parent_acceptance_owned on the retry task(s) or attach parent_contract_ledger to the review",
            "request parent review/replan again",
        ],
        retry_conditions=[
            "retry tasks identify the parent acceptance criteria they own",
            "parent review includes parent_contract_ledger or validation_ownership for the retry slice",
        ],
        evidence={"retry_internal_task_ids": retry_internal_task_ids},
        created_by=actor,
    )
    escalation["retry_internal_task_ids"] = retry_internal_task_ids
    metadata["contract_repair_escalation"] = escalation
    team_repo.update_worker_team_metadata(
        conn,
        worker_team_id=worker_team_id,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )
    complete_worker_team(conn, config, worker_team_id=worker_team_id, status="blocked", actor=actor)
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.replan.blocked_missing_contract_metadata",
        target_type="worker_team",
        target_id=worker_team_id,
        metadata=escalation,
    )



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


def _review_can_reuse_existing_continuation(review: dict[str, Any], retry_ids: list[str]) -> bool:
    retry_policies = review.get("retry_policies")
    if not isinstance(retry_policies, dict):
        return False
    for task_id in retry_ids:
        if _review_task_requires_state_change_before_retry(review, str(task_id)):
            return False
        policy = retry_policies.get(str(task_id))
        if not isinstance(policy, dict):
            return False
        if policy.get("mode") != "implementation_repair":
            return False
    return True


def _retry_ids_include_existing_continuation(team_tasks: list[dict[str, Any]], retry_ids: list[str]) -> bool:
    tasks_by_id = {str(task["id"]): task for task in team_tasks}
    for retry_id in retry_ids:
        task = tasks_by_id.get(str(retry_id))
        metadata = task.get("metadata") if isinstance(task, dict) and isinstance(task.get("metadata"), dict) else {}
        if metadata.get("continued_from_worker_team_task_id"):
            return True
    return False


def _review_requires_state_change_before_retry(review: dict[str, Any], retry_ids: list[str]) -> bool:
    return any(_review_task_requires_state_change_before_retry(review, str(task_id)) for task_id in retry_ids)


def _review_task_requires_state_change_before_retry(review: dict[str, Any], task_id: str) -> bool:
    failure_triages = review.get("failure_triages")
    if not isinstance(failure_triages, dict):
        return False
    triage = failure_triages.get(str(task_id))
    return isinstance(triage, dict) and bool(triage.get("requires_state_change_before_retry"))


def _block_worker_team_for_required_repair(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_team_id: str,
    retry_internal_task_ids: list[str],
    review: dict[str, Any],
    actor: str,
    event_type: str,
) -> None:
    row = team_repo.get_worker_team_metadata(conn, worker_team_id)
    if row is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    metadata = json.loads(row["metadata"])
    triage_summary = _review_failure_triage_summary(review, retry_internal_task_ids)
    primary_triage = next(
        (triage for triage in triage_summary.values() if isinstance(triage, dict)),
        {},
    )
    reason = str(
        primary_triage.get("reason")
        or review.get("reason")
        or "worker-team retry requires state-changing repair before another attempt"
    )
    escalation = operational_blocked_escalation(
        reason=reason,
        created_by=actor,
        evidence={
            "worker_team_id": worker_team_id,
            "retry_internal_task_ids": retry_internal_task_ids,
            "failure_triages": triage_summary,
        },
    )
    escalation["retry_internal_task_ids"] = retry_internal_task_ids
    escalation["failure_triages"] = triage_summary
    metadata["terminal_escalation"] = escalation
    metadata["state_change_repair_escalation"] = escalation
    team_repo.update_worker_team_metadata(
        conn,
        worker_team_id=worker_team_id,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )
    complete_worker_team(conn, config, worker_team_id=worker_team_id, status="blocked", actor=actor)
    _record_parent_review_decision(
        conn,
        config,
        worker_team_id=worker_team_id,
        decision="blocked_state_change_required",
        review=review,
        actor=actor,
        retry_internal_task_ids=retry_internal_task_ids,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type=event_type,
        target_type="worker_team",
        target_id=worker_team_id,
        metadata=escalation,
    )


def _review_failure_triage_summary(review: dict[str, Any], retry_ids: list[str]) -> dict[str, Any]:
    failure_triages = review.get("failure_triages")
    if not isinstance(failure_triages, dict):
        return {}
    return {
        str(task_id): failure_triages.get(str(task_id))
        for task_id in retry_ids
        if isinstance(failure_triages.get(str(task_id)), dict)
    }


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
    plan = continuation_plan_for_retry_tasks(
        conn,
        config,
        team_tasks=team_tasks,
        retry_internal_task_ids=retry_internal_task_ids,
        review=review,
        actor=actor,
    )
    appended_task_ids = append_worker_team_tasks(
        conn,
        config,
        worker_team_id=worker_team_id,
        specs=plan.specs,
        actor=actor,
    ) if plan.specs else []
    return plan.reused_task_ids + appended_task_ids
